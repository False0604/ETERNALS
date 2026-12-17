"""Small helper layer for building Blueprints from Python inside the Unreal Editor (UE 5.9).

Uses the editor's toolsets through `call_tool` (available in the editor's execute_python namespace and
passed in here) and the Subobject Data subsystem for components. Graph bodies are written in the
Blueprint Graph DSL (BlueprintToolsets.BlueprintDslToolset).

    bp = await make_bp(call_tool, "/Game/Eternals/Blueprints", "BP_Core", "/Script/Engine.Actor")
    await add_vars(call_tool, bp, [("Spin", "float", 45.0)])
    add_component(bp, "Mesh", unreal.StaticMeshComponent, mesh="/Game/...")
    await write_dsl(call_tool, bp, dsl_text)
    await compile_bp(call_tool, bp)
"""
import unreal

eal = unreal.EditorAssetLibrary
BT = "BlueprintToolsets.BlueprintToolset."
DSL = "BlueprintToolsets.BlueprintDslToolset."


def path_of(bp):
    return bp.get_path_name().split(".")[0]


async def make_bp(call_tool, folder, name, parent, recreate=False):
    full = f"{folder}/{name}"
    if eal.does_asset_exist(full):
        if not recreate:
            return eal.load_asset(full)
        eal.delete_asset(full)
    await call_tool(BT + "Create", folderPath=folder, assetName=name, assetType={"refPath": parent})
    return eal.load_asset(full)


async def add_vars(call_tool, bp, specs):
    """specs: (name, type, default[, flags]) ; flags: 'edit' makes it instance-editable."""
    existing = await call_tool(BT + "ListVariables", blueprint={"refPath": bp.get_path_name()})
    names = set()
    try:
        for v in existing["returnValue"]:
            names.add(v["name"] if isinstance(v, dict) else str(v))
    except Exception:
        pass
    for spec in specs:
        name, typ = spec[0], spec[1]
        if name in names:
            continue
        await call_tool(BT + "AddVariable", blueprint={"refPath": bp.get_path_name()}, variableName=name, typeName=typ)
    # defaults go through the generated class CDO after compiling
    return [s for s in specs if len(s) > 2 and s[2] is not None]


async def add_functions(call_tool, bp, names, pure=()):
    graphs = await call_tool(BT + "ListFunctions", blueprint={"refPath": bp.get_path_name()})
    have = set()
    try:
        for g in graphs["returnValue"]:
            have.add(g["name"] if isinstance(g, dict) else str(g))
    except Exception:
        pass
    for n in names:
        if n in have:
            continue
        flags = {"bIsPure": True} if n in pure else None
        if flags:
            await call_tool(BT + "AddFunctionGraph", blueprint={"refPath": bp.get_path_name()}, graphName=n, flags=flags)
        else:
            await call_tool(BT + "AddFunctionGraph", blueprint={"refPath": bp.get_path_name()}, graphName=n)


async def write_dsl(call_tool, bp, text, scope=""):
    return await call_tool(DSL + "Write", assetPath=bp.get_path_name(), dsl=text, scope=scope)


async def compile_bp(call_tool, bp):
    return await call_tool(BT + "CompileBlueprint", blueprint={"refPath": bp.get_path_name()})


def set_defaults(bp, values):
    """values: {property_name: value} on the generated class default object (after a compile)."""
    gen = unreal.BlueprintEditorLibrary.generated_class(bp)
    cdo = unreal.get_default_object(gen)
    for k, v in values.items():
        cdo.set_editor_property(k, v)


# ------------------------------------------------------------------ components
def _sds():
    return unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)


def _handles(bp):
    return _sds().k2_gather_subobject_data_for_blueprint(bp)


def _data(h):
    return unreal.SubobjectDataBlueprintFunctionLibrary.get_data(h)


def find_component(bp, name):
    for h in _handles(bp):
        d = _data(h)
        if str(unreal.SubobjectDataBlueprintFunctionLibrary.get_variable_name(d)) == name:
            return h
    return None


def root_handle(bp):
    return _handles(bp)[0]


def add_component(bp, name, cls, parent=None, mesh=None, loc=None, rot=None, scale=None, props=None):
    """Adds (or reuses) a component on the Blueprint's construction hierarchy and sets its template."""
    h = find_component(bp, name)
    if h is None:
        ph = find_component(bp, parent) if parent else None
        if ph is None:
            hs = _handles(bp)
            ph = hs[1] if len(hs) > 1 and parent is None and _is_scene_root(hs[1]) else hs[0]
        params = unreal.AddNewSubobjectParams(parent_handle=ph, new_class=cls, blueprint_context=bp)
        h, fail = _sds().add_new_subobject(params)
        if not fail.is_empty():
            raise RuntimeError(f"add component {name}: {fail}")
        _sds().rename_subobject(h, unreal.Text(name))
    obj = unreal.SubobjectDataBlueprintFunctionLibrary.get_object(_data(h))
    if mesh is not None:
        asset = eal.load_asset(mesh)
        if isinstance(obj, unreal.StaticMeshComponent):
            obj.set_editor_property("static_mesh", asset)
        elif isinstance(obj, unreal.SkeletalMeshComponent):
            obj.set_editor_property("skeletal_mesh_asset", asset)
    if loc is not None:
        obj.set_editor_property("relative_location", unreal.Vector(*loc))
    if rot is not None:
        obj.set_editor_property("relative_rotation", unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]))
    if scale is not None:
        obj.set_editor_property("relative_scale3d", unreal.Vector(*scale))
    for k, v in (props or {}).items():
        obj.set_editor_property(k, v)
    return obj


def _is_scene_root(h):
    obj = unreal.SubobjectDataBlueprintFunctionLibrary.get_object(_data(h))
    return isinstance(obj, unreal.SceneComponent)


def component_template(bp, name):
    h = find_component(bp, name)
    return unreal.SubobjectDataBlueprintFunctionLibrary.get_object(_data(h)) if h else None
