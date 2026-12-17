"""ETERNALS game assets: import the Blender character/prop package and build their materials.

Run inside the Unreal Editor (Python):
    import eternals_assets as ea; ea.run_all()

Reads tempo/env/blender/Exports/characters.json and Exports/Characters/*.fbx (built by
Scripts/build_characters.py). Writes /Game/Eternals/Meshes/<group>/SM_* and /Game/Eternals/Materials/*.
"""
import json
import os

import unreal

REPO = os.environ.get("ETERNALS_REPO", r"C:\Users\mrdab\OneDrive\Desktop\ETERNALS")
EXPORTS = os.path.join(REPO, "tempo", "env", "blender", "Exports")
INFO = os.path.join(EXPORTS, "characters.json")

MESH_ROOT = "/Game/Eternals/Meshes"
MAT_DIR = "/Game/Eternals/Materials"

tools = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary
P = unreal.MaterialProperty


def _log(m):
    unreal.log(f"[ETERNALS] {m}")


def _info():
    with open(INFO) as f:
        return json.load(f)


def _new_material(name, folder=MAT_DIR):
    path = f"{folder}/{name}"
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    return tools.create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())


def _expr(m, cls, x, y):
    return mel.create_material_expression(m, cls, x, y)


def _scalar(m, name, v, x, y):
    e = _expr(m, unreal.MaterialExpressionScalarParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", v)
    return e


def _vector(m, name, v, x, y):
    e = _expr(m, unreal.MaterialExpressionVectorParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", unreal.LinearColor(*v, 1.0))
    return e


def build_masters():
    # Opaque hard-surface: tint, roughness, metallic, plus a faint world-space grime so flat panels read as worn
    m = _new_material("M_Char_Master")
    m.set_editor_property("used_with_skeletal_mesh", True)
    tint = _vector(m, "Tint", (0.2, 0.2, 0.2), -800, -200)
    rough = _scalar(m, "Roughness", 0.5, -800, 100)
    metal = _scalar(m, "Metallic", 0.5, -800, 250)
    noise = _expr(m, unreal.MaterialExpressionNoise, -1000, -50)
    noise.set_editor_property("scale", 0.02)
    noise.set_editor_property("levels", 3)
    lerp = _expr(m, unreal.MaterialExpressionLinearInterpolate, -500, -150)
    lerp.set_editor_property("const_a", 0.75)
    lerp.set_editor_property("const_b", 1.0)
    mel.connect_material_expressions(noise, "", lerp, "Alpha")
    mul = _expr(m, unreal.MaterialExpressionMultiply, -300, -200)
    mel.connect_material_expressions(tint, "", mul, "A")
    mel.connect_material_expressions(lerp, "", mul, "B")
    mel.connect_material_property(mul, "", P.MP_BASE_COLOR)
    mel.connect_material_property(rough, "", P.MP_ROUGHNESS)
    mel.connect_material_property(metal, "", P.MP_METALLIC)
    # HitFlash: set from Blueprint on damage (dynamic material instance)
    flash = _scalar(m, "HitFlash", 0.0, -800, 400)
    fcol = _vector(m, "FlashColor", (1.0, 0.9, 0.7), -800, 550)
    fm = _expr(m, unreal.MaterialExpressionMultiply, -300, 450)
    mel.connect_material_expressions(flash, "", fm, "A")
    mel.connect_material_expressions(fcol, "", fm, "B")
    mel.connect_material_property(fm, "", P.MP_EMISSIVE_COLOR)
    mel.recompile_material(m)

    # Emissive glow: colour * strength, pulse optional
    m = _new_material("M_Glow_Master")
    col = _vector(m, "Color", (1, 0.5, 0.1), -800, -100)
    k = _scalar(m, "EmissiveStrength", 10.0, -800, 100)
    pulse_amt = _scalar(m, "PulseAmount", 0.0, -800, 250)
    pulse_spd = _scalar(m, "PulseSpeed", 2.0, -800, 400)
    t = _expr(m, unreal.MaterialExpressionTime, -1000, 330)
    tm = _expr(m, unreal.MaterialExpressionMultiply, -650, 360)
    mel.connect_material_expressions(t, "", tm, "A")
    mel.connect_material_expressions(pulse_spd, "", tm, "B")
    sn = _expr(m, unreal.MaterialExpressionSine, -500, 360)
    mel.connect_material_expressions(tm, "", sn, "")
    pa = _expr(m, unreal.MaterialExpressionMultiply, -350, 300)
    mel.connect_material_expressions(sn, "", pa, "A")
    mel.connect_material_expressions(pulse_amt, "", pa, "B")
    one = _expr(m, unreal.MaterialExpressionAdd, -200, 250)
    one.set_editor_property("const_b", 1.0)
    mel.connect_material_expressions(pa, "", one, "A")
    a = _expr(m, unreal.MaterialExpressionMultiply, -450, 0)
    mel.connect_material_expressions(col, "", a, "A")
    mel.connect_material_expressions(k, "", a, "B")
    b = _expr(m, unreal.MaterialExpressionMultiply, -100, 50)
    mel.connect_material_expressions(a, "", b, "A")
    mel.connect_material_expressions(one, "", b, "B")
    mel.connect_material_property(b, "", P.MP_EMISSIVE_COLOR)
    base = _vector(m, "BaseColor", (0.05, 0.05, 0.05), -300, -250)
    mel.connect_material_property(base, "", P.MP_BASE_COLOR)
    mel.recompile_material(m)

    # Translucent energy: shield dome, light columns, attack telegraphs (fresnel rim + opacity)
    m = _new_material("M_Energy_Master")
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("two_sided", True)
    col = _vector(m, "Color", (0.1, 0.8, 1.0), -800, -100)
    k = _scalar(m, "EmissiveStrength", 3.0, -800, 50)
    base_op = _scalar(m, "BaseOpacity", 0.15, -800, 200)
    fr = _expr(m, unreal.MaterialExpressionFresnel, -800, 350)
    add = _expr(m, unreal.MaterialExpressionAdd, -550, 250)
    mel.connect_material_expressions(base_op, "", add, "A")
    mel.connect_material_expressions(fr, "", add, "B")
    a = _expr(m, unreal.MaterialExpressionMultiply, -550, -50)
    mel.connect_material_expressions(col, "", a, "A")
    mel.connect_material_expressions(k, "", a, "B")
    b = _expr(m, unreal.MaterialExpressionMultiply, -300, 50)
    mel.connect_material_expressions(a, "", b, "A")
    mel.connect_material_expressions(add, "", b, "B")
    mel.connect_material_property(b, "", P.MP_EMISSIVE_COLOR)
    mel.recompile_material(m)
    # save the masters: an unsaved master only lives in editor memory and every instance breaks on reload
    for n in ("M_Char_Master", "M_Glow_Master", "M_Energy_Master"):
        eal.save_loaded_asset(eal.load_asset(f"{MAT_DIR}/{n}"), False)
    _log("character masters built")


def _mi(name, parent):
    """Material instance by name: updated in place if it exists (deleting it would drop every mesh's reference)."""
    path = f"{MAT_DIR}/{name}"
    if eal.does_asset_exist(path):
        mi = eal.load_asset(path)
    else:
        mi = tools.create_asset(name, MAT_DIR, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, eal.load_asset(f"{MAT_DIR}/{parent}"))
    return mi


def relink_materials():
    """Re-assigns every character/prop mesh's material slots from characters.json."""
    info = _info()
    n = 0
    for name, a in info["assets"].items():
        mesh = eal.load_asset(f"{MESH_ROOT}/{a.get('group', 'misc').capitalize()}/{name}")
        if not mesh:
            continue
        for i, slot in enumerate(a["material_slots"]):
            mi = eal.load_asset(f"{MAT_DIR}/MI{slot[1:]}")
            if mi:
                mesh.set_material(i, mi)
        if name == "SM_ShieldDome":
            mesh.set_material(0, eal.load_asset(f"{MAT_DIR}/MI_Energy_Shield"))
        eal.save_loaded_asset(mesh)
        n += 1
    return n


def build_instances():
    info = _info()
    for name, spec in info["materials"].items():
        mi_name = "MI" + name[1:]   # M_Char_Armor -> MI_Char_Armor
        c = spec["color"]
        if spec["kind"] == "surface":
            mi = _mi(mi_name, "M_Char_Master")
            mel.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(*c, 1))
            mel.set_material_instance_scalar_parameter_value(mi, "Roughness", spec["rough"])
            mel.set_material_instance_scalar_parameter_value(mi, "Metallic", spec["metal"])
        else:
            mi = _mi(mi_name, "M_Glow_Master")
            mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*c, 1))
            mel.set_material_instance_scalar_parameter_value(mi, "EmissiveStrength", spec["emit"])
        mel.update_material_instance(mi)
        eal.save_loaded_asset(mi)
    # extras used by gameplay
    extras = {
        "MI_Energy_Shield": ("M_Energy_Master", (0.1, 0.75, 1.0), 2.5, 0.08),
        "MI_Energy_Beacon": ("M_Energy_Master", (0.2, 1.0, 0.9), 2.0, 0.25),
        "MI_Energy_Telegraph": ("M_Energy_Master", (1.0, 0.15, 0.03), 4.0, 0.35),
        "MI_Energy_TelegraphMagenta": ("M_Energy_Master", (0.85, 0.1, 1.0), 4.0, 0.35),
        "MI_Energy_Hazard": ("M_Energy_Master", (1.0, 0.45, 0.05), 3.0, 0.3),
    }
    for n, (parent, col, k, op) in extras.items():
        mi = _mi(n, parent)
        mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1))
        mel.set_material_instance_scalar_parameter_value(mi, "EmissiveStrength", k)
        mel.set_material_instance_scalar_parameter_value(mi, "BaseOpacity", op)
        mel.update_material_instance(mi)
        eal.save_loaded_asset(mi)
    # character body materials for the mannequin-based actors
    for n, (tint, rough, metal) in {"MI_Suit_Operative": ((0.018, 0.018, 0.02), 0.72, 0.1),
                                    "MI_Suit_Vesper": ((0.012, 0.012, 0.014), 0.55, 0.0),
                                    "MI_Suit_Axiom": ((0.012, 0.01, 0.01), 0.35, 0.6)}.items():
        mi = _mi(n, "M_Char_Master")
        mel.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(*tint, 1))
        mel.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
        mel.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
        mel.update_material_instance(mi)
        eal.save_loaded_asset(mi)
    _log("character material instances built")


