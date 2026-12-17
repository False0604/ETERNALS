"""Neural player model (GRU). Owner: P3.

Reads a player's last HISTORY waves and predicts, for each difficulty level
1..5, the chance that the NEXT wave at that level is in flow. It is trained
only on what a real game could log (the level played and whether that wave was
in flow), so the same training code works on real telemetry later.

Training data: SIMULATED players with continuous playstyles (ai/players.py),
generated directly on the GPU. Validation compares predictions with the exact
flow probabilities the simulator knows, on players never seen in training.

Hardware use: data generation, training and evaluation run on the CUDA GPU when
available (bf16 autocast, TF32 matmuls, whole dataset resident in GPU memory);
otherwise on every CPU thread.

Train:   .venv\\Scripts\\python -m ai.player_model            (from tempo/)
Weights: ai/models/player_gru.pt (small; inference is fine on CPU)
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import torch
from torch import nn

from ai.players import FEATURES_PER_WAVE, N_LEVELS, rollout, sample_traits

HISTORY = 8
WAVES_PER_PLAYER = 30
MODEL_DIR = Path(__file__).resolve().parent / "models"
WEIGHTS = MODEL_DIR / "player_gru.pt"
METRICS = MODEL_DIR / "player_gru_metrics.json"


def pick_device() -> torch.device:
    if torch.cuda.is_available():
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        torch.backends.cudnn.benchmark = True
        return torch.device("cuda")
    torch.set_num_threads(os.cpu_count() or 1)
    return torch.device("cpu")


class PlayerGRU(nn.Module):
    def __init__(self, hidden: int = 128, layers: int = 2):
        super().__init__()
        self.inp = nn.Sequential(nn.Linear(FEATURES_PER_WAVE, hidden), nn.GELU())
        self.gru = nn.GRU(hidden, hidden, num_layers=layers, batch_first=True, dropout=0.05)
        self.head = nn.Sequential(nn.LayerNorm(hidden), nn.Linear(hidden, hidden), nn.GELU(),
                                  nn.Linear(hidden, N_LEVELS))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: (batch, HISTORY, 13), oldest first, zero rows = no wave yet. Returns logits (batch, 5)."""
        h, _ = self.gru(self.inp(x))
        return self.head(h[:, -1])


def _windows(padded: torch.Tensor, player: torch.Tensor, t: torch.Tensor) -> torch.Tensor:
    """History before wave t for each (player, t): padded[player, t : t + HISTORY]."""
    idx = t[:, None] + torch.arange(HISTORY, device=padded.device)
    return padded[player[:, None], idx]


TRAIN_WIDEN = 0.1   # train on trait ranges 10% wider than the nominal ones


def make_dataset(n_players: int, seed: int, device, widen: float = TRAIN_WIDEN) -> dict[str, torch.Tensor]:
    gen = torch.Generator(device=device).manual_seed(seed)
    traits = sample_traits(n_players, gen, device, widen=widen)
    r = rollout(traits, WAVES_PER_PLAYER, gen)
    pad = torch.zeros(n_players, HISTORY, FEATURES_PER_WAVE, device=device)
    return {"padded": torch.cat([pad, r["waves"]], 1), "levels": r["levels"],
            "flow": r["waves"][..., 11], "truth": r["truth"]}


@torch.no_grad()
def evaluate(model: nn.Module, data: dict, batch: int = 32768) -> dict[str, float]:
    model.eval()
    n, w = data["levels"].shape
    player = torch.arange(n, device=data["levels"].device).repeat_interleave(w)
    t = torch.arange(w, device=player.device).repeat(n)
    abs_err, bce, base_err, total = 0.0, 0.0, 0.0, 0
    pop = data["truth"].mean(dim=(0, 1))   # population average per level: the no-history baseline
    for i in range(0, player.numel(), batch):
        p, tt = player[i:i + batch], t[i:i + batch]
        with torch.autocast(device_type=p.device.type, dtype=torch.bfloat16, enabled=p.device.type == "cuda"):
            logits = model(_windows(data["padded"], p, tt)).float()
        prob = torch.sigmoid(logits)
        truth = data["truth"][p, tt]
        abs_err += (prob - truth).abs().sum().item()
        base_err += (pop - truth).abs().sum().item()
        lv = data["levels"][p, tt] - 1
        y = data["flow"][p, tt]
        bce += nn.functional.binary_cross_entropy_with_logits(
            logits.gather(1, lv[:, None])[:, 0], y, reduction="sum").item()
        total += p.numel()
    model.train()
    return {"mae_vs_true_prob": abs_err / (total * N_LEVELS),
            "mae_population_baseline": base_err / (total * N_LEVELS),
            "bce_played_level": bce / total}


