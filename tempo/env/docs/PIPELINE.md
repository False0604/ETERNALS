# Blender to Unreal Engine 5 pipeline

Blender builds the world (geometry, UVs, texture maps, collision, layout). Unreal makes it look finished (materials rebuilt from those maps, lights, fog, exposure, performance). Both stages read the same names and the same numbers, so a change starts in Blender and flows through.

```
tempo/env/
  blender/
    Scripts/         pbr_textures.py  kit_common.py  kit_assets.py  build_kit.py  export_ue.py  render_before.py
    Scenes/          ETERNALS_StreetKit.blend (generated)
    Textures/        T_<Set>_<Map>.png (generated)
    Exports/         the transfer package: FBX/, Textures/, manifest.json, layout.json, validation_report.md
    References/      photo references (see README there)
  unreal/ETERNALS/   UE5 project: ETERNALS.uproject, Config/, Content/Python/eternals_pipeline.py
  renders/           before_*, after_*, compare_* (same cameras)
  docs/              AUDIT.md, PIPELINE.md, MATERIALS.md, ITERATION_01.md
```

## Reproduce everything

From `tempo/env/blender`, with `B` set to Blender 5.3:

```powershell
$B = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
```

```powershell
& $B -b --factory-startup -P Scripts/pbr_textures.py -- --force
```

```powershell
& $B -b --factory-startup -P Scripts/build_kit.py
```

```powershell
& $B -b Scenes/ETERNALS_StreetKit.blend -P Scripts/export_ue.py
```

```powershell
& $B -b --factory-startup -P Scripts/render_before.py
```

For the three.js game (`tempo/game3d`, level 1 "Shophouse Lane"):

```powershell
& $B -b Scenes/ETERNALS_StreetKit.blend -P Scripts/export_web.py
```

This writes `tempo/game3d/public/kit/`: one GLB per mesh (geometry and slot names only), the maps at 512 px (JPEG, PNG where there is alpha or a normal map, about 7 MB in total) and `kit.json` with materials, 1327 placements, lights and colliders in three.js space (Blender x, y, z becomes x, z, -y). `src/kit.js` rebuilds the materials from the same maps and parameters as Unreal, including the world-space wetness.

The texture step takes about a minute, the kit build about 8 seconds, the three renders about 2 minutes on the RTX 4050, the export and round-trip check about 30 seconds. `build_kit.py -- --no-render` skips the renders; `build_kit.py -- eye_street` renders one camera.

Then in Unreal (5.4 or later, untested so far): open `unreal/ETERNALS/ETERNALS.uproject`, pick the installed engine version when asked, and run in the Output Log (Python):

```python
import eternals_pipeline as ep; ep.run_all(); ep.screenshots()
```

## Conventions

Units are metres in Blender. The FBX is written with the unit scale applied, so Unreal reads centimetres and nothing is scaled at import (Import Uniform Scale 1.0, Convert Scene Unit off).

Axes: Blender is right-handed Z up, Unreal is left-handed Z up. The FBX is written X forward, Z up. A Blender point (x, y, z) lands at Unreal (x, -y, z). Blender yaw becomes Unreal yaw with the sign flipped. `layout.json` already contains converted positions and rotations.

Every asset's street side faces Blender -Y (Unreal +Y). Props have their origin at ground level in the centre of the footprint. Wall modules have their origin at the bottom centre of the front face and extend into the building along +Y, so they snap edge to edge on a 3.0 m grid and stack every 3.2 m (4.5 m for the ground floor).

Names are shared between the two programs:

| Thing | Blender | Unreal |
|---|---|---|
| Mesh | `SM_<Category>_<Name>` | same, in `/Game/Environment/Street`, `/Game/Architecture`, `/Game/Props`, `/Game/Props/Signage`, `/Game/Environment/Decals` |
| Translucent part of a mesh | `<Mesh>_Glass` (separate FBX) | same, Nanite off |
| Collision | `UCX_<Mesh>_NN` inside the mesh's FBX | imported as convex hulls |
| Material | `M_<Name>` (preview only) | `MI_<Name>` instance of a master in `/Game/Materials/Master` |
| Texture | `T_<Set>_<Map>.png` | `T_<Set>_<Map>` in `/Game/Textures/<Set>` |

Dots are not allowed in names because Unreal rejects them; `export_ue.py` stops with an error if it finds one.

UV0 (`UVMap`) holds tiling UVs made by box projection in object space at each material's coverage (for example concrete repeats every 2.4 m, granite every 1 m), so texel density is the same on every asset and joints in paving line up across sections. Unique items (window interiors, sign faces, decals) keep hand-set UVs. UV1 (`UVLightmap`) is a non-overlapping unwrap. Lumen does not need it; it is there in case static lighting is ever turned on.

