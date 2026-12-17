"""ETERNALS: Blender export package -> Unreal Engine 5 (editor Python).

UNTESTED. Unreal was not installed on the machine this was written on. The API calls follow the
UE 5.x editor scripting API, but expect small fixes on the first run. Fix problems in the Blender
source (tempo/env/blender/Scripts) when the cause is the asset, here when the cause is the import.

Run in the editor (Output Log, Python mode, or Tools > Execute Python Script):
    import eternals_pipeline as ep; ep.run_all()
or step by step:
    ep.import_textures(); ep.import_meshes(); ep.build_materials(); ep.assign_materials()
    ep.build_level(); ep.validate(); ep.screenshots()

Reads tempo/env/blender/Exports (manifest.json, layout.json, FBX/, Textures/).
Writes /Game/Environment/... assets, /Game/Maps/L_StreetKit_Test and Saved/ETERNALS_ImportReport.md.
"""
import json
import os

import unreal

PROJECT = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
# ETERNALS_EXPORTS lets another project (for example the game project) import straight from the repo
EXPORTS = os.environ.get("ETERNALS_EXPORTS") or os.path.normpath(os.path.join(PROJECT, "..", "..", "blender", "Exports"))
MANIFEST = os.path.join(EXPORTS, "manifest.json")
LAYOUT = os.path.join(EXPORTS, "layout.json")

ROOT = "/Game/Environment"
MESH_DIRS = {"Street": f"{ROOT}/Street", "Architecture": "/Game/Architecture", "Props": "/Game/Props",
             "Signage": "/Game/Props/Signage", "Decals": f"{ROOT}/Decals"}
TEX_DIR = "/Game/Textures"
MAT_DIR = "/Game/Materials"
MASTER_DIR = "/Game/Materials/Master"
MAP = "/Game/Maps/L_StreetKit_Test"

tools = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary


def _manifest():
    with open(MANIFEST) as f:
        return json.load(f)


def _log(msg):
    unreal.log(f"[ETERNALS] {msg}")


# ------------------------------------------------------------------ textures
def import_textures():
    m = _manifest()
    tasks = []
    for name, t in m["textures"].items():
        task = unreal.AssetImportTask()
        task.filename = os.path.join(EXPORTS, t["file"])
        task.destination_path = f"{TEX_DIR}/{t['file'].split('/')[1]}"
        task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.save = False
        tasks.append((task, t))
    tools.import_asset_tasks([t for t, _ in tasks])
    comp = {"Default": unreal.TextureCompressionSettings.TC_DEFAULT,
            "Normalmap": unreal.TextureCompressionSettings.TC_NORMALMAP,
            "Masks": unreal.TextureCompressionSettings.TC_MASKS,
            "Grayscale": unreal.TextureCompressionSettings.TC_GRAYSCALE}
    for task, t in tasks:
        path = f"{task.destination_path}/{task.destination_name}"
        tex = eal.load_asset(path)
        if not tex:
            unreal.log_error(f"[ETERNALS] texture failed: {path}")
            continue
        tex.set_editor_property("srgb", t["srgb"])
        tex.set_editor_property("compression_settings", comp[t["compression"]])
        tex.set_editor_property("flip_green_channel", t["flip_green"])     # maps are OpenGL, Unreal is DirectX
        tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD)
        if t["compression"] == "Normalmap":
            tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP)
        eal.save_loaded_asset(tex)
    _log(f"textures imported: {len(tasks)}")


# ------------------------------------------------------------------ meshes
def _fbx_options():
    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", True)
    ui.set_editor_property("import_as_skeletal", False)
    ui.set_editor_property("import_materials", False)       # materials are rebuilt from the texture maps
    ui.set_editor_property("import_textures", False)
    ui.set_editor_property("import_animations", False)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH)
    sm = ui.get_editor_property("static_mesh_import_data")
    sm.set_editor_property("combine_meshes", True)
    sm.set_editor_property("auto_generate_collision", False)   # UCX_ hulls come with the FBX
    sm.set_editor_property("generate_lightmap_u_vs", False)    # UV1 "UVLightmap" is already in the file
    sm.set_editor_property("normal_import_method", unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS_AND_TANGENTS)
    sm.set_editor_property("convert_scene", True)
    sm.set_editor_property("force_front_x_axis", False)
    sm.set_editor_property("convert_scene_unit", False)
    sm.set_editor_property("import_uniform_scale", 1.0)
    return ui