def train(n_players: int = 600_000, steps: int = 9000, batch: int = 8192, seed: int = 0,
          log_every: int = 500) -> dict:
    device = pick_device()
    torch.manual_seed(seed)
    t0 = time.time()
    train_data = make_dataset(n_players, seed, device)
    val_data = make_dataset(20_000, seed + 1, device)   # unseen playstyles
    ood_data = make_dataset(20_000, seed + 3, device, widen=0.35)   # traits well outside training
    gen_s = time.time() - t0

    model = PlayerGRU().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-3, total_steps=steps, pct_start=0.05)
    n, w = train_data["levels"].shape
    gen = torch.Generator(device=device).manual_seed(seed + 2)
    t1 = time.time()
    for step in range(1, steps + 1):
        p = torch.randint(0, n, (batch,), generator=gen, device=device)
        tt = torch.randint(0, w, (batch,), generator=gen, device=device)
        x = _windows(train_data["padded"], p, tt)
        lv = train_data["levels"][p, tt] - 1
        y = train_data["flow"][p, tt]
        with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
            logits = model(x).float()
        loss = nn.functional.binary_cross_entropy_with_logits(logits.gather(1, lv[:, None])[:, 0], y)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        if step % log_every == 0 or step == steps:
            m = evaluate(model, val_data)
            print(f"step {step:5d}  loss {loss.item():.4f}  val MAE {m['mae_vs_true_prob']:.4f} "
                  f"(baseline {m['mae_population_baseline']:.4f})  {time.time() - t1:.0f}s", flush=True)
    train_s = time.time() - t1

    final = evaluate(model, val_data)
    ood = evaluate(model, ood_data)
    MODEL_DIR.mkdir(exist_ok=True)
    torch.save({"state_dict": {k: v.cpu() for k, v in model.state_dict().items()},
                "history": HISTORY, "features": FEATURES_PER_WAVE}, WEIGHTS)
    info = {
        "note": "trained and validated on simulated players",
        "device": torch.cuda.get_device_name(0) if device.type == "cuda" else f"cpu x{torch.get_num_threads()}",
        "train_players": n_players, "train_waves": n_players * WAVES_PER_PLAYER,
        "val_players_unseen": 20_000, "steps": steps, "batch": batch,
        "params": sum(p.numel() for p in model.parameters()),
        "data_gen_seconds": round(gen_s, 1), "train_seconds": round(train_s, 1),
        "peak_gpu_mem_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2) if device.type == "cuda" else None,
        "telemetry": "per-player random scaling, each stat missing for 20% of players",
        "train_trait_widen": TRAIN_WIDEN,
        **{k: round(v, 4) for k, v in final.items()},
        "ood_widen_0.35": {k: round(v, 4) for k, v in ood.items()},
    }
    METRICS.write_text(json.dumps(info, indent=2) + "\n")
    return info


# ---- inference (used by the server and the evaluation) ----------------------
_loaded: PlayerGRU | None = None


def load(device="cpu") -> PlayerGRU:
    global _loaded
    if _loaded is None:
        ckpt = torch.load(WEIGHTS, map_location=device, weights_only=True)
        m = PlayerGRU()
        m.load_state_dict(ckpt["state_dict"])
        _loaded = m.to(device).eval()
    return _loaded


@torch.no_grad()
def predict_batch(model: nn.Module, history: torch.Tensor) -> torch.Tensor:
    """history: (batch, HISTORY, 13). Returns P(in flow) per level, (batch, 5)."""
    return torch.sigmoid(model(history).float())


@torch.no_grad()
def predict(encoded_waves: list[list[float]]) -> list[float]:
    """One player's encoded waves (oldest first, any length). Returns 5 probabilities."""
    x = torch.zeros(1, HISTORY, FEATURES_PER_WAVE)
    recent = encoded_waves[-HISTORY:]
    if recent:
        x[0, HISTORY - len(recent):] = torch.tensor(recent, dtype=torch.float)
    return [round(float(v), 4) for v in predict_batch(load(), x)[0]]


if __name__ == "__main__":
    print(json.dumps(train(), indent=2))


def reload() -> None:
    """Drop the cached model so the next predict() reads the weights file again."""
    global _loaded
    _loaded = None
