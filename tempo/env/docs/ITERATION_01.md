# Iteration 1: street-level kit

Date: 2026-12-17. Scope: the asset category the player sees most (road, kerb, paving, drainage, street lights, street furniture, modular facades, shopfronts, building services, three signs, decals), taken from Blender through to an Unreal-ready package.

## What changed

A new pipeline lives in `tempo/env/`. The old `tempo/blender/build_city.py` and the three.js game are untouched and still work.

Blender (verified here): 30 kit assets, 34 meshes once glass parts are split off, built from code at real dimensions. 19 PBR texture sets made from code. Every mesh has two UV sets, weighted normals, named material slots and, where the player can bump into it, UCX collision. A 48 m test street with a T-junction is assembled from 1186 linked duplicates in `Scenes/ETERNALS_StreetKit.blend` and lit with practical lights only: five 3000 K street lights, 38 shop ceiling panels, the noodle bar sign, the pharmacy cross and the info display, plus a dim moon and sky.

Things that make it read as built rather than generated:

- Walls have thickness and real openings. Windows sit 120 mm back in the reveal with frames, a meeting stile, a precast sill with a drip groove and a room behind the glass. About half the flats are lit, chosen per window.
- Every detail has a job. AC units hang on brackets under windows with their refrigerant lines going into the wall and a condensate hose. Downpipes run from parapet to a shoe at ground level on each building. Gully grates sit in the gutter at the low point of the road crossfall. Bollards stand in front of the noodle bar.
- Signs belong to businesses: lit channel letters for the noodle bar, a green cross for the pharmacy, faded unlit vinyl on the shuttered laundry. No random words, and only three lit signs on the whole street.
- Kerbs are 1 m granite lengths with 5 mm joints and a few millimetres of settlement each. Paving joints run on across sections. The road has a 2.5 % crossfall to the gutters.
- Staining is placed where water would leave it (below sills and vents, at the foot of a shutter, silt at a drain) as decals, not as one dirt pattern over everything.

Transfer package (verified here): `blender/Exports/` with 34 FBX files, 53 textures, `manifest.json`, `layout.json`. All 34 FBX files pass a re-import check in Blender.

Unreal (not verified, UE5 is not installed on this PC): `unreal/ETERNALS/` project with renderer config (Lumen, VSM, Nanite, DX12 SM6, no static lighting) and `eternals_pipeline.py`, which imports, builds 6 masters and 36 instances, assigns them, builds the level with lights, fog and post process, validates against the manifest and takes screenshots.

## Before and after

Same cameras, sky, haze and street light rig in both: `renders/compare_eye_street.jpg`, `renders/compare_eye_shopfront.jpg`, `renders/compare_wide.jpg`. Full size in `renders/before_*.png` and `renders/after_*.png`. These are Blender EEVEE renders. There are no Unreal screenshots yet.

## Remaining issues

- Unreal stage has never run. Expect property-name fixes in `eternals_pipeline.py` on the first run (post process overrides in particular change between 5.x releases) and a check of the axis conversion with the checklist in PIPELINE.md.
- Upper facades of the side streets are too dark in the Blender renders. The street lights only reach the first floor and sky fill barely registers through EEVEE's volumetrics. In Unreal, Lumen bounce and the sky light should help; if not, add soft uplight from shop spill and a little more sky.
- The colour balance is warm and almost monochrome. The cyberpunk identity is only hinted at (green cross, cyan display). Iteration 2 should add a small number of deliberate cyan and magenta sources with a story: a karaoke bar, a hotel blade sign, one large digital advertising screen.
- Shop interiors are placeholder: the same shelving in every shop, a partition wall between bays of the same shop, no counters except in the door bay.
- Facades repeat visibly along long frontages. Two window types and one solid bay are not enough; add balconies, a stair core and a ground floor entrance lobby.
- No vehicles, people, rubbish or street trees yet, so the street feels empty.
- No references folder. Real photo references should be collected (see `blender/References/README.md`) and checked against before iteration 2.
- The Blender texture generator and render take about 3 minutes; fine for now, but texture sets should be cached in CI if this runs often.

## Performance notes

Measured in Blender: the test street is 446,644 triangles over 1186 placements of 34 unique meshes. The heaviest single meshes are the info display (5490, mostly text) and the sign letters (2040). Window bays are 820 to 928 triangles including frames and room box; kerbs are 148.

Assumed for Unreal, to be measured on the RTX 4050 Laptop (6 GB):

- Nanite on all opaque meshes makes the triangle count a non-issue. Glass (222 placements) and decals are the only non-Nanite draws.
- The 38 shop rect lights are the biggest risk. With Virtual Shadow Maps each shadowed local light costs. If the GPU frame time is over budget, turn off shadows on the shop panels first (they are inside boxes and barely cast visible shadows), then merge to one light per shop.
- Texture memory: 53 textures at 1024 with mips, about 70 MB in BC formats. Comfortable.
- Lumen in software mode with mesh distance fields. Try hardware ray tracing later only if reflections in the wet road look wrong.
- Target: 1080p at 60 fps with TSR at 67 % screen percentage.

## In the three.js game

The kit street is level 1 of the game ("Shophouse Lane"); the three older levels follow it. The street now ends in a lower terrace at the west end, and the street buildings have flank walls where they meet the cross road.

Frame rate in the browser pane (about 800 x 800, RTX 4050 laptop): the first version ran at 35 fps against 48 for the old Market Row level. Turning parts off showed the cost was the local lights (18 point lights plus 5 spots), the lit window glass and the window room boxes. Now:

- only the 5 street lights and the 2 lit signs are real lights; shop rooms fake their bounce with a faint emissive
- glass, room cards, room boxes, LED lenses and sign faces use unlit materials
- shaders are compiled and textures uploaded before the level starts
- resolution drops by itself (down to 60 %) when frames stay slow, and climbs back when they are fast

Result: 60 fps standing still at 0.95 resolution with no frame spikes; 49 fps running and turning next to a shutter, with 3 of 300 frames over 34 ms. Not yet checked in a normal Chrome window, where mouse look works (pointer lock is refused inside the app's browser pane).
