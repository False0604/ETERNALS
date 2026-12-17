# FBX validation (Blender round trip)

Each FBX was imported back into an empty Blender scene and compared with the source mesh:
bounds (5 mm tolerance), UV set count, material slot order, triangle count and UCX hulls.
This proves the files are complete and correctly scaled. It does not prove how Unreal reads
them; that is the import checklist in docs/PIPELINE.md.

Result: 34 of 34 assets passed.

| Asset | Triangles | Collision hulls | Nanite | Result |
|---|---|---|---|---|
| SM_Arch_Bay_Solid | 234 | 0 | yes | OK |
| SM_Arch_Bay_WindowA | 928 | 0 | yes | OK |
| SM_Arch_Bay_WindowA_Glass | 24 | 0 | no | OK |
| SM_Arch_Bay_WindowB | 820 | 0 | yes | OK |
| SM_Arch_Bay_WindowB_Glass | 12 | 0 | no | OK |
| SM_Arch_FloorBand_3m | 108 | 0 | yes | OK |
| SM_Arch_Parapet_3m | 120 | 0 | yes | OK |
| SM_Arch_Pier | 108 | 0 | yes | OK |
| SM_Arch_Pier_Ground | 216 | 1 | yes | OK |
| SM_Arch_Shopfront_Door | 1036 | 1 | yes | OK |
| SM_Arch_Shopfront_Door_Glass | 36 | 0 | no | OK |
| SM_Arch_Shopfront_Shutter | 1530 | 1 | yes | OK |
| SM_Arch_Shopfront_Window | 1012 | 1 | yes | OK |
| SM_Arch_Shopfront_Window_Glass | 24 | 0 | no | OK |
| SM_Decal_Ground_Gum | 2 | 0 | no | OK |
| SM_Decal_Ground_OilStain | 2 | 0 | no | OK |
| SM_Decal_Ground_Silt | 2 | 0 | no | OK |
| SM_Decal_Ground_TyreScuff | 2 | 0 | no | OK |
| SM_Prop_ACUnit | 1412 | 0 | yes | OK |
| SM_Prop_Downpipe_320cm | 716 | 0 | yes | OK |
| SM_Prop_Downpipe_Shoe | 400 | 0 | yes | OK |
| SM_Prop_InfoDisplay | 5490 | 0 | yes | OK |
| SM_Sign_Blade_PharmacyCross | 648 | 0 | yes | OK |
| SM_Sign_Fascia_Laundry | 1160 | 0 | yes | OK |
| SM_Sign_Fascia_NoodleBar | 2040 | 0 | yes | OK |
| SM_Street_Bollard | 1280 | 1 | yes | OK |
| SM_Street_GullyGrate | 1460 | 0 | yes | OK |
| SM_Street_Kerb_1m | 148 | 1 | yes | OK |
| SM_Street_Light_8m | 1940 | 1 | yes | OK |
| SM_Street_ManholeCover | 1612 | 0 | yes | OK |
| SM_Street_Pavement_480x360cm | 12 | 1 | yes | OK |
| SM_Street_RoadMarking_Dash3m | 12 | 0 | yes | OK |
| SM_Street_Road_8m | 32 | 0 | yes | OK |
| SM_Street_UtilityCabinet | 840 | 1 | yes | OK |