def import_meshes():
    m = _manifest()
    tasks = []
    for name, a in m["assets"].items():
        task = unreal.AssetImportTask()
        task.filename = os.path.join(EXPORTS, a["fbx"])
        task.destination_path = MESH_DIRS.get(a["category"], ROOT)
        task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.save = False
        task.options = _fbx_options()
        tasks.append((task, a))
    tools.import_asset_tasks([t for t, _ in tasks])
    for task, a in tasks:
        path = f"{task.destination_path}/{task.destination_name}"
        mesh = eal.load_asset(path)
        if not mesh:
            unreal.log_error(f"[ETERNALS] mesh failed: {path}")
            continue
        ns = mesh.get_editor_property("nanite_settings")
        ns.set_editor_property("enabled", bool(a["nanite"]))
        mesh.set_editor_property("nanite_settings", ns)
        mesh.set_editor_property("light_map_coordinate_index", 1)
        eal.save_loaded_asset(mesh)
    _log(f"meshes imported: {len(tasks)}")


# ------------------------------------------------------------------ master materials
def _new_material(name):
    path = f"{MASTER_DIR}/{name}"
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    return tools.create_asset(name, MASTER_DIR, unreal.Material, unreal.MaterialFactoryNew())


def _tex_param(mat, name, sampler, x, y, default=None):
    e = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("sampler_type", sampler)
    if default:
        e.set_editor_property("texture", eal.load_asset(default))
    return e


def _scalar(mat, name, value, x, y):
    e = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", value)
    return e


def _vector(mat, name, value, x, y):
    e = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", unreal.LinearColor(*value, 1.0))
    return e


def _op(mat, cls, x, y):
    return mel.create_material_expression(mat, cls, x, y)


S = unreal.MaterialSamplerType
P = unreal.MaterialProperty


