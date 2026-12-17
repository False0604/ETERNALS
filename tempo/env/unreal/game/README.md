# ETERNALS game build (UE 5.9, MyProject)

Everything is built from these scripts inside the open editor (its MCP server on port 8000 runs Python and the Blueprint graph DSL). No C++.

- `eternals_assets.py` imports the Blender characters/props (`Scripts/build_characters.py`) and builds their materials.
- `eternals_game.py` creates the Blueprints (`build_shells`, `write_signatures`, `build_graphs` from `dsl/*.bpdsl`), defaults, level setup, project settings.
- `eternals_hud.py` builds WBP_HUD. `eternals_test.py` drives PIE tests (state, teleport, kill, set start level).
- SFX: `tempo/env/audio/make_sfx.py` (synthesised). Street kit import: `tempo/env/unreal/ETERNALS/Content/Python/eternals_pipeline.py` (fixed for 5.9).
- Backup of the project before this work: `MyProject/Saved/Backups/MyProject_before_eternals_2026-12-17.zip`.

## Tested in PIE
- Level 1: shooting, hits, kills, ammo/health drops, enemy bolts, 5 cores with ambushes, extraction, level analysis + telemetry, transition to level 2.
- Level 2: Vesper scripted defeat (camera, shots with no effect, fade, wake in doorway at 60%, cores kept, bots resume).
- Level 6: Bastion spawns after the 3rd core. Armour takes 0.8x damage, open vents take 2x, phase 2 at 50 %, death opens the exit once the cores are in, transition to level 7.
- Level 9: Vesper stands upright (yaw-only rotation). Phases 2/3/4 at 75/50/25 %, a core drops at phases 2 and 3, phase 3 summons 2 bots, death, cores, extraction, transition to level 10.
- Level 10: AXIOM phase 2 at 66 %, overload shield at 33 % blocks all damage, destroying both relays drops it, death powers down every bot, extraction runs the ending (`bEnding`), `NewCampaign` resets to level 1.
- Operative body and first-person arms both use `MI_Suit_Operative`.
- These fights were driven from `eternals_test.py` (teleport, apply damage), not with mouse and keyboard. Balance and feel still need a human play.

## Lighting
`eternals_pipeline.night_grade()` (in `tempo/env/unreal/ETERNALS/Content/Python`) is applied to `L_Eternals` and saved. Manual exposure (bias -1.0), 4300 K white balance, shop lights at about 550 lm with mixed 2900/4200/5600 K plus one magenta and one cyan shop, LED street heads at 4000 K, ceiling panels down from emissive 32 to 10. Before/after shots: `tempo/env/renders/ue/`.

## Not yet tested / open
- Levels 3-8 hazards and reinforcements in real play.
- `CAM_wide` from the Blender layout sits behind a facade, so it renders a wall.
- With fixed exposure, standing inside the extraction beacon floods the view cyan/green. Fine from a distance.
- External model hook: telemetry is printed as `[ETERNALS_TELEMETRY] {json}` in the log; `ExternalDifficulty`/`bUseExternalModel` on the game instance can drive difficulty. No bridge script written yet.
