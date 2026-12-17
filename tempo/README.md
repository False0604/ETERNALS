# Tempo (WoxHack 9.13 + 9.15)

Template only. Plan, contract and roles are in PLAN.md and HANDOFF.md.
Check with the organisers that bringing a template is allowed before using it.

## Setup (once per laptop)

Needs Git, Node 20+ and Python 3.11+.

```powershell
pip install -r requirements.txt
cd game; npm install; cd ..
cd dashboard; npm install; cd ..
copy .env.example .env   # then put ONE API key in .env (P4 only)
```

## Run (three terminals, from the repo root)

```powershell
python -m uvicorn server.app:app --reload --port 8000
```
```powershell
cd game; npm run dev        # http://localhost:5173
```
```powershell
cd dashboard; npm run dev   # http://localhost:5174
```

The game and dashboard fall back to `mocks/` when the server is down; the top bar says which source is in use.
API docs: http://localhost:8000/docs

## Neon City (Python environment)

```powershell
python city/neon_city.py
```

A/D or arrow keys to walk, Esc to quit. See HANDOFF.md for details.

![Neon City preview](city/preview.png)

## Who edits what

| Person | Files |
|---|---|
| P1 game | `game/main.js`, `game/index.html` |
| P2 server + dashboard | `server/`, `dashboard/src/` |
| P3 adaptive AI | `ai/adaptive.py`, `ai/sim.py`, `ai/test_adaptive.py` |
| P4 analytics AI | `ai/analytics.py`, `ai/synth.py`, `ai/tips.py` |

Every stub has a `TODO (Px)` comment saying what to build. Tests: `python -m pytest ai`.

## Neon City 3D (main game)

```powershell
cd game3d; npm install; npm run dev   # http://localhost:5175
```

WASD move, Shift run, mouse or touchpad look, left click interact. Models are built in Blender by `blender/build_city.py`.

![Blender models](blender/renders/_contact_sheet.png)
