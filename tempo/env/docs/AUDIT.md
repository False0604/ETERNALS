# Environment audit (iteration 0)

Date: 2026-12-17. Written before any changes to the environment.

## Software on the build PC

| Item | Found |
|---|---|
| Blender | 5.3.1, at `C:\Program Files\Blender Foundation\Blender 5.3`. EEVEE is the only raster engine listed; Cycles also available. FBX exporter (`io_scene_fbx`) and numpy 2.3.4 are present. |
| Unreal Engine 5 | Not installed. No Epic Games folder, no `HKLM\SOFTWARE\EpicGames\Unreal Engine` key, no `.uproject` anywhere under the user folder. |
| GPU | NVIDIA GeForce RTX 4050 Laptop, 6 GB VRAM. This is the only hardware we know will run the game, so it is the performance target until the team says otherwise. |
| Other | Node and Python for the existing three.js game and FastAPI server. |

Because UE5 is missing, Stage 2 of the pipeline is set up as a project scaffold plus editor Python scripts. None of the Unreal side has been run yet. Everything in `tempo/env/unreal/` must be treated as untested until someone opens it in UE5 and works through the import checklist in `PIPELINE.md`.

## What exists today

- `tempo/blender/build_city.py` and `textures.py` build 37 models from code and export GLB for the three.js game in `tempo/game3d/`. Preview renders and a contact sheet are in `tempo/blender/renders/`.
- `tempo/game3d/` is the playable game: first person, eye height 1.7 m, roads 12 m kerb to kerb, blocks 52 m, 3 levels, data shards and an exit gate. Layout rules are in `src/levels.js`.
- No `references/` folder. The handoff says reference images (rainy Mong Kok streets, genre concept art) were only looked at in a browser and not saved.

## Visual and technical problems in the current models

These are the reasons the current scene reads as generated rather than built.

1. Geometry is unit cubes scaled to size. Walls have no thickness, windows are painted on a texture rather than recessed, and there are no sills, frames, mullions or reveals. Silhouettes are boxes.
2. Signs are placed by random choice of word, colour, height and position (`sign_cluster`). Words like `CYBERWARE` sit next to `TAILOR` at random heights, often overlapping. Every sign glows at full strength, so nothing reads as the main light source.
3. Every lit surface is pure emission at strength 3 to 8 with saturated colours. There is no hierarchy between street lights, shop light and signage.
4. Materials have a base colour only. Roughness and metallic are single numbers, there are no normal, AO or height maps, and the same concrete texture is used on walls, ledges, kerbs and roofs.
5. Wear is uniform: the concrete texture has the same vertical streaks everywhere, regardless of whether the surface is sheltered or exposed.
6. Each model is joined into one mesh with many materials, so nothing can be instanced, LODed or collided separately.
7. UVs are planar per face in world units (good for texel density) but there is no second UV set for lightmaps, and text meshes have no usable UVs.
8. AC units, pipes and roof antennas are placed randomly, with no relation to windows, floors or rooms.
9. No collision geometry. The game uses footprint boxes from `models.json`.
10. No naming convention beyond the model name. Materials are named by key (`win0`, `neon_pink_5`).

What is worth keeping: real-world scale in metres, origins at ground centre, the colour palette (cyan, magenta, amber over dark concrete), the canyon street layout, and the scripted, reproducible build.

## Gameplay constraints the new kit must respect

- Player eye height 1.7 m, collision radius 0.45 m, walk 5.5 m/s, run 10 m/s.
- Roads 12 m wide kerb to kerb. Buildings sit 1.5 m back from the lot edge, so pavements are at least 3 m deep.
- Data shards and the exit gate must stay visible against the background, so the environment cannot be brighter or more saturated than those pickups.

## Plan for iteration 1

Leave the three.js pipeline alone so the game keeps working. Build a new pipeline in `tempo/env/`:

- `blender/` holds the scripts, the saved `.blend`, generated PBR textures and the FBX export package.
- `unreal/` holds the UE5 project scaffold and editor scripts.
- `docs/` holds this audit, the pipeline guide and material notes.

First asset category: the street-level kit (road, kerb, paving, gutter drain, streetlamp, bollard, utility cabinet, modular facade pieces, one lightbox sign). This is what the player sees at 1.7 m eye height for the whole game, so it gives the most visible improvement per asset.
