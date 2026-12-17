# Tempo handoff

## Repo rules (read before committing)

- No credit to any AI tool anywhere in this repo. That means no `Co-Authored-By` lines, no "Generated with ..." footers, no tool names in commit messages, PR descriptions, README, code comments or docs.
- Commit messages are plain: say what changed, nothing else.
- Commits go out under the team's own GitHub accounts (authored as AryanBaswapur, pushed with the False0604 login).
- Before pushing, run `git grep -n -i -E "c[l]aude|co-authored|generated with"` and make sure nothing that reads as a credit comes back. The `anthropic` package name in requirements.txt, .env.example and tips.py is one of three LLM provider options for P4, not a credit.


Paste this file plus PLAN.md into your own LLM chat, then add your role's starter prompt from the bottom. The contract below is fixed. If you need to change it, tell the whole team first.

## What each laptop needs (install tonight, scaffold tomorrow)

Everyone:
- Git and a GitHub account with access to the team repo
- VS Code (or any editor) and Chrome
- Node.js 20 or 22 LTS (check with `node -v`)
- Python 3.11 or 3.12 (check with `python --version`)
- Their own LLM subscription, for coding help
- Charger, plus a phone hotspot in case the venue Wi-Fi fails

| Person | Extra installs |
|---|---|
| P1 game | Nothing extra. Tomorrow: `npm create vite@latest game -- --template vanilla` |
| P2 server + dashboard | `pip install fastapi "uvicorn[standard]"` (SQLite ships with Python). Tomorrow: `npm create vite@latest dashboard -- --template react`, then `npm i recharts`. Optional: DB Browser for SQLite |
| P3 adaptive AI | `pip install numpy matplotlib pytest` |
| P4 analytics AI | `pip install numpy pandas scikit-learn` plus the SDK for your API key: `anthropic`, `openai` or `google-genai`. Google Slides or PowerPoint for the deck |

