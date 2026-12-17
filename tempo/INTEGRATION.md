# Integrating Tempo with the game

Everything the game needs is in this folder: the server (adaptive difficulty, player analytics, coaching), the Unreal plugin, and tools to check it all before a playtest. The game talks to the server only over HTTP, so any engine works. Unreal has a ready plugin.

## 1. Run the server

From `tempo/`, once:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

Optional:
- `pip install torch` turns on the neural player model, which is the best engine in the evaluation. Without torch, the server uses the tuned bandit.
- `requirements-eval.txt` holds the benchmark baselines; the server doesn't need them.
- Copy `.env.example` to `.env` and add one LLM key to get LLM-written coaching tips. Without a key, tips come from templates.

Start it:

```powershell
.\.venv\Scripts\python -m uvicorn server.app:app --host 0.0.0.0 --port 8000
```

`--host 0.0.0.0` lets a game on another machine reach it. Check that it's running with `GET http://<server>:8000/api/engine`.

## 2. Unreal

Follow `unreal/README.md`:
1. Copy `unreal/TempoAdaptive` into your project's `Plugins/` folder.
2. Set `ServerUrl` in `DefaultGame.ini`.
3. Call the subsystem from Blueprints, using the table in section 2 of that guide.
4. Apply `FTempoDifficulty` to spawners and AI at the start of each wave.

The plugin has never been compiled here, because Unreal isn't installed on this machine. Expect to fix small compile errors the first time.

## 3. The calls, in order (any engine)

| When | Call | Use the answer for |
|---|---|---|
| Before the first session | ask for consent | `consent` below |
| Player starts | `POST /api/session` `{"player_name", "consent"}` | `session_id`, starting `level` and `params` |
| Every 30 s wave ends | `POST /api/wave` with the wave's telemetry | apply `params` of `next_level` to the next wave; show `in_flow` and `belief` on a debug HUD |
| Every 2–3 waves (optional) | `POST /api/survey` `{"session_id", "wave_no", "answer"}` | checks and tunes the flow label |
| Session ends (optional) | `POST /api/survey` `{"session_id", "items": {...}}` | same |
| Coach screen | `GET /api/player/{id}/profile` and `/tips` | playstyle, skill level, strengths, weaknesses, trend, death heatmap, 3 tips |
| "Delete my data" button | `DELETE /api/player/{id}` | |

Field definitions are in `HANDOFF.md` (API contract), with example responses in `mocks/`.

## 4. Before a playtest

```powershell
.\.venv\Scripts\python -m pytest ai tests                 # all tests
.\.venv\Scripts\python -m ai.bot_client --url http://localhost:8000   # simulated bots play the whole loop
```

To keep test data out of the real database, start the server with `$env:TEMPO_DB = "test.db"`.

To watch a session live, run the dashboard: `cd dashboard`, `npm ci`, then `npm run dev`, and open http://localhost:5174. Set `$env:VITE_TEMPO_API` if the server isn't on localhost:8000.

## 5. After playtests

```powershell
.\.venv\Scripts\python -m ai.finetune        # retrain the player model on real waves (5+ players, 60+ waves)
Invoke-RestMethod -Method Post http://localhost:8000/api/admin/reload_model
.\.venv\Scripts\python -m ai.flow_check      # does "in flow" match what players said?
.\.venv\Scripts\python -m ai.ope             # score other engine settings on the logged play
```

## Known limits

- Most evaluation numbers come from simulated players (`docs/eval/README.md`). Accuracy and headshot reference values come from real Call of Duty players (`data/README.md`). If your game's accuracy runs much higher (big targets, aim assist), rebuild `data/processed/reference.json` from your own playtests.
- The 20–70% health-loss flow band is our own choice. The surveys exist to check it.
- Playstyle clusters are trained on synthetic sessions (`ai/cluster_model.pkl`). Retrain them with `python -m ai.analytics` once real sessions exist.
- The engine options (`TEMPO_HOLD`, `TEMPO_CHANGE`, `TEMPO_PACING`) are off. See `docs/eval/README.md` for why.
