"""ETERNALS HUD (WBP_HUD): builds the widget tree and its setter functions.

    import eternals_hud as eh; await eh.build(call_tool)
"""
import os

import unreal

import bpkit as K

WBP = "/Game/Eternals/UI/WBP_HUD"
W = "UMGEditor.WidgetBlueprintEditorSubsystem."
HERE = os.path.dirname(os.path.abspath(__file__))

YELLOW = unreal.LinearColor(1.0, 0.78, 0.12, 1.0)
WHITE = unreal.LinearColor(0.92, 0.94, 0.96, 1.0)
CYAN = unreal.LinearColor(0.35, 0.95, 1.0, 1.0)
MAGENTA = unreal.LinearColor(0.9, 0.25, 1.0, 1.0)

# name, class, anchors (minx,miny,maxx,maxy), alignment, position, size, extra
LAYOUT = [
    ("DamageVignette", "Image", (0, 0, 1, 1), (0, 0), (0, 0), (0, 0), {}),
    ("LetterTop", "Image", (0, 0, 1, 0), (0, 0), (0, 0), (0, 110), {}),
    ("LetterBottom", "Image", (0, 1, 1, 1), (0, 1), (0, 0), (0, 110), {}),
    ("Crosshair", "TextBlock", (0.5, 0.5, 0.5, 0.5), (0.5, 0.5), (0, 0), (40, 40), {"text": "+", "size": 26, "color": WHITE}),
    ("LevelText", "TextBlock", (0, 0, 0, 0), (0, 0), (40, 30), (700, 40), {"text": "LEVEL 1  SHOPHOUSE LANE", "size": 20, "color": YELLOW}),
    ("CoresText", "TextBlock", (0, 0, 0, 0), (0, 0), (40, 66), (700, 40), {"text": "RESONANCE CORES  0 / 5", "size": 18, "color": CYAN}),
    ("ObjectiveText", "TextBlock", (0, 0, 0, 0), (0, 0), (40, 98), (900, 36), {"text": "Collect the Resonance Cores", "size": 15, "color": WHITE}),
    ("ProfileText", "TextBlock", (1, 0, 1, 0), (1, 0), (-40, 30), (520, 90), {"text": "", "size": 12, "color": CYAN, "right": True}),
    ("BossName", "TextBlock", (0.5, 0, 0.5, 0), (0.5, 0), (0, 40), (800, 36), {"text": "", "size": 20, "color": MAGENTA, "center": True}),
    ("BossBar", "ProgressBar", (0.5, 0, 0.5, 0), (0.5, 0), (0, 80), (760, 16), {"fill": MAGENTA}),
    ("NotifyText", "TextBlock", (0.5, 0.3, 0.5, 0.3), (0.5, 0.5), (0, 0), (1200, 60), {"text": "", "size": 24, "color": WHITE, "center": True}),
    ("CenterTitle", "TextBlock", (0.5, 0.42, 0.5, 0.42), (0.5, 0.5), (0, 0), (1400, 160), {"text": "", "size": 40, "color": YELLOW, "center": True}),
    ("CoachText", "TextBlock", (0.5, 1, 0.5, 1), (0.5, 1), (0, -150), (1100, 70), {"text": "", "size": 15, "color": CYAN, "center": True}),
    ("HealthText", "TextBlock", (0, 1, 0, 1), (0, 1), (40, -70), (400, 30), {"text": "HEALTH 100", "size": 15, "color": WHITE}),
    ("HealthGhost", "ProgressBar", (0, 1, 0, 1), (0, 1), (40, -40), (380, 20), {"fill": CYAN}),
    ("HealthBar", "ProgressBar", (0, 1, 0, 1), (0, 1), (40, -40), (380, 20), {"fill": YELLOW}),
    ("CoverText", "TextBlock", (0.5, 0.5, 0.5, 0.5), (0.5, 0.5), (0, 60), (300, 30), {"text": "COVER", "size": 14, "color": CYAN, "center": True}),
    ("AmmoText", "TextBlock", (1, 1, 1, 1), (1, 1), (-40, -36), (420, 60), {"text": "30 / 90", "size": 30, "color": YELLOW, "right": True}),
    ("HintText", "TextBlock", (1, 1, 1, 1), (1, 1), (-40, -92), (600, 30), {"text": "LMB fire   R reload   F inspect   C crouch / slide   SHIFT dash   F2 graphics", "size": 11, "color": WHITE, "right": True}),
]


def _wtree(bp):
    return bp.get_editor_property("widget_tree")


def _find(bp, name):
    for w in _wtree(bp).get_all_widgets() if hasattr(_wtree(bp), "get_all_widgets") else []:
        if w.get_name() == name:
            return w
    return unreal.find_object(None, f"{bp.get_path_name()}:WidgetTree.{name}")