def _surface_core(mat, masked=False, decal=False):
    """BaseColor * Tint, ORM unpack (AO, Roughness * RoughnessMul, Metallic), Normal, optional wetness."""
    bc = _tex_param(mat, "BaseColor", S.SAMPLERTYPE_COLOR, -1200, -300, f"{TEX_DIR}/Concrete/T_Concrete_BC")
    orm = _tex_param(mat, "ORM", S.SAMPLERTYPE_MASKS, -1200, 0, f"{TEX_DIR}/Concrete/T_Concrete_ORM")
    nrm = _tex_param(mat, "Normal", S.SAMPLERTYPE_NORMAL, -1200, 300, f"{TEX_DIR}/Concrete/T_Concrete_N")
    tint = _vector(mat, "Tint", (1, 1, 1), -900, -420)
    mul = _op(mat, unreal.MaterialExpressionMultiply, -700, -300)
    mel.connect_material_expressions(bc, "RGB", mul, "A")
    mel.connect_material_expressions(tint, "", mul, "B")
    rmul = _scalar(mat, "RoughnessMul", 1.0, -900, 120)
    rough = _op(mat, unreal.MaterialExpressionMultiply, -700, 60)
    mel.connect_material_expressions(orm, "G", rough, "A")
    mel.connect_material_expressions(rmul, "", rough, "B")

    # world-space wetness (32 m tile), switched on per instance; same mask as the Blender preview
    wpos = _op(mat, unreal.MaterialExpressionWorldPosition, -1500, 600)
    mask = _op(mat, unreal.MaterialExpressionComponentMask, -1350, 600)
    mask.set_editor_property("r", True)
    mask.set_editor_property("g", True)
    div = _op(mat, unreal.MaterialExpressionDivide, -1250, 600)
    div.set_editor_property("const_b", 3200.0)
    mel.connect_material_expressions(wpos, "", mask, "")
    mel.connect_material_expressions(mask, "", div, "A")
    wet = _tex_param(mat, "Wetness", S.SAMPLERTYPE_LINEAR_GRAYSCALE, -1100, 600,
                     f"{TEX_DIR}/MacroWetness/T_MacroWetness_M")
    mel.connect_material_expressions(div, "", wet, "UVs")
    sw_amt = _scalar(mat, "WetnessAmount", 0.0, -1100, 850)
    wamt = _op(mat, unreal.MaterialExpressionMultiply, -900, 650)
    mel.connect_material_expressions(wet, "R", wamt, "A")
    mel.connect_material_expressions(sw_amt, "", wamt, "B")
    dark = _op(mat, unreal.MaterialExpressionLinearInterpolate, -450, -300)
    darkened = _op(mat, unreal.MaterialExpressionMultiply, -600, -200)
    darkened.set_editor_property("const_b", 0.55)
    mel.connect_material_expressions(mul, "", darkened, "A")
    mel.connect_material_expressions(mul, "", dark, "A")
    mel.connect_material_expressions(darkened, "", dark, "B")
    mel.connect_material_expressions(wamt, "", dark, "Alpha")
    rlerp = _op(mat, unreal.MaterialExpressionLinearInterpolate, -450, 60)
    rlerp.set_editor_property("const_b", 0.04)
    mel.connect_material_expressions(rough, "", rlerp, "A")
    mel.connect_material_expressions(wamt, "", rlerp, "Alpha")
    # wet surfaces flatten the normal: lerp toward (0,0,1). FlattenNormal is a material function, not an expression
    up = _op(mat, unreal.MaterialExpressionConstant3Vector, -650, 380)
    up.set_editor_property("constant", unreal.LinearColor(0, 0, 1, 1))
    nflat = _op(mat, unreal.MaterialExpressionLinearInterpolate, -450, 300)
    mel.connect_material_expressions(nrm, "RGB", nflat, "A")
    mel.connect_material_expressions(up, "", nflat, "B")
    mel.connect_material_expressions(wamt, "", nflat, "Alpha")

    mel.connect_material_property(dark, "", P.MP_BASE_COLOR)
    mel.connect_material_property(rlerp, "", P.MP_ROUGHNESS)
    mel.connect_material_property(nflat, "", P.MP_NORMAL)
    if not decal:
        mel.connect_material_property(orm, "B", P.MP_METALLIC)
        mel.connect_material_property(orm, "R", P.MP_AMBIENT_OCCLUSION)
    if masked:
        mel.connect_material_property(bc, "A", P.MP_OPACITY_MASK)
    if decal:
        mel.connect_material_property(bc, "A", P.MP_OPACITY)