Normals: bevelled edges get weighted normals, applied into the mesh before export. Unreal must import normals and tangents rather than recompute them.

## What export_ue.py does

For each kit object it selects the mesh plus its UCX hulls and writes one FBX (`FBX/<Category>/<Mesh>.fbx`) with modifiers applied, face smoothing, tangent space, no materials or textures embedded. It copies every texture set the kit uses, writes `manifest.json` (per asset: FBX path, category, Nanite flag, material slot order, companions, light sockets, triangle count, hull count, bounds, UV sets; per material: master, maps and parameters; per texture: sRGB, compression, green flip, coverage) and `layout.json` (1186 placements with material overrides, 47 lights with photometric targets, 3 cameras).

Then it re-imports every FBX into an empty Blender scene and checks bounds to 5 mm, UV set count, material slot order, triangle count and hull count. Current result: 34 of 34 pass (`Exports/validation_report.md`). This shows the files are complete and correctly sized. It says nothing about how Unreal reads them.

## What eternals_pipeline.py does in Unreal

1. `import_textures()` imports all maps and sets their type: base colour and emissive sRGB; ORM as Masks (linear); normals as Normalmap with Flip Green Channel on, because the maps are OpenGL style and Unreal expects DirectX; height and wetness as Grayscale.
2. `import_meshes()` imports each FBX with the classic importer: no materials, no textures, no auto collision, no lightmap UV generation, import normals and tangents, Convert Scene on, Force Front X Axis off. It then turns Nanite on for every opaque mesh and off for glass and decals, and sets the lightmap coordinate index to 1. `Config/DefaultEngine.ini` turns off the Interchange FBX path so these options apply.
3. `build_materials()` builds six masters and 36 instances (see MATERIALS.md).
4. `assign_materials()` puts the instances on the mesh slots in manifest order.
5. `build_level()` creates `/Game/Maps/L_StreetKit_Test` with every placement, overrides (wall colour per building, lit or dark flats), practical lights in lumens and Kelvin, a sky light, volumetric height fog, an unbound post process volume (Lumen GI and reflections, histogram exposure, low bloom, no grain), the three comparison cameras and a player start.
6. `validate()` compares every imported mesh with the manifest and writes `Saved/ETERNALS_ImportReport.md`.
7. `screenshots()` takes 1600 x 900 shots from the comparison cameras into `Saved/Screenshots`.

## First import checklist (do this the first time Unreal opens the project)

1. Run `ep.run_all()` and read the Output Log for `[ETERNALS]` errors.
2. Open `Saved/ETERNALS_ImportReport.md`. Every row should say OK.
3. Drop `SM_Street_Kerb_1m` at the origin. Its chamfered edge should face Unreal +Y. Drop `SM_Street_Light_8m`: the arm reaches toward +Y. If both are mirrored, change `axis_forward`/`axis_up` in `export_ue.py`, re-export and re-import. Do not rotate actors to compensate.
4. Turn on Nanite visualisation (Lit > Nanite Visualization > Triangles). Facades, kerbs and props should be Nanite; glass and decals should not.
5. Check collision with `Show > Collision` on a kerb, bollard and street light.
6. Look at a window up close: the frame, reveal and sill should be dark and crisp, the glass faint, the interior card lit or dark per flat.
7. Compare `ue_eye_street.png` with `renders/after_eye_street.png`.

If an asset looks wrong in Unreal, find the cause in Blender first (scale, normals, UVs, slot order) and fix it in `kit_assets.py` or `kit_common.py`, then rebuild and re-export. Keep Unreal-side fixes to import settings and material parameters.

## Known limits of this transfer

- Blender's preview shaders are not exported. Unreal rebuilds every material from the maps and the parameters in `manifest.json`. AO is only an approximation in Blender (multiplied into base colour); in Unreal it goes to the AO input.
- Mesh decals use the Deferred Decal domain in Unreal. In Blender they are alpha-blended planes 2 to 4 mm off the surface, so they look slightly different.
- Emissive brightness does not convert exactly. `EMISSIVE_SCALE` in `eternals_pipeline.py` is the one knob to match the Blender look once exposure is settled.
- Blender light watts do not map to lumens. `layout.json` carries real-world targets per light role instead (street light 7000 lm at 3000 K, shop panels 3400 lm at 3500 K and so on).
- Each placement becomes its own StaticMeshActor. With Nanite this is acceptable at 1186 actors. For bigger levels, convert repeated pieces (floor bands, kerbs, window bays) to instanced components with Actor Merging > Batch, or move the layout into Packed Level Actors.
