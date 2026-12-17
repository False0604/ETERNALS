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

## Iteration 2 (2026-12-17)

Controls: LMB fire, R reload, F inspect, C crouch (hold) or slide (press while running), SHIFT dash, F2 graphics preset.

- Healing: health carries between levels and the only repair is +15 HP when a level is cleared (no regeneration, bots drop ammo only). Dying respawns you at the health the level started with, at least 25.
- Low health: from 40 % a red edge, colour drain and an RGB split start (`M_PP_LowHealth`, driven by `MPC_Eternals`); below 25 % they ramp hard, and the health bar jitters, flickers, shows a ghost bar and corrupts its text.
- Crouch, slide, cover: sliding gives 0.4 s of immunity and a 1.3 s cooldown. Crouching with something solid between you and the nearest bot puts you in cover (COVER on the HUD, reloads 25 % faster); bots then lose sight and move to flank.
- Destructible cover (`BP_Cover`): concrete barriers, crate stacks and steel cabinets with four stages each (intact, chipped, cracked, rubble). Player shots, bot bolts (1.5x) and boss area attacks wear them down; rubble stops nothing.
- Gun animation is procedural (`UpdateGunPose`): bob, look sway, recoil, crouch and slide poses, a reload where the magazine drops out, the left hand fetches a new one and pulls the charging handle, an inspect on F, and an equip on spawn. The carbine is split into body, magazine and charging handle, with gloved first-person hands.
- Characters rebuilt from the concept sheets (see `tempo/env/blender/Scripts/heroes.py`): operative, Vesper, AXIOM, a humanoid heavy and specialist bot, the sentry and Bastion. Humanoid armour is modelled around the mannequin and exported in bone space; `eternals_game.build_parts` adds one component per part and generates `dsl/gen/*_parts.bpdsl`.
- Streets: levels 3-4 `L_NightMarket`, 5-6 `L_Junction`, 7-8 `L_BackAlley`, 9-10 `L_TowerPlaza` (layouts from `tempo/env/blender/Scripts/build_streets.py`, maps from `eternals_streets.build`). Gameplay points are tagged TargetPoints read by `BP_EternalsGM.LoadPoints`.
- Performance: geometry is instanced (Shophouse Lane went from 1,327 actors to 134 instanced components), only street-scale lights cast shadows or light the fog, and a Low/Medium/High preset (F2, Medium by default). Standalone on the RTX 4050 laptop with the editor still open, Night Market runs at about 70-74 fps with vsync off; with vsync on a 60 Hz screen it sits at 56-60.

Tested in PIE with the test helpers: gun poses, low-health ramp, cover detection, slide, cover destruction, levels 3 to 9 played through in one session (map changes, reinforcements, level 7-8 hazards, Bastion on 6, +15 HP carried), the level 2 Vesper scene, and Vesper and AXIOM on the plaza.

## Not yet tested / open
- Real mouse-and-keyboard play for balance and feel (the tests drive the game from scripts).
- `CAM_wide` from the Blender layout sits behind a facade, so it renders a wall.
- With fixed exposure, standing inside the extraction beacon floods the view cyan/green. Fine from a distance.
- External model hook: telemetry is printed as `[ETERNALS_TELEMETRY] {json}` in the log; `ExternalDifficulty`/`bUseExternalModel` on the game instance can drive difficulty. No bridge script written yet.