def build_masters():
    # Surface: every opaque PBR material (concrete, asphalt, metals, paint, tile, rubber)
    m = _new_material("M_Master_Surface")
    _surface_core(m)
    mel.recompile_material(m)

    # Masked: road paint and anything with cut-out wear
    m = _new_material("M_Master_Masked")
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    _surface_core(m, masked=True)
    mel.recompile_material(m)

    # Decal: mesh decals (rain streaks, ground grime) through the DBuffer
    m = _new_material("M_Master_Decal")
    m.set_editor_property("material_domain", unreal.MaterialDomain.MD_DEFERRED_DECAL)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    _surface_core(m, decal=True)
    mel.recompile_material(m)

    # Glass: thin clear glazing, translucent with per-pixel surface lighting so it shows reflections
    m = _new_material("M_Master_Glass")
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    m.set_editor_property("translucency_lighting_mode", unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    col = _vector(m, "Tint", (0.02, 0.025, 0.025), -500, -200)
    op = _scalar(m, "Opacity", 0.14, -500, 0)
    rg = _scalar(m, "Roughness", 0.04, -500, 150)
    mel.connect_material_property(col, "", P.MP_BASE_COLOR)
    mel.connect_material_property(op, "", P.MP_OPACITY)
    mel.connect_material_property(rg, "", P.MP_ROUGHNESS)
    mel.recompile_material(m)

    # Interior: room card behind windows. Base colour plus emissive scaled per instance (lit / dark flats)
    m = _new_material("M_Master_Interior")
    bc = _tex_param(m, "BaseColor", S.SAMPLERTYPE_COLOR, -700, -200, f"{TEX_DIR}/Interior/T_Interior_BC")
    em = _tex_param(m, "Emissive", S.SAMPLERTYPE_COLOR, -700, 100, f"{TEX_DIR}/Interior/T_Interior_E")
    k = _scalar(m, "EmissiveStrength", 1.0, -700, 350)
    mul = _op(m, unreal.MaterialExpressionMultiply, -400, 150)
    mel.connect_material_expressions(em, "RGB", mul, "A")
    mel.connect_material_expressions(k, "", mul, "B")
    mel.connect_material_property(bc, "RGB", P.MP_BASE_COLOR)
    mel.connect_material_property(mul, "", P.MP_EMISSIVE_COLOR)
    r = _scalar(m, "Roughness", 0.9, -400, 350)
    mel.connect_material_property(r, "", P.MP_ROUGHNESS)
    mel.recompile_material(m)

    # Emissive: LED lenses, sign faces, screens. Colour * strength * optional diffuser mask
    m = _new_material("M_Master_Emissive")
    col = _vector(m, "Color", (1, 1, 1), -800, -100)
    k = _scalar(m, "EmissiveStrength", 5.0, -800, 100)
    mask = _tex_param(m, "EmissiveMask", S.SAMPLERTYPE_COLOR, -800, 300, f"{TEX_DIR}/Diffuser/T_Diffuser_E")
    use = _scalar(m, "UseMask", 0.0, -800, 550)
    lerp = _op(m, unreal.MaterialExpressionLinearInterpolate, -550, 300)
    lerp.set_editor_property("const_a", 1.0)
    mel.connect_material_expressions(mask, "R", lerp, "B")
    mel.connect_material_expressions(use, "", lerp, "Alpha")
    a = _op(m, unreal.MaterialExpressionMultiply, -550, 0)
    mel.connect_material_expressions(col, "", a, "A")
    mel.connect_material_expressions(k, "", a, "B")
    b = _op(m, unreal.MaterialExpressionMultiply, -300, 100)
    mel.connect_material_expressions(a, "", b, "A")
    mel.connect_material_expressions(lerp, "", b, "B")
    mel.connect_material_property(b, "", P.MP_EMISSIVE_COLOR)
    base = _vector(m, "BaseColor", (0.6, 0.6, 0.6), -300, -250)
    mel.connect_material_property(base, "", P.MP_BASE_COLOR)
    mel.recompile_material(m)
    _log("master materials built")


# ------------------------------------------------------------------ material instances
# Unreal emissive is in nits-like units relative to exposure; Blender strengths are scaled so the
# street at EV100 around -1 matches the Blender preview. Tune EMISSIVE_SCALE once, not per instance.
EMISSIVE_SCALE = 8.0


def build_materials():
    build_masters()
    m = _manifest()
    for mi_name, spec in m["materials"].items():
        path = f"{MAT_DIR}/{mi_name}"
        if eal.does_asset_exist(path):
            eal.delete_asset(path)
        mi = tools.create_asset(mi_name, MAT_DIR, unreal.MaterialInstanceConstant,
                                unreal.MaterialInstanceConstantFactoryNew())
        parent = eal.load_asset(f"{MASTER_DIR}/{spec['master']}")
        mel.set_material_instance_parent(mi, parent)
        tex = spec["textures"]
        prm = spec["params"]

        def tparam(param, key):
            if key in tex:
                folder = tex[key].split("_")[1]
                mel.set_material_instance_texture_parameter_value(mi, param, eal.load_asset(f"{TEX_DIR}/{folder}/{tex[key]}"))

        if spec["master"] in ("M_Master_Surface", "M_Master_Masked", "M_Master_Decal"):
            tparam("BaseColor", "BC")
            tparam("ORM", "ORM")
            tparam("Normal", "N")
            if prm.get("tint"):
                mel.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(*prm["tint"], 1))
            if prm.get("color") and "BC" not in tex:
                mel.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(*prm["color"], 1))
            if prm.get("rough_mul"):
                mel.set_material_instance_scalar_parameter_value(mi, "RoughnessMul", prm["rough_mul"])
            mel.set_material_instance_scalar_parameter_value(mi, "WetnessAmount", 1.0 if prm.get("wet") else 0.0)
        elif spec["master"] == "M_Master_Interior":
            tparam("BaseColor", "BC")
            tparam("Emissive", "E")
            mel.set_material_instance_scalar_parameter_value(mi, "EmissiveStrength", prm.get("emit", 1.0) * EMISSIVE_SCALE)
        elif spec["master"] == "M_Master_Emissive":
            mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*prm["color"], 1))
            mel.set_material_instance_scalar_parameter_value(mi, "EmissiveStrength", prm.get("emit", 1.0) * EMISSIVE_SCALE)
            if "E" in tex:
                tparam("EmissiveMask", "E")
                mel.set_material_instance_scalar_parameter_value(mi, "UseMask", 1.0)
        mel.update_material_instance(mi)
        eal.save_loaded_asset(mi)
    _log(f"material instances built: {len(m['materials'])}")