def _fbx_options():
    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", True)
    ui.set_editor_property("import_as_skeletal", False)
    ui.set_editor_property("import_materials", False)
    ui.set_editor_property("import_textures", False)
    ui.set_editor_property("import_animations", False)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH)
    sm = ui.get_editor_property("static_mesh_import_data")
    sm.set_editor_property("combine_meshes", True)
    sm.set_editor_property("auto_generate_collision", True)
    sm.set_editor_property("generate_lightmap_u_vs", False)
    sm.set_editor_property("convert_scene", True)
    sm.set_editor_property("force_front_x_axis", False)
    sm.set_editor_property("convert_scene_unit", False)
    return ui


def import_meshes(groups=None):
    info = _info()
    tasks = []
    for name, a in info["assets"].items():
        if groups and a.get("group") not in groups:
            continue
        task = unreal.AssetImportTask()
        task.filename = os.path.join(EXPORTS, a["fbx"])
        task.destination_path = f"{MESH_ROOT}/{a.get('group', 'misc').capitalize()}"
        task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.save = False
        task.options = _fbx_options()
        tasks.append((task, a))
    tools.import_asset_tasks([t for t, _ in tasks])
    n = 0
    for task, a in tasks:
        mesh = eal.load_asset(f"{task.destination_path}/{task.destination_name}")
        if not mesh:
            unreal.log_error(f"[ETERNALS] mesh failed: {task.destination_name}")
            continue
        for i, slot in enumerate(a["material_slots"]):
            mi = eal.load_asset(f"{MAT_DIR}/MI{slot[1:]}")
            if mi:
                mesh.set_material(i, mi)
        if task.destination_name == "SM_ShieldDome":
            mesh.set_material(0, eal.load_asset(f"{MAT_DIR}/MI_Energy_Shield"))
        eal.save_loaded_asset(mesh)
        n += 1
    _log(f"character meshes imported: {n}/{len(tasks)}")


def run_all():
    build_masters()
    build_instances()
    import_meshes()