async def build(call_tool):
    bp = unreal.EditorAssetLibrary.load_asset(WBP)
    ref = {"refPath": bp.get_path_name()}
    root = unreal.find_object(None, f"{bp.get_path_name()}:WidgetTree.Root")
    if root is None:
        r = await call_tool(W + "CreateAndAddWidget", widgetBlueprint=ref,
                            widgetClass={"refPath": "/Script/UMG.CanvasPanel"}, widgetDisplayName="Root")
        root = unreal.find_object(None, f"{bp.get_path_name()}:WidgetTree.Root")
    for name, wcls, anch, align, pos, size, extra in LAYOUT:
        w = unreal.find_object(None, f"{bp.get_path_name()}:WidgetTree.{name}")
        if w is None:
            await call_tool(W + "CreateAndAddWidget", widgetBlueprint=ref,
                            widgetClass={"refPath": f"/Script/UMG.{wcls}"}, widgetDisplayName=name,
                            parentWidget={"refPath": root.get_path_name()})
            w = unreal.find_object(None, f"{bp.get_path_name()}:WidgetTree.{name}")
        slot = w.get_editor_property("slot")
        a = unreal.Anchors()
        a.set_editor_property("minimum", unreal.Vector2D(anch[0], anch[1]))
        a.set_editor_property("maximum", unreal.Vector2D(anch[2], anch[3]))
        slot.set_anchors(a)
        slot.set_alignment(unreal.Vector2D(*align))
        if anch[0] == anch[2] and anch[1] == anch[3]:
            slot.set_position(unreal.Vector2D(*pos))
            slot.set_size(unreal.Vector2D(*size))
        else:
            # stretched: offsets are margins (left, top, right, bottom)
            if name == "LetterTop":
                slot.set_offsets(unreal.Margin(0, 0, 0, 110))
            elif name == "LetterBottom":
                slot.set_offsets(unreal.Margin(0, -110, 0, 0))
            else:
                slot.set_offsets(unreal.Margin(0, 0, 0, 0))
        await call_tool(W + "ToggleWidgetAsVariable", widgetBlueprint=ref, widget={"refPath": w.get_path_name()},
                        bIsVariable=True)
        if wcls == "TextBlock":
            w.set_editor_property("text", extra.get("text", ""))
            font = w.get_editor_property("font")
            font.set_editor_property("size", extra.get("size", 16))
            w.set_editor_property("font", font)
            w.set_editor_property("color_and_opacity", unreal.SlateColor(extra.get("color", WHITE)))
            sh = w.get_editor_property("shadow_offset")
            w.set_editor_property("shadow_offset", unreal.Vector2D(1.5, 1.5))
            w.set_editor_property("shadow_color_and_opacity", unreal.LinearColor(0, 0, 0, 0.85))
            if extra.get("center"):
                w.set_editor_property("justification", unreal.TextJustify.CENTER)
            if extra.get("right"):
                w.set_editor_property("justification", unreal.TextJustify.RIGHT)
            w.set_editor_property("auto_wrap_text", True)
        elif wcls == "ProgressBar":
            w.set_editor_property("percent", 1.0)
            w.set_editor_property("fill_color_and_opacity", extra.get("fill", YELLOW))
        elif wcls == "Image":
            if name == "DamageVignette":
                w.set_editor_property("color_and_opacity", unreal.LinearColor(0.7, 0.0, 0.0, 0.0))
            else:
                w.set_editor_property("color_and_opacity", unreal.LinearColor(0, 0, 0, 1))
                w.set_editor_property("visibility", unreal.SlateVisibility.HIDDEN)
        if name == "HealthGhost":
            w.set_editor_property("render_opacity", 0.0)
        if name in ("BossBar", "BossName", "CoverText"):
            w.set_editor_property("visibility", unreal.SlateVisibility.HIDDEN)
        if name not in ("Crosshair",):
            pass
    vis = unreal.SlateVisibility.HIT_TEST_INVISIBLE
    root.set_editor_property("visibility", vis)
    await K.add_vars(call_tool, bp, [("NotifyTimer", "float"), ("CoachTimer", "float"), ("TitleTimer", "float"),
                                     ("VignetteAlpha", "float"), ("LowHp", "float"), ("GlitchTimer", "float")])
    await K.add_functions(call_tool, bp, ["SetHealth", "SetAmmo", "SetCores", "SetLevel", "SetObjective", "ShowBoss",
                                          "SetBossHealth", "Notify", "SetCoach", "SetCutscene", "DamageFlash",
                                          "ShowTitle", "SetProfile", "SetLowHealth", "SetCover", "SetAim"])
    with open(os.path.join(HERE, "dsl", "WBP_HUD.bpdsl"), encoding="utf-8") as f:
        r = await K.write_dsl(call_tool, bp, f.read())
    c = await call_tool(W + "CompileWidgetBlueprint", widgetBlueprint=ref)
    unreal.EditorAssetLibrary.save_loaded_asset(bp)
    return {"write": [w for w in r.get("warnings", []) if "not in the written text" not in w][:6], "compile": str(c)[:800]}