def assign_materials():
    m = _manifest()
    for name, a in m["assets"].items():
        mesh = eal.load_asset(f"{MESH_DIRS.get(a['category'], ROOT)}/{name}")
        if not mesh:
            continue
        for i, mi_name in enumerate(a["material_slots"]):
            mi = eal.load_asset(f"{MAT_DIR}/{mi_name}")
            if mi:
                mesh.set_material(i, mi)
        eal.save_loaded_asset(mesh)
    _log("materials assigned")


# ------------------------------------------------------------------ level
def _rot(r):
    return unreal.Rotator(roll=r.get("roll", 0.0), pitch=r["pitch"], yaw=r["yaw"])


def _light_common(comp, e):
    if "kelvin" in e:
        comp.set_editor_property("use_temperature", True)
        comp.set_editor_property("temperature", float(e["kelvin"]))
        comp.set_editor_property("light_color", unreal.Color(255, 255, 255, 255))
    elif "color" in e:
        c = e["color"]
        comp.set_editor_property("light_color", unreal.Color(int(c[0] * 255), int(c[1] * 255), int(c[2] * 255), 255))
    comp.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)


def build_level():
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if eal.does_asset_exist(MAP):
        les.load_level(MAP)
        for actor in eas.get_all_level_actors():
            eas.destroy_actor(actor)
    else:
        les.new_level(MAP)
    m = _manifest()
    with open(LAYOUT) as f:
        lay = json.load(f)

    # geometry: one StaticMeshActor per placement. All opaque kit meshes are Nanite, so the instance
    # count costs little; see docs/PIPELINE.md for converting repeated pieces to ISM/HISM.
    for inst in lay["instances"]:
        a = m["assets"].get(inst["asset"])
        if not a:
            continue
        mesh = eal.load_asset(f"{MESH_DIRS.get(a['category'], ROOT)}/{inst['asset']}")
        if not mesh:
            continue
        loc = unreal.Vector(*inst["location_cm"])
        actor = eas.spawn_actor_from_object(mesh, loc, unreal.Rotator(0, 0, inst["yaw"]))
        actor.set_folder_path(f"Street/{inst['group']}")
        comp = actor.static_mesh_component
        for slot, mi_name in inst["overrides"].items():
            if slot in a["material_slots"]:
                comp.set_material(a["material_slots"].index(slot), eal.load_asset(f"{MAT_DIR}/{mi_name}"))

    # practical lights from the Blender sockets, in photometric units
    for e in lay["lights"]:
        t = e.get("type")
        if not t:
            continue
        cls = getattr(unreal, t)
        actor = eas.spawn_actor_from_class(cls, unreal.Vector(*e["location_cm"]), _rot(e["rotation"]))
        actor.set_folder_path(f"Lighting/{e['role']}")
        comp = actor.get_component_by_class(unreal.LightComponent)
        _light_common(comp, e)
        if t == "DirectionalLight":
            comp.set_editor_property("intensity", e["lux"])
            comp.set_editor_property("atmosphere_sun_light", False)
            continue
        comp.set_editor_property("intensity_units", unreal.LightUnits.LUMENS)
        comp.set_editor_property("intensity", float(e["lumens"]))
        comp.set_editor_property("attenuation_radius", float(e.get("radius_cm", 1000)))
        if t == "SpotLight":
            comp.set_editor_property("outer_cone_angle", e["outer_cone"])
            comp.set_editor_property("inner_cone_angle", e["inner_cone"])
            comp.set_editor_property("source_radius", e.get("source_radius_cm", 10))
        elif t == "RectLight":
            comp.set_editor_property("source_width", e["width_cm"])
            comp.set_editor_property("source_height", e["height_cm"])
            comp.set_editor_property("barn_door_angle", 70.0)
        elif t == "PointLight":
            comp.set_editor_property("source_radius", e.get("source_radius_cm", 10))

    # sky fill, haze and exposure
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 3000))
    sc = sky.get_component_by_class(unreal.SkyLightComponent)
    sc.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    sc.set_editor_property("real_time_capture", True)
    sc.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
    sc.set_editor_property("lower_hemisphere_is_black", False)
    sc.set_editor_property("intensity", 0.6)
    sc.set_editor_property("light_color", unreal.Color(110, 125, 160, 255))
    sky.set_folder_path("Lighting/Sky")

    fog = eas.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0, 0, 0))
    fc = fog.get_component_by_class(unreal.ExponentialHeightFogComponent)
    fc.set_editor_property("fog_density", 0.015)
    fc.set_editor_property("fog_height_falloff", 0.08)
    fc.set_editor_property("enable_volumetric_fog", True)   # renamed from volumetric_fog in 5.9
    fc.set_editor_property("volumetric_fog_scattering_distribution", 0.4)
    fc.set_editor_property("volumetric_fog_extinction_scale", 1.0)
    fc.set_editor_property("fog_inscattering_luminance", unreal.LinearColor(0.02, 0.025, 0.04, 1))
    fog.set_folder_path("Lighting/Sky")

    ppv = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0))
    ppv.set_editor_property("unbound", True)
    s = ppv.get_editor_property("settings")
    overrides = {
        "dynamic_global_illumination_method": unreal.DynamicGlobalIlluminationMethod.LUMEN,
        "reflection_method": unreal.ReflectionMethod.LUMEN,
        "auto_exposure_method": unreal.AutoExposureMethod.AEM_HISTOGRAM,
        "auto_exposure_min_brightness": -3.0,       # EV100 range for a lit night street
        "auto_exposure_max_brightness": 1.0,
        "auto_exposure_bias": 0.5,
        "bloom_intensity": 0.25,                    # glow only on genuinely bright sources
        "bloom_threshold": 1.0,
        "vignette_intensity": 0.2,
        "film_grain_intensity": 0.0,
        "lumen_scene_lighting_quality": 1.0,
        "lumen_final_gather_quality": 1.0,
        "lumen_reflection_quality": 1.0,
    }
    for k, v in overrides.items():
        try:
            s.set_editor_property("override_" + k, True)
            s.set_editor_property(k, v)
        except Exception as exc:                    # property names shift between 5.x versions
            unreal.log_warning(f"[ETERNALS] post process {k} not set: {exc}")
    ppv.set_editor_property("settings", s)
    ppv.set_folder_path("Lighting/PostProcess")

    for c in lay["cameras"]:
        cam = eas.spawn_actor_from_class(unreal.CineCameraActor, unreal.Vector(*c["location_cm"]), _rot(c["rotation"]))
        cam.set_actor_label(c["name"])
        cam.set_folder_path("Cameras")

    player = eas.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(-2200, 250, 100), unreal.Rotator(0, 0, 10))
    player.set_folder_path("Gameplay")
    les.save_current_level()
    _log(f"level built: {len(lay['instances'])} placements, {len(lay['lights'])} lights")


