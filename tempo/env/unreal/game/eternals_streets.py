"""ETERNALS iteration 2: builds the four extra street maps from Exports/streets/<Map>.json.

    import eternals_streets as es; es.build("L_NightMarket")      # or es.build_all()

Geometry is grouped into InstancedStaticMeshComponents, one per mesh and material combination, on one actor
per layout group, instead of one actor per piece (thousands of actors cost game-thread time every frame).
Lights, sky, fog and post process follow eternals_pipeline (night_grade); gameplay points become TargetPoints
tagged for BP_EternalsGM.LoadPoints.
"""
import json
import os
import sys

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
STREETS = os.path.join(REPO, "tempo", "env", "blender", "Exports", "streets")
MANIFEST = os.path.join(REPO, "tempo", "env", "blender", "Exports", "manifest.json")
PIPE = os.path.join(REPO, "tempo", "env", "unreal", "ETERNALS", "Content", "Python")
if PIPE not in sys.path:
    sys.path.insert(0, PIPE)
import eternals_pipeline as ep  # noqa: E402

MAPS = "/Game/Eternals/Maps"
BP = "/Game/Eternals/Blueprints"
ALL = ["L_NightMarket", "L_Junction", "L_BackAlley", "L_TowerPlaza"]
eal = unreal.EditorAssetLibrary


def _eas():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def _mesh_path(inst, manifest):
    if inst.get("path"):
        return inst["path"]
    a = manifest[inst["asset"]]
    return f"{ep.MESH_DIRS.get(a['category'], ep.ROOT)}/{inst['asset']}"


def _add_ism(actor, mesh, materials):
    sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    hs = sds.k2_gather_subobject_data_for_instance(actor)
    params = unreal.AddNewSubobjectParams(parent_handle=hs[0], new_class=unreal.InstancedStaticMeshComponent,
                                          blueprint_context=None)
    h, fail = sds.add_new_subobject(params)
    if not fail.is_empty():
        raise RuntimeError(str(fail))
    c = unreal.SubobjectDataBlueprintFunctionLibrary.get_object(unreal.SubobjectDataBlueprintFunctionLibrary.get_data(h))
    c.set_static_mesh(mesh)
    for i, m in materials.items():
        c.set_material(i, m)
    return c


def build_geometry(layout):
    manifest = json.load(open(MANIFEST))["assets"]
    eas = _eas()
    groups = {}
    for inst in layout["instances"]:
        key = (inst["group"], _mesh_path(inst, manifest), tuple(sorted(inst["overrides"].items())))
        groups.setdefault(key, []).append(inst)
    holders, n = {}, 0
    for (group, path, ov), insts in groups.items():
        mesh = eal.load_asset(path)
        if not mesh:
            unreal.log_warning(f"[ETERNALS] missing mesh {path}")
            continue
        holder = holders.get(group)
        if holder is None:
            holder = eas.spawn_actor_from_class(unreal.Actor, unreal.Vector(0, 0, 0))
            holder.set_actor_label(f"G_{group}")
            holder.set_folder_path(f"Street/{group}")
            holders[group] = holder
        mats = {}
        if ov:
            slots = manifest.get(insts[0]["asset"], {}).get("material_slots", [])
            for slot, mi in ov:
                if slot in slots:
                    m = eal.load_asset(f"{ep.MAT_DIR}/{mi}")
                    if m:
                        mats[slots.index(slot)] = m
        c = _add_ism(holder, mesh, mats)
        xf = []
        for i in insts:
            s = i.get("scale", [1, 1, 1])
            xf.append(unreal.Transform(location=i["location_cm"], rotation=[0, 0, i["yaw"]], scale=s))
        c.add_instances(xf, False, True)
        n += len(xf)
    return n


def build_lights(layout):
    eas = _eas()
    for e in layout["lights"]:
        cls = getattr(unreal, e["type"])
        r = e["rotation"]
        actor = eas.spawn_actor_from_class(cls, unreal.Vector(*e["location_cm"]),
                                           unreal.Rotator(roll=r["roll"], pitch=r["pitch"], yaw=r["yaw"]))
        actor.set_folder_path(f"Lighting/{e['role']}")
        comp = actor.get_component_by_class(unreal.LightComponent)
        if "kelvin" in e:
            comp.set_editor_property("use_temperature", True)
            comp.set_editor_property("temperature", float(e["kelvin"]))
        else:
            c = e.get("color", (1, 1, 1))
            comp.set_editor_property("light_color", unreal.Color(r=int(c[0] * 255), g=int(c[1] * 255), b=int(c[2] * 255), a=255))
        comp.set_editor_property("intensity_units", unreal.LightUnits.LUMENS)
        comp.set_editor_property("intensity", float(e["lumens"]))
        comp.set_editor_property("attenuation_radius", float(e.get("radius_cm", 1000)))
        # only street-scale lights cast shadows; shop, lantern and lamp lights are fill (shadow budget)
        comp.set_editor_property("cast_shadows", e["role"] in ("L_Street",))
        if e["type"] == "SpotLight":
            comp.set_editor_property("outer_cone_angle", e["outer_cone"])
            comp.set_editor_property("inner_cone_angle", e["inner_cone"])
        elif e["type"] == "RectLight":
            comp.set_editor_property("source_width", e["width_cm"])
            comp.set_editor_property("source_height", e["height_cm"])
            comp.set_editor_property("barn_door_angle", 70.0)
    # moon, sky, fog and post process as on Shophouse Lane
    moon = eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 5000), unreal.Rotator(roll=0, pitch=-60, yaw=30))
    mc = moon.get_component_by_class(unreal.LightComponent)
    mc.set_editor_property("intensity", 0.15)
    mc.set_editor_property("use_temperature", True)
    mc.set_editor_property("temperature", 9500.0)
    moon.set_folder_path("Lighting/L_Moon")
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 3000))
    sc = sky.get_component_by_class(unreal.SkyLightComponent)
    sc.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    sc.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_CAPTURED_SCENE)
    sc.set_editor_property("real_time_capture", False)
    sc.set_editor_property("lower_hemisphere_is_black", False)
    sky.set_folder_path("Lighting/Sky")
    fog = eas.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0, 0, 0))
    fc = fog.get_component_by_class(unreal.ExponentialHeightFogComponent)
    fc.set_editor_property("fog_density", 0.015)
    fc.set_editor_property("fog_height_falloff", 0.08)
    fc.set_editor_property("enable_volumetric_fog", True)
    fc.set_editor_property("volumetric_fog_scattering_distribution", 0.4)
    fog.set_folder_path("Lighting/Sky")
    ppv = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0))
    ppv.set_editor_property("unbound", True)
    s = ppv.get_editor_property("settings")
    for k, v in {"dynamic_global_illumination_method": unreal.DynamicGlobalIlluminationMethod.LUMEN,
                 "reflection_method": unreal.ReflectionMethod.LUMEN, "bloom_threshold": 1.0,
                 "film_grain_intensity": 0.0}.items():
        s.set_editor_property("override_" + k, True)
        s.set_editor_property(k, v)
    ppv.set_editor_property("settings", s)
    ppv.set_folder_path("Lighting/PostProcess")


