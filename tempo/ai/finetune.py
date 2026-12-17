"""Continuous improvement: fine-tune the player model on REAL waves. Owner: P3.

The server stores every wave the game posts in SQLite. This script:
  1. reads those waves, grouped per player, oldest first
  2. builds the same (last 8 waves -> next wave's level and in_flow) samples
     the model was trained on
  3. holds out ~20% of players for validation
  4. fine-tunes with a low learning rate, mixing in fresh simulated players
     each step so the model does not forget the playstyles it has not seen
     for real yet
  5. keeps the new weights only if the loss on held-out real players drops
     and the error on simulated players stays within a small margin;
     the previous weights are kept as player_gru_prev.pt

Run after a play session (GPU used if present):
    .venv\\Scripts\\python -m ai.finetune                 (uses server/tempo.db)
    .venv\\Scripts\\python -m ai.finetune --db other.db
Then call POST /api/admin/reload_model (or restart the server).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import time
from pathlib import Path

import torch
from torch import nn

from ai.player_model import (HISTORY, MODEL_DIR, WEIGHTS, PlayerGRU, _windows, evaluate,
                             make_dataset, pick_device)
from ai.players import FEATURES_PER_WAVE, encode_wave_dict

DEFAULT_DB = Path(__file__).resolve().parent.parent / "server" / "tempo.db"
LOG = MODEL_DIR / "finetune_log.json"
MIN_WAVES = 60
SIM_MARGIN = 0.01   # allowed rise in simulated-player error
EVAL_EVERY = 10


def load_real_waves(db: Path) -> dict[str, list[dict]]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT player_id, body FROM waves ORDER BY id").fetchall()
    con.close()
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["player_id"], []).append(json.loads(r["body"]))
    return out


def to_tensors(players: dict[str, list[dict]], device) -> dict[str, torch.Tensor]:
    """Same layout as player_model.make_dataset, but ragged players padded to the longest."""
    longest = max(len(w) for w in players.values())
    n = len(players)
    padded = torch.zeros(n, HISTORY + longest, FEATURES_PER_WAVE)
    levels = torch.ones(n, longest, dtype=torch.long)
    flow = torch.zeros(n, longest)
    valid = torch.zeros(n, longest, dtype=torch.bool)
    for i, waves in enumerate(players.values()):
        enc = torch.tensor([encode_wave_dict(w) for w in waves])
        padded[i, HISTORY:HISTORY + len(waves)] = enc
        levels[i, :len(waves)] = torch.tensor([int(w["level"]) for w in waves])
        flow[i, :len(waves)] = enc[:, 11]
        valid[i, :len(waves)] = True
    p, t = valid.nonzero(as_tuple=True)
    return {"padded": padded.to(device), "levels": levels.to(device), "flow": flow.to(device),
            "p": p.to(device), "t": t.to(device)}


def real_loss(model: nn.Module, d: dict) -> float:
    model.eval()
    with torch.no_grad():
        logits = model(_windows(d["padded"], d["p"], d["t"])).float()
        lv = d["levels"][d["p"], d["t"]] - 1
        y = d["flow"][d["p"], d["t"]]
        loss = nn.functional.binary_cross_entropy_with_logits(logits.gather(1, lv[:, None])[:, 0], y).item()
    model.train()
    return loss


def finetune(db: Path = DEFAULT_DB, steps: int = 300, lr: float = 1e-3, batch: int = 512,
             sim_share: float = 0.5, seed: int = 0, weights_out: Path = WEIGHTS) -> dict:
    device = pick_device()
    players = load_real_waves(db)
    n_waves = sum(len(w) for w in players.values())
    result = {"db": str(db), "players": len(players), "waves": n_waves, "accepted": False}
    if n_waves < MIN_WAVES or len(players) < 5:
        result["reason"] = f"need at least {MIN_WAVES} waves from 5 players"
        return result

    g = torch.Generator().manual_seed(seed)
    ids = list(players)
    order = torch.randperm(len(ids), generator=g).tolist()
    n_val = max(1, len(ids) // 5)
    val = to_tensors({ids[i]: players[ids[i]] for i in order[:n_val]}, device)
    train = to_tensors({ids[i]: players[ids[i]] for i in order[n_val:]}, device)
    sim_train = make_dataset(50_000, seed + 11, device)
    sim_val = make_dataset(10_000, seed + 12, device)

    ckpt = torch.load(WEIGHTS, map_location=device, weights_only=True)
    model = PlayerGRU().to(device)
    model.load_state_dict(ckpt["state_dict"])
    before_real = real_loss(model, val)
    before_sim = evaluate(model, sim_val)["mae_vs_true_prob"]

    # Small real datasets overfit fast: freeze the sequence encoder, train only
    # the output head, and keep the best checkpoint on held-out real players.
    for name, prm in model.named_parameters():
        prm.requires_grad = name.startswith("head.")
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lr, weight_decay=1e-3)
    gen = torch.Generator(device=device).manual_seed(seed)
    n_sim = int(batch * sim_share)
    n_real = batch - n_sim
    ns, ws = sim_train["levels"].shape
    best_loss, best_state, best_step = before_real, None, 0
    t0 = time.time()
    for step in range(1, steps + 1):
        if step % EVAL_EVERY == 0:
            cur = real_loss(model, val)
            if cur < best_loss:
                best_loss, best_step = cur, step
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        k = torch.randint(0, train["p"].numel(), (n_real,), generator=gen, device=device)
        rp, rt = train["p"][k], train["t"][k]
        sp = torch.randint(0, ns, (n_sim,), generator=gen, device=device)
        st = torch.randint(0, ws, (n_sim,), generator=gen, device=device)
        x = torch.cat([_windows(train["padded"], rp, rt), _windows(sim_train["padded"], sp, st)])
        lv = torch.cat([train["levels"][rp, rt], sim_train["levels"][sp, st]]) - 1
        y = torch.cat([train["flow"][rp, rt], sim_train["flow"][sp, st]])
        with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
            logits = model(x).float()
        loss = nn.functional.binary_cross_entropy_with_logits(logits.gather(1, lv[:, None])[:, 0], y)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()

    if best_state is not None:
        model.load_state_dict(best_state)
    after_real = real_loss(model, val)
    after_sim = evaluate(model, sim_val)["mae_vs_true_prob"]
    accepted = after_real < before_real and after_sim <= before_sim + SIM_MARGIN
    result.update({
        "val_players": n_val, "steps": steps, "best_step": best_step, "seconds": round(time.time() - t0, 1), "device": device.type,
        "real_val_loss_before": round(before_real, 4), "real_val_loss_after": round(after_real, 4),
        "sim_mae_before": round(before_sim, 4), "sim_mae_after": round(after_sim, 4),
        "accepted": accepted,
    })
    if accepted:
        if weights_out.exists():
            shutil.copy(weights_out, weights_out.with_name("player_gru_prev.pt"))
        torch.save({**ckpt, "state_dict": {k: v.cpu() for k, v in model.state_dict().items()}}, weights_out)
    else:
        result["reason"] = ("kept previous weights: no improvement on held-out real players" if after_real >= before_real
                            else f"kept previous weights: simulated-player error rose by more than {SIM_MARGIN}")
    if weights_out == WEIGHTS:
        history = json.loads(LOG.read_text()) if LOG.exists() else []
        LOG.write_text(json.dumps(history + [{"time": time.strftime("%Y-%m-%d %H:%M"), **result}], indent=2) + "\n")
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--steps", type=int, default=300)
    a = ap.parse_args()
    print(json.dumps(finetune(a.db, a.steps), indent=2))