# ------------------------------------------------------------------ validation and screenshots
def validate():
    """Checks every imported mesh against manifest.json and writes Saved/ETERNALS_ImportReport.md."""
    m = _manifest()
    rows, bad = [], 0
    for name, a in sorted(m["assets"].items()):
        mesh = eal.load_asset(f"{MESH_DIRS.get(a['category'], ROOT)}/{name}")
        issues = []
        if not mesh:
            issues.append("not imported")
        else:
            box = mesh.get_bounding_box()
            size = [(box.max.x - box.min.x) / 100, (box.max.y - box.min.y) / 100, (box.max.z - box.min.z) / 100]
            if any(abs(x - y) > 0.01 for x, y in zip(size, a["bounds_m"])):
                issues.append(f"size {[round(x, 3) for x in size]} m != {a['bounds_m']} (scale or axis wrong)")
            if mesh.get_editor_property("nanite_settings").enabled != a["nanite"]:
                issues.append("nanite flag")
            if unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem).get_num_uv_channels(mesh, 0) < 2:
                issues.append("lightmap UV missing")
            mats = [mesh.get_material(i).get_name() if mesh.get_material(i) else None
                    for i in range(len(a["material_slots"]))]
            if mats != a["material_slots"]:
                issues.append(f"materials {mats}")
            body = mesh.get_editor_property("body_setup")
            hulls = len(body.get_editor_property("agg_geom").get_editor_property("convex_elems")) if body else 0
            if hulls != a["collision_hulls"]:
                issues.append(f"{hulls} collision hulls, expected {a['collision_hulls']}")
        bad += bool(issues)
        rows.append(f"| {name} | {'OK' if not issues else '; '.join(issues)} |")
    out = os.path.join(PROJECT, "Saved", "ETERNALS_ImportReport.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write("# Unreal import validation\n\n")
        f.write(f"{len(m['assets']) - bad} of {len(m['assets'])} meshes match the Blender manifest.\n\n")
        f.write("Also check by eye: SM_Street_Kerb_1m chamfer faces the road; SM_Arch_Bay_WindowA sill is on the\n")
        f.write("street side; SM_Street_Light_8m arm reaches over the road. If all three are mirrored, the\n")
        f.write("axis conversion is wrong: fix the FBX axis settings in export_ue.py, not the actors.\n\n")
        f.write("| Asset | Result |\n|---|---|\n" + "\n".join(rows) + "\n")
    _log(f"validation: {len(m['assets']) - bad}/{len(m['assets'])} OK, report at {out}")


def screenshots():
    """High-res shots from the three comparison cameras (same positions as the Blender renders)."""
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for actor in eas.get_all_level_actors():
        if isinstance(actor, unreal.CineCameraActor) and actor.get_actor_label().startswith("CAM_"):
            name = actor.get_actor_label().replace("CAM_", "ue_")
            unreal.AutomationLibrary.take_high_res_screenshot(1600, 900, f"{name}.png", camera=actor)
    _log("screenshots queued (Saved/Screenshots)")


def fix_collision():
    """Interchange in UE 5.9 drops the UCX_ hulls from these FBX files, and the road and paving never had
    hulls. For a walkable level, every mesh except decals uses its render mesh as collision."""
    m = _manifest()
    n = 0
    for name, a in m["assets"].items():
        mesh = eal.load_asset(f"{MESH_DIRS.get(a['category'], ROOT)}/{name}")
        if not mesh:
            continue
        body = mesh.get_editor_property("body_setup")
        if a["category"] == "Decals":
            body.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
        else:
            body.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            n += 1
        eal.save_loaded_asset(mesh)
    _log(f"collision: complex-as-simple on {n} meshes")


def night_grade(seed=7):
    """Lighting pass for the open level (L_StreetKit_Test or the game's L_Eternals).

    The first import looked like a sepia daytime street: every light was 3000-3500 K against a 6500 K
    white balance, histogram exposure could lift the frame down to EV100 -3, and the shop rooms were
    lit by 3400 lm rect lights plus a ceiling panel at emissive 32. This fixes exposure at a manual
    value, sets white balance to 4300 K so tungsten reads warm and LED reads neutral, mixes shop colour
    temperatures, and adds two accent shops (magenta karaoke, cyan 24h store).
    """
    import random
    rng = random.Random(seed)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    shop_mix = [("k", 2900)] * 5 + [("k", 4200)] * 4 + [("k", 5600)] * 2 + [("c", (255, 60, 170)), ("c", (40, 220, 255))]
    shop_lm = 550.0
    for a in eas.get_all_level_actors():
        comp = a.get_component_by_class(unreal.LightComponent)
        folder = str(a.get_folder_path() or "")
        if not comp:
            continue
        if folder == "Lighting/L_Shop":
            kind, v = rng.choice(shop_mix)
            if kind == "k":
                comp.set_editor_property("use_temperature", True)
                comp.set_editor_property("temperature", float(v))
                comp.set_editor_property("light_color", unreal.Color(255, 255, 255, 255))
                comp.set_editor_property("intensity", shop_lm * rng.uniform(0.7, 1.2))
            else:
                comp.set_editor_property("use_temperature", False)
                comp.set_editor_property("light_color", unreal.Color(r=v[0], g=v[1], b=v[2], a=255))
                comp.set_editor_property("intensity", shop_lm * 0.45)
        elif folder == "Lighting/L_Street":
            comp.set_editor_property("temperature", 4000.0)    # LED street heads
            comp.set_editor_property("intensity", 6000.0)
        elif folder == "Lighting/L_Moon":
            comp.set_editor_property("temperature", 9500.0)
            comp.set_editor_property("intensity", 0.15)
        # performance: only street-scale lights cast shadows or light the volumetric fog
        big = folder in ("Lighting/L_Street", "Lighting/L_Moon", "Lighting/L_Flood")
        comp.set_editor_property("cast_shadows", big)
        comp.set_editor_property("volumetric_scattering_intensity", 1.0 if big else 0.0)
    for a in eas.get_all_level_actors():
        if isinstance(a, unreal.SkyLight):
            sc = a.get_component_by_class(unreal.SkyLightComponent)
            sc.set_editor_property("intensity", 0.45)
            sc.set_editor_property("light_color", unreal.Color(r=95, g=120, b=190, a=255))
            sc.recapture_sky()
        elif isinstance(a, unreal.ExponentialHeightFog):
            fc = a.get_component_by_class(unreal.ExponentialHeightFogComponent)
            fc.set_editor_property("fog_inscattering_luminance", unreal.LinearColor(0.012, 0.02, 0.045, 1))
        elif isinstance(a, unreal.PostProcessVolume):
            s = a.get_editor_property("settings")
            overrides = {
                "auto_exposure_method": unreal.AutoExposureMethod.AEM_MANUAL,
                "auto_exposure_apply_physical_camera_exposure": False,
                "auto_exposure_bias": -1.0,
                "white_temp": 4300.0,
                "color_saturation": unreal.Vector4(1.0, 1.0, 1.0, 1.05),
                "color_contrast": unreal.Vector4(1.0, 1.0, 1.0, 1.08),
                "color_gamma_shadows": unreal.Vector4(0.97, 0.99, 1.04, 1.0),   # slightly blue shadows
                "bloom_intensity": 0.35,
                "vignette_intensity": 0.3,
            }
            for k, v in overrides.items():
                s.set_editor_property("override_" + k, True)
                s.set_editor_property(k, v)
            a.set_editor_property("settings", s)
    for name, param, value in (("MI_LED_Panel", "EmissiveStrength", 10.0),
                               ("MI_Interior_Lit", "EmissiveStrength", 0.5),
                               ("MI_Render_Interior", "Tint", unreal.LinearColor(0.34, 0.31, 0.27, 1))):
        mi = eal.load_asset(f"{MAT_DIR}/{name}")
        if not mi:
            continue
        if isinstance(value, float):
            mel.set_material_instance_scalar_parameter_value(mi, param, value)
        else:
            mel.set_material_instance_vector_parameter_value(mi, param, value)
        mel.update_material_instance(mi)
        eal.save_loaded_asset(mi)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    _log("night grade applied")


def run_all():
    import_textures()
    import_meshes()
    build_materials()
    assign_materials()
    fix_collision()
    build_level()
    night_grade()
    validate()