Only one LLM API key is needed for the app itself (P4's tips). Keep it in a `.env` file and add `.env` to `.gitignore` before the first commit. A leaked key pushed to GitHub can be abused within minutes.

## Repo layout

```
tempo/
  game/            P1  index.html, main.js (canvas game)
  dashboard/       P2  React + Vite app
  server/          P2  app.py (FastAPI), db.py (SQLite)
  ai/              P3  adaptive.py, sim.py
                   P4  analytics.py, synth.py, tips.py
  mocks/           everyone, commit at 9:30
```

Server runs on `http://localhost:8000`. Enable CORS for all origins.

## Difficulty levels (shared constant)

| level | enemy_speed px/s | spawn_interval s | enemy_hp | shooter_ratio | pickup_rate |
|---|---|---|---|---|---|
| 1 | 60 | 1.6 | 1 | 0.0 | 0.30 |
| 2 | 90 | 1.3 | 1 | 0.1 | 0.22 |
| 3 | 120 | 1.0 | 2 | 0.2 | 0.15 |
| 4 | 150 | 0.75 | 2 | 0.3 | 0.10 |
| 5 | 180 | 0.5 | 3 | 0.4 | 0.05 |

`shooter_ratio` is the share of enemies that fire back. `pickup_rate` is health pickups per wave-second.

## API contract

`POST /api/session`
```json
{"player_name": "Ravi"}
```
returns
```json
{"session_id": "s_1", "player_id": "p_1", "level": 3, "params": {"enemy_speed": 120, "spawn_interval": 1.0, "enemy_hp": 2, "shooter_ratio": 0.2, "pickup_rate": 0.15}}
```

`POST /api/wave` (game sends after every 30 s wave)
```json
{
  "session_id": "s_1", "wave_no": 4, "level": 3,
  "survived": true, "damage_taken_ratio": 0.45,
  "shots": 80, "hits": 41, "avg_reaction_ms": 420,
  "distance_px": 5200, "wall_time_ratio": 0.18, "duration_s": 30,
  "deaths": [{"x": 312, "y": 140, "enemy_type": "shooter"}]
}
```
returns
```json
{"next_level": 4, "params": {"enemy_speed": 150, "spawn_interval": 0.75, "enemy_hp": 2, "shooter_ratio": 0.3, "pickup_rate": 0.10},
 "in_flow": true, "belief": [0.20, 0.35, 0.62, 0.55, 0.18]}
```
`belief` is the posterior mean of the Beta for each level 1 to 5.

`GET /api/player/{player_id}/profile`
```json
{"player_id": "p_1", "flow_rate": 0.64,
 "waves": [{"wave_no": 1, "level": 3, "in_flow": false, "damage_taken_ratio": 0.9}],
 "features": {"accuracy": 0.51, "avg_reaction_ms": 420, "dmg_per_min": 0.8, "wall_time_ratio": 0.18, "speed_px_s": 173},
 "cluster": "Cautious",
 "deaths": [{"x": 312, "y": 140, "enemy_type": "shooter"}]}
```

`GET /api/player/{player_id}/tips`
```json
{"tips": ["You lose most health to shooters. Strafe sideways instead of backing up.",
          "Your accuracy drops after 20 s. Fire in short bursts.",
          "You spend 18% of the wave near walls, which leaves you no escape route. Stay central."],
 "source": "llm"}
```
`source` is `"llm"` or `"template"`.

`GET /api/eval`
```json
{"waves": 30,
 "players": ["novice", "average", "expert"],
 "static_flow_rate":   {"novice": 0.20, "average": 0.55, "expert": 0.15},
 "adaptive_flow_rate": {"novice": 0.60, "average": 0.68, "expert": 0.62},
 "note": "simulated players"}
```
The numbers in the mocks are placeholders. The real ones come from `sim.py`.

Save each example response above as `mocks/<name>.json` so P1 and P2 can build before the server exists.

## Module interfaces (Python)

```python
# ai/adaptive.py  (P3)
class FlowBandit:
    def __init__(self, n_levels=5, start=3): ...
    def update(self, level: int, in_flow: bool) -> None: ...
    def next_level(self, current: int, recent_deaths: int) -> int: ...  # samples within current +/- 1
    def belief(self) -> list[float]: ...                                 # posterior means

def is_in_flow(survived: bool, damage_taken_ratio: float) -> bool:
    return survived and 0.2 <= damage_taken_ratio <= 0.7

# ai/sim.py  (P3)
def run_eval(waves=30, seed=0) -> dict: ...  # returns the /api/eval body

# ai/analytics.py  (P4)
def session_features(waves: list[dict]) -> dict: ...
def fit_clusters(sessions: list[dict]) -> None: ...   # k-means k=3 on scaled features
def predict_cluster(features: dict) -> str: ...

# ai/synth.py  (P4)
def make_sessions(n=300, seed=0) -> list[dict]: ...   # 3 archetypes

# ai/tips.py  (P4)
def tips(features, cluster, deaths, signals=None, previous=None, flow_rate=None, llm="auto") -> dict: ...
    # evidence-grounded: LLM when configured (numbers checked), template fallback
```

Server keeps one `FlowBandit` per player in memory and stores every wave in SQLite.

**Decision logging (additive, no API change).** Each row in the `waves` table also stores the decision the server made after that wave: `next_level`, `next_prob` (the chance the bandit had of choosing it), `next_probs` (JSON, chance of every candidate), `belief`, `prior` (JSON, null without the neural model) and `policy` (bandit settings and a hash of the model weights). `server/db.py` adds these columns to older databases automatically. `FlowBandit.choice_probs(current, recent_deaths, prior)` gives the probabilities. `python -m ai.ope` uses them to score other policies on real logged play (off-policy evaluation). `POST /api/admin/reload_model` now also returns `"model"`, the new weights hash. If the game ever plays a level other than `next_level`, keep sending the level it actually played: OPE skips those decisions.

**Additions after the gap review (all additive, old clients keep working).**
- `POST /api/session` accepts `"consent": false`. That player gets an `anon_...` id, adapts normally, and nothing about them is written to disk.
- `POST /api/wave` accepts optional `time_to_first_damage_s`, `damage_by_enemy` (`{"elite": 0.4}`, share of max health) and `headshots` (at most `hits`).
- `POST /api/survey`: `{"session_id", "wave_no", "answer": "too_easy" | "about_right" | "too_hard"}` after a wave, or `{"session_id", "items": {"challenge_skill": 6, ...}}` (ratings 1–7) after a session. It returns `{"stored": true, "band": [low, high]}`. Each player's own answers tune their flow band (`ai/flow_check.py`).
- `GET /api/flow_check`: agreement between our flow label and players' answers (accuracy, Cohen's kappa, confusion matrix), the per-player bands, and the session questionnaire correlation.
- `DELETE /api/player/{player_id}`: deletes the player's waves, surveys, sessions and name.
- `GET /api/player/{id}/profile` adds `signals` (deaths and damage by enemy type, a 4×3 death heatmap with its hotspot, time to first damage, headshot rate) and `flow_band`.
- `GET /api/player/{id}/profile` also has P4's profile layers: `skill_level` (Beginner / Intermediate / Advanced), `strengths`, `weaknesses`, `trend` (improving / steady / declining / insufficient_data), `cluster_confidence` and `cluster_probabilities`. The clusters come from `ai/cluster_model.pkl`; retrain with `python -m ai.analytics`.
- `GET /api/player/{id}/tips` adds `evidence`, the facts each tip is built from, and `note` when the LLM answer was rejected. With 2 or more sessions it coaches on the latest one and compares it with the one before. The LLM runs when any provider key is in `.env` (`LLM_PROVIDER` picks one if several are set; `LLM_MODEL` overrides the default model). Tips are at most 20 words, and every number in an LLM tip must come from the evidence, or the templates are used.
- `TEMPO_DB` (environment variable) points the server at another SQLite file, for test runs.
- `GET /api/player/{id}/profile` also returns `belief`: the engine's chance of flow at levels 1..5 after the latest wave (null before the first wave).
- **Dashboard** (`tempo/dashboard`, P2): `npm ci`, then `npm run dev` (http://localhost:5174). It has:
  - a player picker and summary tiles (flow rate, playstyle, skill, trend, current level)
  - level per wave and health lost per wave against the player's flow band
  - the engine belief and playstyle probabilities, with strengths and weaknesses
  - coaching tips with their evidence
  - a death heatmap and deaths by enemy type
  - fixed vs adaptive, the accuracy chart and the benchmark

  It polls every 3 s and falls back to `mocks/` when the server is down. Set `VITE_TEMPO_API` to use a server other than http://localhost:8000.
- **Real data (Kaggle):** `tempo/data/` holds real Call of Duty: Modern Warfare player stats (CC0) and a synthetic engagement dataset (CC BY 4.0, used only as a side check). `python -m ai.real_data` rebuilds `data/processed/`. Real percentiles now drive:
  - synthetic session accuracy
  - the simulated players' accuracy (`ai/players.py`, so the GRU was retrained)
  - the profile's accuracy strength/weakness cut-offs and the skill score
  - "typical" accuracy and headshot rate in tips

  Accuracy values in the API are unchanged in meaning (hits / shots), but expect real-shooter levels of about 10–25%. `data/README.md` has the details; `python -m ai.model_report` draws `docs/eval/5_model_accuracy.png`.
- Tests: `python -m pytest ai tests` from `tempo/` (`tests/` holds P4's analytics tests). Integration steps: `INTEGRATION.md`.
- `GET /api/bench` returns the simulated-player benchmark (`ai/bench.py`). `GET /api/engine` shows which engine options are on.
- Engine options, via environment variables, all off by default: `TEMPO_HOLD=2` (stay at least 2 waves at a new level), `TEMPO_CHANGE=1` (change detection), `TEMPO_PACING=1` (build-up, peak, relax). See `docs/eval/README.md` for why they are off.

## Simulated player model (P3)

Each simulated player has skill `s` (novice 1.5, average 3.0, expert 4.5) that grows by 0.03 per wave. For a wave at level `d`:
- `p_survive = 1 / (1 + exp(-1.5 * (s - d + 0.5)))`
- `damage_taken_ratio = clip(0.45 + 0.25 * (d - s) + noise(0, 0.1), 0, 1)`

Compare a fixed level 3 against `FlowBandit` and report the flow rate per player, averaged over 20 seeds.

## Starter prompts (paste after this file)

**P1, game:**
"Build `game/` as a plain HTML canvas + JS top-down arena game, our own design. WASD to move, click to shoot toward the mouse, enemies spawn from the edges in 30 s waves, health bar, simple shapes only. Read the difficulty params from the server response and apply them at the start of each wave. Track every field in the `POST /api/wave` body and send it after each wave. Show the current level on screen. Use `mocks/` until the server is up. Done when a full wave plays and posts valid JSON."

**P2, server + dashboard:**
"Build `server/app.py` with FastAPI + SQLite, implementing every endpoint in the contract. Call `ai/adaptive.py`, `ai/analytics.py` and `ai/tips.py` through the interfaces given, using stub functions until P3 and P4 push. Then build `dashboard/` in React + Vite + Recharts. It needs a player picker; a level-over-time line with flow markers; a bar chart of `belief`; a canvas death heatmap; cluster and tips cards; and the static vs adaptive eval bar chart. Poll the profile every 3 s. Done when the dashboard updates live while someone plays."

**P3, adaptive AI:**
"Implement `ai/adaptive.py` (Thompson sampling, Beta(1,1) per level, sample only within current +/- 1, force -1 after 2 deaths in a row) and `ai/sim.py` (simulated player model as specified). Write a quick test showing that the bandit moves a novice down and an expert up within 10 waves. Output the `/api/eval` JSON and save a matplotlib chart `eval.png`. Done when `run_eval()` returns real numbers."

**P4, analytics AI + slides:**
"Implement `ai/synth.py` (300 synthetic sessions from 3 archetypes: aggressive = high speed and low accuracy, cautious = high wall time and slow reaction, struggling = high damage), `ai/analytics.py` (features, log-transform skewed ones, StandardScaler, KMeans k=3, name clusters from their centroids) and `ai/tips.py`. tips.py sends only the stats JSON to the LLM, asks for 3 tips under 20 words each, and falls back to rule-based templates on any error. After 14:30, build 5 slides: problem, demo, how it works (diagram), evaluation chart, beyond games."

## Neon City environment (Python, added the night before)

A basic cyberpunk-style city scene in `city/neon_city.py`, drawn entirely in code with pygame-ce. It is our own art in the general neon-noir genre, not a copy of any existing game.

- Rainy night sky with a hazy pink moon
- Three parallax layers of skyscrapers with lit windows, blinking roof beacons and flickering neon signs (made-up names like VOLT, DATA BAR, PULSE)
- Flying cars in four sky lanes with headlights, tail lights and thruster glow
- Street traffic: cars and bikes with neon underglow
- 40 pedestrians in tech outfits (jackets, long coats, suits) with glowing trim and visors
- Holographic billboards with scanlines, street lamps, and wet-road reflections
- A player character you walk with A/D or the arrow keys, with a following camera

Run it from `tempo/`:

```powershell
python city/neon_city.py
```

Headless screenshot (used to test it): `python city/neon_city.py --screenshot city/preview.png`

Where it fits: this can become the look of the game instead of the plain canvas arena, if the team agrees at 9:00. The bandit and analytics only need the telemetry fields in the contract, so the art style does not change the API. Decide this first thing; switching the game client from JS to Python means the game posts to the server with `requests` or `httpx` instead of `fetch`.

## On hold (needs a teammate or the owner)

- **GitHub push is on hold.** The repo is https://github.com/False0604/ETERNALS and the local remote `origin` points there. The push was refused (403) because this PC's saved GitHub login is the account AryanBaswapur, which has no write access to it. Fix one of two ways, then run `git push -u origin main` from the `ETERNALS` folder:
  1. On GitHub, False0604 adds AryanBaswapur under Settings > Collaborators, and AryanBaswapur accepts the invite.
  2. Or log this PC in as False0604: `gh auth login`, then `gh auth setup-git`.
- The city was only tested headless (screenshot render). Open it once with a real window to check the frame rate on each laptop.
- Confirm with the organisers that bringing this template and the city scene is allowed.

## Neon City 3D (first-person, Blender models)

The 3D version replaces the 2D pygame scene as the main game. Everything in it is made in Blender from a script, then loaded into a three.js first-person game.

**Blender side** (`tempo/blender/build_city.py` + `textures.py`, needs Blender 5.3):
- Redesigned in the cyberpunk genre after looking at references (genre concept art and rainy Mong Kok night streets, viewed on Bing Images because Google showed a CAPTCHA). What we took from them: narrow canyon streets, stacks of lightbox and blade signs in mixed colours, AC units and window cages on every facade, rain-stained concrete, warm shop light at street level, coloured haze. Nothing is copied from any specific game.
- Textures are generated with numpy inside Blender (no downloaded images): rain-streaked concrete, three window atlases (lit and dark windows, blinds, silhouettes) with matching emission maps, metal panels, shop interiors, advert screens, asphalt and pavement.
- Every mass has bevelled edges and world-scale UVs. People are built with Blender's skin modifier (proper limbs, head, hair, glowing visor and jacket trim). Cars, taxi, flying car, bike and monorail train use real side profiles.
- 37 models: 21 buildings (megablock, arcology, glass tower, twin towers, corp HQ, Kowloon-style stack, capsule hotel, shophouse, container home, noodle shop, convenience store, arcade, clinic, bar, repair shop, data center, parking garage, patrol kiosk, market stalls, hotel, holo ad tower), 5 vehicles, 4 people, and props (streetlamp, holo board, vending machine, rubbish, monorail span, shard, exit gate).
- Renders a preview of each into `tempo/blender/renders/` (`_contact_sheet.png` shows them all) and exports GLB files to `tempo/game3d/public/models/` with sizes in `models.json`.
- Rebuild everything: `"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b -P blender/build_city.py` from `tempo/`. Rebuild one model: add `-- noodle_shop` at the end. Then `python blender/contact_sheet.py`.

**Game side** (`tempo/game3d/`, three.js 0.187 + Vite):
- First person. WASD to move, Shift to run, mouse or touchpad to look, left click to interact, Esc to pause.
- 4 levels: Shophouse Lane (built from the new street kit, see the next section), then Market Row, Hotel Strip, Tower District. Each level is a bigger city grid with more traffic. Collect every data shard, then click the green exit gate.
- Left click also talks to pedestrians. Their lines are fixed text for now; this is where the LLM goes later.
- Minimap bottom left: buildings, shards (cyan), exit gate (green), and you (pink arrow).
- Street dressing: wet reflective road (environment map of neon panels), magenta haze, coloured shop light spill, elevated monorail with a running train, cables strung across streets, vending machines and rubbish, and a distant skyline in the fog.
- Static objects are drawn with GPU instancing; level 3 doubled its frame rate in testing.
- Layout and level numbers live in `src/levels.js`. The adaptive engine (P3) should tune `LEVELS` (shard count, traffic, people) instead of the old arena params.
- Run: `cd tempo/game3d`, `npm install`, `npm run dev`, then open http://localhost:5175. Add `?debug` to the URL to play without mouse lock (used for automated testing).

**Not done yet / next:**
- AI integration: send level time and shard count to the server after each level, and let the bandit choose the next level's settings. NPC dialogue through the LLM.
- No sound.
- Tested in the browser pane with the debug hook (walking, collision, shard pickup, gate, level 2). Mouse lock itself needs a normal browser window, so try it once in Chrome.

## Environment pipeline: Blender to Unreal Engine 5 (state on 2026-12-17)

A more realistic version of the city is being built in `tempo/env/` as a two-stage pipeline: Blender builds the assets, Unreal Engine 5 is meant to light and render them. The same assets also feed the three.js game. Start with `tempo/env/README.md`, then `tempo/env/docs/` (AUDIT, PIPELINE, MATERIALS, ITERATION_01).

**Done and checked**

- Street-level kit (iteration 1), built from code in `tempo/env/blender/Scripts/`: 30 assets at real dimensions (12 m road with crossfall, 1 m granite kerbs, 600 mm paving, gully grates, manhole, 8 m LED street light, bollard, utility cabinet, window and solid facade bays, three shopfront types, piers, floor bands, parapets, AC units, downpipes, NOODLE BAR channel letters, pharmacy cross, faded laundry vinyl, info display, ground decals). Glass is split into separate meshes, so there are 34 meshes in total.
- 19 PBR texture sets generated with numpy (base colour, packed AO/roughness/metallic, normal, height where useful), plus a world-space wetness mask for puddles.
- Test street: 48 m of shophouses with a dead-end terrace at the west end and a T-junction to the east, 1327 placements, lit by street lights, shop panels and signs. Saved as `tempo/env/blender/Scenes/ETERNALS_StreetKit.blend`.
- Unreal transfer package in `tempo/env/blender/Exports/`: 34 FBX with collision, 53 textures, `manifest.json`, `layout.json`. All 34 FBX pass a Blender re-import check (`validation_report.md`).
- Before/after Blender renders from fixed cameras: `tempo/env/renders/compare_*.jpg`.
- The kit street is level 1 of the three.js game ("Shophouse Lane"). Files in `tempo/game3d/public/kit/` (GLBs, 512 px maps, `kit.json`), loader in `tempo/game3d/src/kit.js`. Materials are rebuilt from the same maps and parameters as Unreal.

**Rebuild commands** (from `tempo/env/blender`, Blender 5.3)

```
blender -b --factory-startup -P Scripts/pbr_textures.py -- --force    textures (about 1 min)
blender -b --factory-startup -P Scripts/build_kit.py                  kit, test street, renders
blender -b Scenes/ETERNALS_StreetKit.blend -P Scripts/export_ue.py    Unreal package + check
blender -b Scenes/ETERNALS_StreetKit.blend -P Scripts/export_web.py   three.js game files
blender -b --factory-startup -P Scripts/render_before.py              old-model comparison renders
```

**Game performance** (browser pane, RTX 4050 laptop): the first version of the kit level ran at 35 fps and stuttered. It now runs at 60 fps standing still and about 49 fps running and turning next to a shutter, with 3 of 300 frames slower than 34 ms. Fixes: real lights cut to 5 street lights and 2 signs, unlit materials for glass, window rooms, LEDs and sign faces, shader and texture warm-up before play, and resolution that adjusts itself (down to 60 %). Mouse look does not work inside the app's browser pane (pointer lock is refused), so test the game in Chrome at http://localhost:5175.

**Not done / open**

- Unreal Engine 5 is not installed on this PC. `tempo/env/unreal/ETERNALS/` (project, renderer config, `Content/Python/eternals_pipeline.py` for import, materials, level, lights, validation, screenshots) has never been opened. Whoever installs UE5 first: run `import eternals_pipeline as ep; ep.run_all()` and follow the checklist in `tempo/env/docs/PIPELINE.md`. Expect small property-name fixes and check the axis conversion on the kerb and street light.
- The game has not been played in a normal Chrome window since the performance fixes. Confirm it is smooth there.
- Look: upper facades are dark, colour is warm and nearly monochrome (only the green cross and cyan display as accents), shop interiors are placeholders, facades repeat along long frontages, no vehicles or street clutter in the kit street.
- No photo references exist. Collect them into `tempo/env/blender/References/` (see the README there).
- Repo size: the kit adds about 90 MB (Blender textures, Unreal package, game copies).

**Next**

Iteration 2: a few deliberate cyan and magenta sources with a reason to be there (karaoke bar, hotel blade sign, one large ad screen), balconies and an entrance lobby for facade variety, parked vehicles, rubbish and street clutter. Then the Unreal first import once UE5 is installed.

## Unreal game build (UE 5.9, state on 2026-12-17)

UE 5.9 is now installed and the game is built in the local project `MyProject` (backup of it from before this work: `MyProject/Saved/Backups/MyProject_before_eternals_2026-12-17.zip`). Scripts are in `tempo/env/unreal/game/`, start with its README. The street kit was imported with `eternals_pipeline.py`, which needed several fixes for 5.9 (collision was lost on import).

- Blender characters and props from `tempo/env/blender/Scripts/build_characters.py`: Resonance Core, Arc Carbine, five enemy types, Bastion, and armour parts for the operative, Vesper and AXIOM (worn on the stock UE mannequin, so they use its animations). Renders in `tempo/env/renders/chars/`.
- 13 synthesised sound effects (`tempo/env/audio/make_sfx.py`).
- 15 Blueprints written in the Blueprint graph DSL (`tempo/env/unreal/game/dsl/`): health, carbine, reload, dash, ammo drops, five cores per level with ambushes, checkpoints, extraction, ten levels, death and respawn, save/load, HUD, and a rules-based director that scores five skills and nudges difficulty by at most 0.12 per level. Telemetry is written to the log as JSON for the AI side to pick up.
- Played through with the test helpers: level 1 start to finish, level 2 Vesper defeat, level 6 Bastion, level 9 Vesper fight, level 10 AXIOM with relays, and the ending.
- Lighting pass (`eternals_pipeline.night_grade()`): the first import looked like a sepia daytime street. It now has manual exposure, a 4300 K white balance, mixed shop light temperatures with one magenta and one cyan shop, and dimmer shop interiors. Before/after: `tempo/env/renders/ue/`.

Open: levels 3-8 hazards in real play, balance and feel with a real mouse and keyboard, `CAM_wide` sits behind a facade, the extraction beacon is very bright up close.

### Iteration 2 of the Unreal game (2026-12-17)

Concept sheets for the characters are in `tempo/env/blender/References/characters/` (kept out of git, they are other people's pictures). New work, all in the scripts so it can be rebuilt:

- Characters rebuilt from the concepts: operative, Vesper, AXIOM, humanoid heavy and specialist bots, sentry, Bastion, plus a split carbine and first-person gloves (`Scripts/heroes.py`, armour fitted to the UE mannequin bones from `References/mannequin/manny_bones_cm.json`).
- Four new streets, one per pair of levels: Night Market, Junction and overpass, Back alleys, Tower plaza (`Scripts/streetprops.py`, `Scripts/build_streets.py`, `unreal/game/eternals_streets.py`).
- Gameplay: +15 HP per cleared level as the only healing, crouch and slide, cover with faster reloads, destructible cover in four stages, procedural gun animation (reload, inspect, recoil, sway), and a low-health screen and HUD glitch effect from 40 % that gets much stronger below 25 %.
- Performance: instanced geometry, fewer shadowed lights, and a graphics preset (F2). About 70 fps standalone on Medium on the RTX 4050 laptop.
- Fixed along the way: in Blender 5.3 joined meshes lost their material assignments (every character mesh was a single material), and the glow and energy master materials had never been saved to disk.

Open: balance with real mouse and keyboard; levels 3-8 were played through with the test scripts only.

## Next step: an AI difficulty model for the Unreal game

The Unreal game still adapts with the rules-based director from iteration 1. The next job is to replace that with a real model, built by the AI side (P3/P4) on top of `tempo/ai/` and the server, with the game side (us) supplying data and applying the result.

**What exists now**

- `BP_EternalsGI.AnalyzePerformance` scores five skills (accuracy, reaction time, survivability, efficiency, mobility) into a skill score, then `ApplyDifficulty` maps the score linearly to a difficulty of 0.65-1.45, moving at most 0.12 per check. Difficulty sets `AggressionMul`, `FireRateMul`, `AccuracyMul`, `ReactionDelay`, `ExtraEnemies` and `AmbushSize`. Enemy health is never changed. Checks run at every level end and every 45 s inside a level.
- At each level end the game logs one line, `[ETERNALS_TELEMETRY] {json}`, with `level, shots, hits, damage_taken, deaths, kills, time_s, dashes, avg_reaction_s, distance_cm, skill, tier, difficulty`.
- The hook for a model is already in place: set `bUseExternalModel` and `ExternalDifficulty` on the game instance and `ApplyDifficulty` uses that value instead of the rule (still clamped to 0.6-1.5 and the 0.12 step).
- `tempo/ai/adaptive.py` (`FlowBandit`, Thompson sampling over 5 levels) and `tempo/server/app.py` (`/api/session`, `/api/wave`, profile, tips, eval) were written for the 2D arena contract above, not for this game. The `tempo/ai/ue_bridge.py` that a comment in `BP_EternalsGI.bpdsl` mentions does not exist yet.

**Game side (us)**

1. Extend the telemetry with what iteration 2 added: seconds in cover, slides, seconds below 40 % health, cover pieces destroyed, health at level start and end, and one record per ambush (time to clear, damage taken, whether the player died).
2. Send it to the server instead of only logging it. Recommended: enable UE's HTTP Blueprint plugin and POST the JSON from `BP_EternalsGI` at level end and at each 45 s check; read the reply into `ExternalDifficulty` (or into the individual multipliers, see below). Fallback if the plugin is not wanted: a small `tempo/ai/ue_bridge.py` that tails `Saved/Logs/MyProject.log` and posts each telemetry line.
3. If the server does not answer within a second, keep the rules director. The game must never stall waiting for the model.

**AI side (P3/P4)**

1. A server endpoint for the Unreal game (for example `POST /api/ue/level`) that stores each record and returns the next settings.
2. Replace the single difficulty number with a settings vector: aggression, fire rate, aim spread, reaction delay, extra enemies, ambush size, hazard interval (levels 7-8) and how much cover to place. A contextual bandit or a small learned policy over these, with "flow" as the reward (the player survives, takes 20-70 % damage, clears ambushes in a target time band), fits the existing `FlowBandit` idea.
3. Update `sim.py` so the simulated player produces the new telemetry fields, and show in `/api/eval` that the model keeps more players in flow than the rules director does.
4. Keep the guardrails: never change enemy health, clamp every setting, limit the change per step, and always return something the game can apply.

**Done when** a full campaign run with the model switched on adapts level to level from the server's answers, falls back cleanly with the server off, and the eval chart beats the current rules director.

**Git:** everything is committed locally on `main`, nothing is pushed (see "On hold" above for the push permission problem).