def build_gameplay(layout):
    eas = _eas()
    for p in layout["points"]:
        a = eas.spawn_actor_from_class(unreal.TargetPoint, unreal.Vector(*p["location_cm"]),
                                       unreal.Rotator(roll=0, pitch=0, yaw=p.get("yaw", 0.0)))
        a.tags = [unreal.Name(t) for t in p["tags"]]
        a.set_actor_label("TP_" + "_".join(p["tags"]))
        a.set_folder_path("Gameplay/Points")
    st = layout["player_start"]
    ps = eas.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(*st["location_cm"]),
                                    unreal.Rotator(roll=0, pitch=0, yaw=st["yaw"]))
    ps.set_folder_path("Gameplay")
    nv = layout["nav"]
    nav = eas.spawn_actor_from_class(unreal.NavMeshBoundsVolume, unreal.Vector(*nv["center_cm"]))
    nav.set_actor_scale3d(unreal.Vector(*nv["scale"]))
    nav.set_actor_label("ET_NavBounds")
    nav.set_folder_path("Gameplay")
    cube = eal.load_asset("/Engine/BasicShapes/Cube")
    blockers = list(layout.get("blockers", []))
    blockers.append({"location_cm": [nv["center_cm"][0], nv["center_cm"][1], 4200], "scale": [80, 80, 0.5]})
    for i, b in enumerate(blockers):
        a = eas.spawn_actor_from_object(cube, unreal.Vector(*b["location_cm"]))
        a.set_actor_scale3d(unreal.Vector(*b["scale"]))
        a.set_actor_hidden_in_game(True)
        a.static_mesh_component.set_collision_profile_name("BlockAll")
        a.static_mesh_component.set_editor_property("can_ever_affect_navigation", False)
        a.set_actor_label(f"ET_Block{i}")
        a.set_folder_path("Gameplay")


def build(name):
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    layout = json.load(open(os.path.join(STREETS, name + ".json")))
    path = f"{MAPS}/{name}"
    if eal.does_asset_exist(path):
        les.load_level(path)
        for a in _eas().get_all_level_actors():
            _eas().destroy_actor(a)
    else:
        les.new_level(path)
    n = build_geometry(layout)
    build_lights(layout)
    build_gameplay(layout)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    world.get_world_settings().set_editor_property("default_game_mode", eal.load_asset(f"{BP}/BP_EternalsGM").generated_class())
    ep.night_grade()
    import eternals_game as eg
    eg.add_pp_blendable()
    les.save_current_level()
    return {"map": name, "instances": n, "lights": len(layout["lights"]), "points": len(layout["points"])}


def build_all():
    return [build(n) for n in ALL]


def instance_open_level():
    """Performance: replaces every StaticMeshActor in the open level with instanced components, grouped by
    outliner folder, mesh and materials (used on Shophouse Lane, which was built one actor per piece)."""
    eas = _eas()
    groups = {}
    for a in eas.get_all_level_actors():
        if not isinstance(a, unreal.StaticMeshActor) or a.get_actor_label().startswith("ET_"):
            continue
        c = a.static_mesh_component
        mesh = c.get_editor_property("static_mesh")
        if not mesh or a.is_hidden_ed():
            continue
        mats = tuple(c.get_material(i).get_path_name() if c.get_material(i) else "" for i in range(c.get_num_materials()))
        key = (str(a.get_folder_path()), mesh.get_path_name(), mats)
        groups.setdefault(key, []).append(a)
    holders, n = {}, 0
    for (folder, mesh_path, mats), actors in groups.items():
        holder = holders.get(folder)
        if holder is None:
            holder = eas.spawn_actor_from_class(unreal.Actor, unreal.Vector(0, 0, 0))
            holder.set_actor_label("G_" + folder.replace("/", "_"))
            holder.set_folder_path(folder or "Street")
            holders[folder] = holder
        mesh = eal.load_asset(mesh_path)
        c = _add_ism(holder, mesh, {i: eal.load_asset(m) for i, m in enumerate(mats) if m})
        c.add_instances([a.get_actor_transform() for a in actors], False, True)
        for a in actors:
            eas.destroy_actor(a)
        n += len(actors)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    return {"converted": n, "components": len(groups), "holders": len(holders)}
