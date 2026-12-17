"""ETERNALS: builds the game's Blueprints, input, HUD and level setup inside the Unreal Editor (UE 5.9).

Run in the editor's Python (execute_python, which provides `call_tool`):
    import eternals_game as eg
    await eg.build_inputs()
    await eg.build_shells(call_tool)      # every Blueprint, its components, variables and function graphs
    await eg.build_graphs(call_tool)      # graph bodies from dsl/*.bpdsl, then compile
    eg.set_all_defaults()
    await eg.build_hud(call_tool)
    eg.setup_level()                      # nav mesh, game mode override, world settings

Everything is a Blueprint (no C++). Graph bodies live in tempo/env/unreal/game/dsl as Blueprint Graph DSL.
"""
import os

import unreal

import bpkit as K

HERE = os.path.dirname(os.path.abspath(__file__))
DSL_DIR = os.path.join(HERE, "dsl")
BP = "/Game/Eternals/Blueprints"
UI = "/Game/Eternals/UI"
INPUT = "/Game/Eternals/Input"
MESH = "/Game/Eternals/Meshes"
MAT = "/Game/Eternals/Materials"
MAP = "/Game/Eternals/Maps/L_Eternals"

eal = unreal.EditorAssetLibrary
tools = unreal.AssetToolsHelpers.get_asset_tools()


def cls(name):
    return f"{BP}/{name}.{name}_C"


def _log(m):
    unreal.log(f"[ETERNALS] {m}")


# ------------------------------------------------------------------ input
INPUTS = {
    "IA_Fire": ["LeftMouseButton"],
    "IA_Reload": ["R"],
    "IA_Dash": ["LeftShift"],
    "IA_Skip": ["Enter", "E"],
    "IA_Crouch": ["C"],
    "IA_Inspect": ["F"],
    "IA_Quality": ["F2"],
    "IA_Aim": ["RightMouseButton"],
    # level-clear question for the server model: 1 too easy, 2 about right, 3 too hard
    "IA_RateEasy": ["One"],
    "IA_RateRight": ["Two"],
    "IA_RateHard": ["Three"],
}


def _key(name):
    k = unreal.Key()
    k.set_editor_property("key_name", name)
    return k


async def build_inputs():
    imc = eal.load_asset("/Game/Input/IMC_Default")
    for name, keys in INPUTS.items():
        path = f"{INPUT}/{name}"
        ia = eal.load_asset(path) if eal.does_asset_exist(path) else None
        if ia is None:
            ia = tools.create_asset(name, INPUT, unreal.InputAction, unreal.InputAction_Factory())
        ia.set_editor_property("value_type", unreal.InputActionValueType.BOOLEAN)
        eal.save_loaded_asset(ia)
        mapped = {(str(m.get_editor_property("action").get_name()), str(m.get_editor_property("key").get_editor_property("key_name")))
                  for m in imc.get_editor_property("default_key_mappings").get_editor_property("mappings")}
        for k in keys:
            if (name, k) not in mapped:
                imc.map_key(ia, _key(k))
    eal.save_loaded_asset(imc)
    _log("input actions mapped")


# ------------------------------------------------------------------ Blueprint specs
F = "float"
I = "int"
B = "bool"
S = "string"
V = "Vector Structure"
A = "Actor Object Reference"

SPECS = {
    # ---------------------------------------------------------------- persistent state + adaptive AI
    "BP_EternalsGI": {
        "parent": "/Script/Engine.GameInstance",
        "vars": [
            ("CurrentLevel", I), ("bVesperIntroDone", B), ("bAxiomDefeated", B),
            # stage 1: gameplay data, this level
            ("LvShots", I), ("LvHits", I), ("LvDamageTaken", F), ("LvDeaths", I), ("LvKills", I),
            ("LvTime", F), ("LvDashes", I), ("LvReactionSum", F), ("LvReactionCount", I),
            ("LvKillTimeSum", F), ("LvDistance", F), ("LvCores", I), ("LvHeals", I),
            # whole campaign totals
            ("TotShots", I), ("TotHits", I), ("TotDeaths", I), ("TotKills", I), ("TotTime", F),
            # stage 2/3: analysis and profile
            ("Accuracy", F), ("ReactionTime", F), ("Survivability", F), ("Efficiency", F),
            ("Mobility", F), ("SkillScore", F), ("SkillHistory", "Array of Float"),
            ("ProfileTier", S), ("Strength", S), ("Weakness", S), ("SamplesSeen", I),
            # stage 4A/4B: coach and adaptive difficulty
            ("CoachTip", S), ("Difficulty", F), ("AggressionMul", F), ("FireRateMul", F), ("AccuracyMul", F),
            ("ReactionDelay", F), ("ExtraEnemies", I), ("AmbushSize", I), ("DirectorLog", S),
            # optional external model hook (see AI_BRIDGE.md)
            ("ExternalDifficulty", F), ("bUseExternalModel", B),
            # health carried between levels (+15 HP per cleared level) and the health a level started with
            ("CarryHealth", F), ("LevelStartHealth", F),
            # graphics preset: 0 low, 1 medium (default), 2 high
            ("Quality", I),
            # settings derived from Difficulty for both directors: hazard interval scale (levels 7-8)
            # and the share of cover points used
            ("HazardScale", F), ("CoverShare", F),
            # iteration-2 telemetry, this level
            ("LvCoverTime", F), ("LvSlides", I), ("LvLowHealthTime", F), ("LvCoverDestroyed", I),
            ("LvHeadshots", I), ("LvAimTime", F), ("AmbushJson", S),
            # server model (tempo/server, /api/ue/*): see SendToModel
            ("ServerUrl", S), ("bModelEnabled", B), ("ModelSession", S), ("bModelWaiting", B), ("ModelWait", F),
            ("PendingScore", F), ("PendingKind", S), ("ModelTier", I), ("ModelStatus", S), ("ModelFails", I),
            # snap to the model's answer after a death or at level end; the level-clear flow question
            ("bSnapDifficulty", B), ("bFlowAsk", B), ("FlowLevel", I),
        ],
        "functions": ["ResetLevelMetrics", "RecordShot", "RecordDamage", "RecordKill", "RecordDeath", "RecordDash",
                      "RecordReaction", "RecordDistance", "AnalyzePerformance", "ApplyDifficulty", "BuildCoachTip",
                      "SaveProgress", "LoadProgress", "NewCampaign", "TelemetryJson", "LevelName", "LevelIntel",
                      "RecordTick", "RecordSlide", "RecordHeadshot", "RecordCoverDestroyed", "RecordAmbush",
                      "SampleJson", "ModelReply", "ModelFailed", "TickModel"],
        "pure": ["LevelName", "LevelIntel", "TelemetryJson", "SampleJson"],
    },
    "SG_Eternals": {
        "parent": "/Script/Engine.SaveGame",
        "vars": [("CurrentLevel", I), ("SkillScore", F), ("SkillHistory", "Array of Float"), ("ProfileTier", S),
                 ("Difficulty", F), ("TotShots", I), ("TotHits", I), ("TotDeaths", I), ("TotKills", I),
                 ("TotTime", F), ("SamplesSeen", I), ("bVesperIntroDone", B), ("Strength", S), ("Weakness", S),
                 ("CarryHealth", F)],
        "functions": [],
    },
    # ---------------------------------------------------------------- world actors
    "BP_ResonanceCore": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Sphere", unreal.SphereComponent, None, {"props": {"sphere_radius": 130.0}}),
            ("Mesh", unreal.StaticMeshComponent, "Sphere", {"mesh": f"{MESH}/Core/SM_ResonanceCore", "scale": (1.6, 1.6, 1.6)}),
            ("Rings", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Core/SM_ResonanceCore_Rings"}),
            ("Glow", unreal.PointLightComponent, "Sphere", {"props": {"intensity": 4000.0, "attenuation_radius": 500.0,
                                                                     "light_color": unreal.Color(220, 255, 90, 255)}}),
            ("Beam", unreal.StaticMeshComponent, "Sphere", {"mesh": "/Engine/BasicShapes/Cylinder", "loc": (0, 0, 600),
                                                           "scale": (0.08, 0.08, 12.0)}),
        ],
        "vars": [("CoreId", I), ("bCollected", B), ("BaseZ", F), ("Age", F)],
        "functions": ["Collect"],
    },
    "BP_Pickup": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Sphere", unreal.SphereComponent, None, {"props": {"sphere_radius": 90.0}}),
            ("Mesh", unreal.StaticMeshComponent, "Sphere", {"mesh": f"{MESH}/Pickups/SM_AmmoCell", "scale": (1.5, 1.5, 1.5)}),
            ("Glow", unreal.PointLightComponent, "Sphere", {"props": {"intensity": 800.0, "attenuation_radius": 250.0,
                                                                     "light_color": unreal.Color(255, 200, 40, 255)}}),
        ],
        "vars": [("Kind", I), ("Amount", I), ("Age", F), ("BaseZ", F)],
        "functions": ["Setup", "Collect"],
    },
    "BP_Extraction": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Box", unreal.BoxComponent, None, {"props": {"box_extent": unreal.Vector(150, 150, 200)}}),
            ("Mesh", unreal.StaticMeshComponent, "Box", {"mesh": f"{MESH}/Pickups/SM_ExtractionBeacon", "loc": (0, 0, -200)}),
            ("Column", unreal.StaticMeshComponent, "Box", {"mesh": "/Engine/BasicShapes/Cylinder", "loc": (0, 0, 1200),
                                                          "scale": (2.2, 2.2, 28.0)}),
            ("Glow", unreal.PointLightComponent, "Box", {"props": {"intensity": 20000.0, "attenuation_radius": 1500.0,
                                                                  "light_color": unreal.Color(60, 255, 230, 255)}}),
        ],
        "vars": [("bUsed", B)],
        "functions": [],
    },
    "BP_EnemyBolt": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Sphere", unreal.SphereComponent, None, {"props": {"sphere_radius": 14.0}}),
            ("Mesh", unreal.StaticMeshComponent, "Sphere", {"mesh": f"{MESH}/Pickups/SM_EnemyBolt", "scale": (1.4, 1.4, 1.4)}),
            ("Glow", unreal.PointLightComponent, "Sphere", {"props": {"intensity": 1500.0, "attenuation_radius": 300.0,
                                                                     "light_color": unreal.Color(255, 110, 20, 255)}}),
            ("Move", unreal.ProjectileMovementComponent, None, {"props": {"initial_speed": 2600.0, "max_speed": 2600.0,
                                                                         "projectile_gravity_scale": 0.0,
                                                                         "rotation_follows_velocity": True}}),
        ],
        "vars": [("Damage", F), ("InstigatorActor", A)],
        "functions": ["Launch"],
    },
    "BP_Telegraph": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Root", unreal.SceneComponent, None, {}),
            ("Disc", unreal.StaticMeshComponent, "Root", {"mesh": "/Engine/BasicShapes/Cylinder", "scale": (1, 1, 0.02)}),
            ("Fill", unreal.StaticMeshComponent, "Root", {"mesh": "/Engine/BasicShapes/Cylinder", "scale": (0.1, 0.1, 0.03)}),
        ],
        "vars": [("Radius", F), ("Delay", F), ("Damage", F), ("Age", F), ("bMagenta", B), ("bDone", B)],
        "functions": ["Setup"],
    },
    "BP_Tracer": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Root", unreal.SceneComponent, None, {}),
            ("Beam", unreal.StaticMeshComponent, "Root", {"mesh": "/Engine/BasicShapes/Cylinder"}),
            ("Flash", unreal.PointLightComponent, "Root", {"props": {"intensity": 3000.0, "attenuation_radius": 400.0,
                                                                    "light_color": unreal.Color(255, 210, 60, 255)}}),
        ],
        "vars": [("Age", F)],
        "functions": ["Setup"],
    },
    # ---------------------------------------------------------------- enemies
    "BP_Enemy": {
        "parent": "/Script/Engine.Character",
        "components": [
            ("Legs", unreal.StaticMeshComponent, "CapsuleComponent", {"mesh": f"{MESH}/Sentry/SM_Sentry_Legs"}),
            ("Torso", unreal.StaticMeshComponent, "CapsuleComponent", {"mesh": f"{MESH}/Sentry/SM_Sentry_Torso"}),
            ("Muzzle", unreal.SceneComponent, "Torso", {"loc": (80, 0, 70)}),
            ("Eye", unreal.PointLightComponent, "Torso", {"loc": (45, 0, 30), "props": {"intensity": 600.0,
                                                          "attenuation_radius": 300.0, "light_color": unreal.Color(255, 110, 20, 255)}}),
            ("Shield", unreal.StaticMeshComponent, "CapsuleComponent", {"mesh": f"{MESH}/Specialist/SM_ShieldDome",
                                                                       "scale": (0.45, 0.45, 0.45)}),
        ],
        "vars": [("EnemyType", I), ("Health", F), ("MaxHealth", F), ("Damage", F), ("AttackRange", F),
                 ("PreferredRange", F), ("DetectRange", F), ("FireInterval", F), ("Windup", F), ("Speed", F),
                 ("Spread", F), ("bEngaged", B), ("AttackTimer", F), ("WindupTimer", F), ("bWinding", B),
                 ("ThinkTimer", F), ("ShieldTimer", F), ("SupportTimer", F), ("EngageTime", F),
                 ("bReactionLogged", B), ("bDead", B), ("BobPhase", F), ("MountZ", F), ("TorsoYaw", F),
                 ("HitFlash", F), ("TorsoMID", "MaterialInstanceDynamic Object Reference"), ("AlertDelay", F),
                 ("bIsBossMinion", B), ("StrafeSign", F), ("bHumanoid", B)],
        "functions": ["Init", "Think", "Attack", "SetShielded", "Die", "Alert", "CanSeePlayer", "PlayerPawn",
                      "AttachParts", "SetHumanoid"],
        "pure": ["PlayerPawn"],
    },
    "BP_Bastion": {
        "parent": "/Script/Engine.Character",
        "components": [
            ("Legs", unreal.StaticMeshComponent, "CapsuleComponent", {"mesh": f"{MESH}/Bastion/SM_Bastion_Legs", "loc": (0, 0, -220)}),
            ("Hull", unreal.StaticMeshComponent, "CapsuleComponent", {"mesh": f"{MESH}/Bastion/SM_Bastion_Hull", "loc": (0, 0, -40)}),
            ("MuzzleL", unreal.SceneComponent, "Hull", {"loc": (270, 85, 50)}),
            ("MuzzleR", unreal.SceneComponent, "Hull", {"loc": (270, -85, 50)}),
            ("Lamp", unreal.PointLightComponent, "Hull", {"loc": (140, 0, 140), "props": {"intensity": 5000.0,
                                                          "attenuation_radius": 900.0, "light_color": unreal.Color(60, 120, 255, 255)}}),
        ],
        "vars": [("Health", F), ("MaxHealth", F), ("Phase", I), ("ActionTimer", F), ("BurstLeft", I), ("BurstTimer", F),
                 ("VentTimer", F), ("bDead", B), ("HullYaw", F), ("ActionIndex", I), ("HullMID", "MaterialInstanceDynamic Object Reference"),
                 ("HitFlash", F), ("bActive", B)],
        "functions": ["FireCannon", "MissileBarrage", "Stomp", "Die"],
    },
    "BP_Vesper": {
        "parent": "/Script/Engine.Character",
        "components": [
            ("Head", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Vesper/SM_Vesper_Head"}),
            ("Collar", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Vesper/SM_Vesper_Collar"}),
            ("Blade", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Vesper/SM_Vesper_Blade"}),
            ("Aura", unreal.PointLightComponent, "CapsuleComponent", {"loc": (0, 0, 60), "props": {"intensity": 3000.0,
                                                                   "attenuation_radius": 500.0, "light_color": unreal.Color(220, 40, 255, 255)}}),
        ],
        "vars": [("Mode", I), ("Health", F), ("MaxHealth", F), ("Phase", I), ("ActionTimer", F), ("StaggerTimer", F),
                 ("bDead", B), ("ComboLeft", I), ("WindTimer", F), ("bWinding", B), ("PendingAction", I),
                 ("InvulnTimer", F), ("bActive", B), ("HitFlash", F), ("DashTarget", V), ("ScriptStep", I)],
        "functions": ["Strike", "BladeWave", "DashStrike", "SlamRing", "Summon", "EnterPhase", "PlayAnim", "Die",
                      "PlayerPawn", "AttachParts"],
        "pure": ["PlayerPawn"],
    },
    "BP_Axiom": {
        "parent": "/Script/Engine.Character",
        "components": [
            ("Helm", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Axiom/SM_Axiom_Helm"}),
            ("Chest", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Axiom/SM_Axiom_Chest"}),
            ("Halo", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Axiom/SM_Axiom_Halo"}),
            ("Tail", unreal.StaticMeshComponent, "Mesh", {"mesh": f"{MESH}/Axiom/SM_Axiom_Tail"}),
            ("ShieldFx", unreal.StaticMeshComponent, "CapsuleComponent", {"mesh": f"{MESH}/Specialist/SM_ShieldDome",
                                                                        "scale": (0.7, 0.7, 0.7)}),
            ("Core", unreal.PointLightComponent, "CapsuleComponent", {"loc": (0, 0, 40), "props": {"intensity": 8000.0,
                                                                   "attenuation_radius": 900.0, "light_color": unreal.Color(255, 20, 10, 255)}}),
        ],
        "vars": [("Health", F), ("MaxHealth", F), ("Phase", I), ("ActionTimer", F), ("SummonTimer", F), ("bDead", B),
                 ("bShielded", B), ("RelaysLeft", I), ("HoverZ", F), ("Age", F), ("bActive", B), ("HitFlash", F),
                 ("ActionIndex", I), ("OrbitAngle", F)],
        "functions": ["Volley", "PulseRings", "SummonUnits", "Overload", "EnterPhase", "Die", "RelayDestroyed",
                      "PlayerPawn", "AttachParts"],
        "pure": ["PlayerPawn"],
    },
    # destructible cover: 4 damage stages, then rubble that no longer blocks shots
    "BP_Cover": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Mesh", unreal.StaticMeshComponent, None, {"mesh": f"{MESH}/Cover/SM_Cover_Barrier_S0"}),
        ],
        "vars": [("Kind", I), ("Health", F), ("MaxHealth", F), ("Stage", I)],
        "functions": ["Setup", "SetStage"],
    },
    "BP_Relay": {
        "parent": "/Script/Engine.Actor",
        "components": [
            ("Box", unreal.BoxComponent, None, {"props": {"box_extent": unreal.Vector(60, 60, 200)}}),
            ("Mesh", unreal.StaticMeshComponent, "Box", {"mesh": f"{MESH}/Pickups/SM_AxiomSpire", "loc": (0, 0, -200),
                                                        "scale": (0.35, 0.35, 0.45)}),
            ("Glow", unreal.PointLightComponent, "Box", {"props": {"intensity": 6000.0, "attenuation_radius": 700.0,
                                                                  "light_color": unreal.Color(255, 30, 20, 255)}}),
        ],
        "vars": [("Health", F), ("Owner_", A), ("bDead", B)],
        "functions": [],
    },
    # ---------------------------------------------------------------- player
    "BP_Operative": {
        "parent": "/Game/FirstPerson/Blueprints/BP_FirstPersonCharacter.BP_FirstPersonCharacter_C",
        "components": [
            ("Gun", unreal.StaticMeshComponent, "FirstPersonCamera", {"mesh": f"{MESH}/Carbine/SM_ArcCarbine",
                                                                     "loc": (32, 14, -20), "rot": (0, 0, 0)}),
            ("GunMuzzle", unreal.SceneComponent, "Gun", {"loc": (62, 0, 8.5)}),
            ("MuzzleLight", unreal.PointLightComponent, "Gun", {"loc": (70, 0, 9), "props": {"intensity": 0.0,
                                                               "attenuation_radius": 500.0, "light_color": unreal.Color(255, 210, 60, 255)}}),
            # procedural gun animation: magazine, charging handle and both gloved hands ride on the gun
            ("GunMag", unreal.StaticMeshComponent, "Gun", {"mesh": f"{MESH}/Carbine/SM_ArcCarbine_Mag"}),
            ("GunBolt", unreal.StaticMeshComponent, "Gun", {"mesh": f"{MESH}/Carbine/SM_ArcCarbine_Bolt"}),
            ("HandR", unreal.StaticMeshComponent, "Gun", {"mesh": f"{MESH}/Gloves/SM_FP_Glove_R"}),
            ("HandL", unreal.StaticMeshComponent, "Gun", {"mesh": f"{MESH}/Gloves/SM_FP_Glove_L"}),
        ],
        "vars": [("Health", F), ("MaxHealth", F), ("Mag", I), ("MagSize", I), ("Reserve", I), ("bTriggerHeld", B),
                 ("FireCooldown", F), ("bReloading", B), ("ReloadTimer", F), ("DashCooldown", F), ("InvulnTimer", F),
                 ("bInputLocked", B), ("bDead", B), ("HUD", "/Game/Eternals/UI/WBP_HUD.WBP_HUD_C Object Reference"),
                 ("Recoil", F), ("MuzzleTimer", F), ("LastPos", V), ("RegenDelay", F), ("ShotDamage", F),
                 ("DamageFlash", F),
                 # crouch, slide and cover
                 ("bCrouchHeld", B), ("bSliding", B), ("SlideTimer", F), ("SlideCooldown", F), ("bInCover", B),
                 ("CoverTimer", F),
                 # procedural gun animation
                 ("ReloadTotal", F), ("InspectTimer", F), ("EquipTimer", F), ("BobPhase", F), ("SwayYaw", F),
                 ("SwayPitch", F), ("LastYaw", F), ("LastPitch", F), ("GunKick", F), ("GunLoc", V),
                 ("GunRot", "Rotator Structure"),
                 # low-health effect
                 ("LowHpTime", F), ("LowHp", F),
                 # aim down the sights (right mouse) and headshots
                 ("bAimHeld", B), ("AimAlpha", F), ("HeadshotMul", F), ("AimLoc", V)],
        "functions": ["FireShot", "StartReload", "Dash", "AddAmmo", "Heal", "SetInputLocked", "Die", "RespawnAt",
                      "RefreshHUD", "Notify", "AttachParts", "SetBodyVisible", "StartSlide", "EndSlide", "UpdateCover",
                      "UpdateGunPose", "StartInspect", "UpdateLowHealth", "ApplyQuality"],
    },
    # ---------------------------------------------------------------- game mode: level director
    "BP_EternalsGM": {
        "parent": "/Game/FirstPerson/Blueprints/BP_FirstPersonGameMode.BP_FirstPersonGameMode_C",
        "components": [],
        "vars": [("CoresCollected", I), ("CorePoints", "Array of Vector Structure"), ("SpawnPoints", "Array of Vector Structure"),
                 ("CoverPoints", "Array of Vector Structure"), ("ExitPoint", V), ("RecoveryPoint", V), ("ArenaCenter", V),
                 ("CheckpointPos", V), ("bExitOpen", B), ("bLevelDone", B), ("LevelTime", F),
                 ("Boss", A), ("BossName", S), ("CutStep", I), ("CutTime", F), ("bInCutscene", B), ("CutCam", A),
                 ("RespawnTimer", F), ("AnalyzeTimer", F), ("HazardTimer", F), ("bBastionSpawned", B),
                 ("AliveEnemies", I), ("CoreSet", "Array of Integer"), ("bSkipRequested", B), ("bEnding", B),
                 ("bVesperTriggered", B), ("ReinforceTimer", F), ("CoverKinds", "Array of Integer"),
                 ("SpirePoint", V), ("bHasSpire", B), ("ProfileTimer", F),
                 # one record per ambush for the server model
                 ("bAmbushActive", B), ("AmbushStart", F), ("AmbushDmg0", F), ("AmbushDeaths0", I)],
        "functions": ["StartLevel", "SpawnCores", "SpawnEnemy", "SpawnWave", "OnCoreCollected", "OnEnemyKilled",
                      "OnPlayerDied", "OnExitReached", "OnBossDefeated", "OpenExit", "StartVesperIntro",
                      "TickCutscene", "SkipCutscene", "ApplyLevelLook", "PlaceCover", "WaveFor", "SpawnPointNear",
                      "GetGI", "GetPlayer", "ShowEnding", "DropCore", "MapFor", "LoadPoints"],
        "pure": ["WaveFor", "GetGI", "GetPlayer", "MapFor"],
    },
}

ORDER = ["BP_EternalsGI", "SG_Eternals", "BP_Tracer", "BP_Telegraph", "BP_EnemyBolt", "BP_Pickup", "BP_ResonanceCore",
         "BP_Extraction", "BP_Cover", "BP_Enemy", "BP_Relay", "BP_Bastion", "BP_Vesper", "BP_Axiom", "BP_Operative", "BP_EternalsGM"]


async def build_shells(call_tool, only=None):
    """Create each Blueprint with its components, variables and empty function graphs, then compile."""
    report = {}
    for name in ORDER:
        if only and name not in only:
            continue
        spec = SPECS[name]
        bp = await K.make_bp(call_tool, BP, name, spec["parent"])
        for comp in spec.get("components", []):
            cname, ccls, parent, opts = comp
            K.add_component(bp, cname, ccls, parent=parent, **opts)
        await K.add_vars(call_tool, bp, spec.get("vars", []))
        await K.add_functions(call_tool, bp, spec.get("functions", []), pure=spec.get("pure", ()))
        r = await K.compile_bp(call_tool, bp)
        report[name] = str(r)[:200]
        eal.save_loaded_asset(bp)
    return report


def _forms(text):
    """Split DSL text into top-level forms (strings, backtick names and ; comments respected)."""
    forms, depth, start, i, n = [], 0, None, 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c == "`":
            i += 1
            while i < n and text[i] != "`":
                i += 2 if text[i] == "\\" else 1
        elif c == ";":
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif c == "(":
            if depth == 0:
                start = i
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                forms.append(text[start:i + 1])
        i += 1
    return forms


def signatures(text):
    """Function headers only (params/returns), so other Blueprints can call them before bodies exist."""
    out = []
    for f in _forms(text):
        if not f.startswith("(fn "):
            continue
        inner = _forms(f[1:-1])
        head = f[:f.index("`", f.index("`") + 1) + 1]
        keep = [x for x in inner if x.startswith("(params") or x.startswith("(returns")]
        out.append(head + " " + " ".join(keep) + ")")
    return "\n\n".join(out)


async def write_signatures(call_tool, only=None):
    out = {}
    for name in ORDER:
        if only and name not in only:
            continue
        path = os.path.join(DSL_DIR, name + ".bpdsl")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            sig = signatures(f.read())
        if not sig.strip():
            continue
        bp = eal.load_asset(f"{BP}/{name}")
        try:
            await K.write_dsl(call_tool, bp, sig)
            await K.compile_bp(call_tool, bp)
            out[name] = "ok"
        except Exception as exc:
            out[name] = "SIG FAILED: " + str(exc)[:1500]
    return out


async def build_graphs(call_tool, only=None):
    """Write each Blueprint's graph from dsl/<name>.bpdsl and compile. Returns warnings and errors per BP."""
    out = {}
    for name in ORDER:
        if only and name not in only:
            continue
        path = os.path.join(DSL_DIR, name + ".bpdsl")
        if not os.path.exists(path):
            continue
        bp = eal.load_asset(f"{BP}/{name}")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        gen = os.path.join(DSL_DIR, "gen", name + "_parts.bpdsl")
        if os.path.exists(gen):
            with open(gen, encoding="utf-8") as f:
                text += "\n\n" + f.read()
        try:
            r = await K.write_dsl(call_tool, bp, text)
            warn = [w for w in r.get("warnings", []) if "is not in the written text" not in w
                    and "sits on a top-level form" not in w]
        except Exception as exc:
            out[name] = "WRITE FAILED: " + str(exc)[:3000]
            if only:
                return out
            continue
        c = await K.compile_bp(call_tool, bp)
        eal.save_loaded_asset(bp)
        out[name] = {"warnings": warn[:10], "compile": str(c)[:1500]}
    return out


# ------------------------------------------------------------------ defaults and level
def _cdo(name):
    bp = eal.load_asset(f"{BP}/{name}")
    return unreal.get_default_object(bp.generated_class()), bp


def _tmpl(name, comp):
    return K.component_template(eal.load_asset(f"{BP}/{name}"), comp)


# Level points on the Shophouse Lane street (cm). Main street runs along X (-2400..2400, road |y|<600,
# pavements to |y|~810, shopfronts at |y|~960); the cross street at x 2400..3600 runs along Y to +/-2400.
CORE_POINTS = [(-2250, -760, 0), (-1500, -780, 0), (-600, -800, 0), (0, 820, 0), (1050, 780, 0), (600, -240, 0),
               (-1200, 560, 0), (1900, -700, 0), (3000, -2050, 0), (3000, 2050, 0), (3450, 0, 0), (-2300, 0, 0),
               (2600, 850, 0), (-400, 650, 0), (1500, 0, 0)]
SPAWN_POINTS = [(-2300, 300, 0), (3000, -2300, 0), (3000, 2300, 0), (2000, -500, 0), (-1000, 500, 0), (500, 100, 0),
                (3400, -900, 0), (3400, 900, 0), (-1800, -500, 0), (1200, 600, 0)]
COVER_POINTS = [(-1600, -150, 90), (-900, 250, 90), (-300, -250, 0), (300, 250, 90), (900, -200, 90), (1400, 300, 0),
                (2000, -150, 90), (2700, -600, 0), (2900, -1000, 90), (3100, 1000, 90)]


def _vecs(pts):
    return [unreal.Vector(*p) for p in pts]


def set_all_defaults():
    gm, _ = _cdo("BP_EternalsGM")
    gm.set_editor_property("CorePoints", _vecs(CORE_POINTS))
    gm.set_editor_property("SpawnPoints", _vecs(SPAWN_POINTS))
    gm.set_editor_property("CoverPoints", _vecs(COVER_POINTS))
    gm.set_editor_property("ExitPoint", unreal.Vector(3000, -2150, 0))
    gm.set_editor_property("RecoveryPoint", unreal.Vector(-2250, -760, 150))
    gm.set_editor_property("ArenaCenter", unreal.Vector(3000, 0, 0))
    gm.set_editor_property("default_pawn_class", eal.load_asset(f"{BP}/BP_Operative").generated_class())

    op, _ = _cdo("BP_Operative")
    for k, v in {"Health": 100.0, "MaxHealth": 100.0, "Mag": 30, "MagSize": 30, "Reserve": 90, "ShotDamage": 20.0}.items():
        op.set_editor_property(k, v)

    gm.set_editor_property("AnalyzeTimer", 45.0)
    gm.set_editor_property("ReinforceTimer", 45.0)
    gi, _ = _cdo("BP_EternalsGI")
    for k, v in {"Quality": 1, "CurrentLevel": 1, "Difficulty": 1.0, "AggressionMul": 1.0, "FireRateMul": 1.0, "AccuracyMul": 1.0,
                 "ReactionDelay": 0.9, "SkillScore": 0.45, "Accuracy": 0.35, "ReactionTime": 1.0,
                 "ProfileTier": "Unrated", "ExternalDifficulty": 1.0, "AmbushSize": 2}.items():
        gi.set_editor_property(k, v)

    for name in ("BP_Enemy", "BP_Bastion", "BP_Vesper", "BP_Axiom"):
        c, _ = _cdo(name)
        c.set_editor_property("auto_possess_ai", unreal.AutoPossessAI.PLACED_IN_WORLD_OR_SPAWNED)
        c.set_editor_property("ai_controller_class", unreal.AIController)
        c.set_editor_property("tags", ["Enemy"])
        c.set_editor_property("use_controller_rotation_yaw", False)
        mv = _tmpl(name, "CharMoveComp") or c.get_editor_property("character_movement")
        mv.set_editor_property("orient_rotation_to_movement", True)
        mv.set_editor_property("rotation_rate", unreal.Rotator(roll=0, pitch=0, yaw=360))
    rc, _ = _cdo("BP_Relay")
    rc.set_editor_property("tags", ["Enemy"])

    # materials on engine shapes used as effects
    _tmpl("BP_ResonanceCore", "Beam").set_material(0, eal.load_asset(f"{MAT}/MI_Energy_Beacon"))
    _tmpl("BP_Extraction", "Column").set_material(0, eal.load_asset(f"{MAT}/MI_Energy_Beacon"))
    _tmpl("BP_Telegraph", "Disc").set_material(0, eal.load_asset(f"{MAT}/MI_Energy_Telegraph"))
    _tmpl("BP_Telegraph", "Fill").set_material(0, eal.load_asset(f"{MAT}/MI_Energy_Telegraph"))
    _tmpl("BP_Tracer", "Beam").set_material(0, eal.load_asset(f"{MAT}/MI_Glow_Yellow"))
    for bp_name, comps in {"BP_ResonanceCore": ["Beam", "Mesh", "Rings"], "BP_Extraction": ["Column", "Mesh"],
                           "BP_Telegraph": ["Disc", "Fill"], "BP_Tracer": ["Beam"], "BP_Pickup": ["Mesh"],
                           "BP_EnemyBolt": ["Mesh"]}.items():
        for cname in comps:
            t = _tmpl(bp_name, cname)
            t.set_collision_profile_name("NoCollision")
            t.set_editor_property("cast_shadow", False)
    # overlap volumes
    for bp_name, comp in (("BP_ResonanceCore", "Sphere"), ("BP_Pickup", "Sphere"), ("BP_Extraction", "Box")):
        _tmpl(bp_name, comp).set_collision_profile_name("OverlapAllDynamic")
    _tmpl("BP_EnemyBolt", "Sphere").set_collision_profile_name("Projectile")
    # many small gameplay lights: none of them cast shadows (virtual shadow map budget)
    for bp_name, comps in {"BP_ResonanceCore": ["Glow"], "BP_Pickup": ["Glow"], "BP_Extraction": ["Glow"],
                           "BP_EnemyBolt": ["Glow"], "BP_Tracer": ["Flash"], "BP_Enemy": ["Eye"],
                           "BP_Operative": ["MuzzleLight"], "BP_Bastion": ["Lamp"], "BP_Vesper": ["Aura"],
                           "BP_Axiom": ["Core"], "BP_Relay": ["Glow"]}.items():
        for cname in comps:
            t = _tmpl(bp_name, cname)
            if t:
                t.set_editor_property("cast_shadows", False)
    _tmpl("BP_Relay", "Box").set_collision_profile_name("BlockAllDynamic")
    for name in ORDER:
        bp = eal.load_asset(f"{BP}/{name}")
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
        eal.save_loaded_asset(bp)
    _log("defaults set")


def setup_level():
    """Game mode override, nav mesh, street-end blockers and lighting fixes on L_Eternals."""
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if not world.get_path_name().startswith(MAP):
        les.load_level(MAP)
        world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    ws = world.get_world_settings()
    ws.set_editor_property("default_game_mode", eal.load_asset(f"{BP}/BP_EternalsGM").generated_class())
    for a in eas.get_all_level_actors():
        if a.get_actor_label().startswith("ET_"):
            eas.destroy_actor(a)
    # navigation volume over the street and junction
    nav = eas.spawn_actor_from_class(unreal.NavMeshBoundsVolume, unreal.Vector(600, 0, 200))
    nav.set_actor_label("ET_NavBounds")
    nav.set_actor_scale3d(unreal.Vector(35, 27, 6))   # default brush is 200 cm
    nav.set_folder_path("Gameplay")
    # invisible walls where the street is open
    for label, loc, scale in (("ET_BlockSouth", (3000, -2520, 400), (13, 0.5, 9)),
                              ("ET_BlockNorth", (3000, 2520, 400), (13, 0.5, 9)),
                              ("ET_BlockWest", (-2520, 0, 400), (0.5, 22, 9)),
                              ("ET_BlockSky", (600, 0, 1400), (70, 60, 0.5))):
        b = eas.spawn_actor_from_object(eal.load_asset("/Engine/BasicShapes/Cube"), unreal.Vector(*loc))
        b.set_actor_label(label)
        b.set_actor_scale3d(unreal.Vector(*scale))
        b.set_actor_hidden_in_game(True)
        b.static_mesh_component.set_collision_profile_name("BlockAll")
        b.static_mesh_component.set_editor_property("can_ever_affect_navigation", label != "ET_BlockSky")
        b.set_folder_path("Gameplay")
    # sky light: the street has no sky atmosphere, so capture the scene instead of real-time sky capture
    for a in eas.get_all_level_actors():
        if isinstance(a, unreal.SkyLight):
            sc = a.get_component_by_class(unreal.SkyLightComponent)
            sc.set_editor_property("real_time_capture", False)
            sc.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_CAPTURED_SCENE)
        if isinstance(a, unreal.PlayerStart):
            a.set_actor_location(unreal.Vector(-2150, 150, 120), False, True)
            a.set_actor_rotation(unreal.Rotator(0, 0, 0), True)
    les.save_current_level()
    _log("level set up")


def project_settings():
    """Game instance, default maps and dynamic nav mesh (needs an editor restart to take full effect)."""
    gms = unreal.get_default_object(unreal.GameMapsSettings)
    gms.set_editor_property("game_instance_class", unreal.SoftClassPath(cls("BP_EternalsGI")))
    gms.set_editor_property("editor_startup_map", unreal.SoftObjectPath(f"{MAP}.L_Eternals"))
    gms.set_editor_property("game_default_map", unreal.SoftObjectPath(f"{MAP}.L_Eternals"))
    gms.set_editor_property("global_default_game_mode", unreal.SoftClassPath(cls("BP_EternalsGM")))
    unreal.SystemLibrary.execute_console_command(None, "")
    for obj in (gms,):
        try:
            obj.save_config()
        except Exception:
            pass
    nav = unreal.get_default_object(unreal.RecastNavMesh)
    nav.set_editor_property("runtime_generation", unreal.RuntimeGenerationType.DYNAMIC)
    try:
        nav.save_config()
    except Exception:
        pass
    _log("project settings saved")


async def expose_vars(call_tool):
    """Mark every member variable instance-editable (designer tweaks on placed actors, PIE test scripts)."""
    n = 0
    for name in ORDER:
        bp = eal.load_asset(f"{BP}/{name}")
        for spec in SPECS[name].get("vars", []):
            try:
                await call_tool(K.BT + "SetVariableInstanceEditable", blueprint={"refPath": bp.get_path_name()},
                                variableName=spec[0], bInstanceEditable=True)
                n += 1
            except Exception:
                pass
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
        eal.save_loaded_asset(bp)
    return n


def setup_humanoids():
    """Vesper and AXIOM use the stock mannequin skeleton and its animations, with Blender-built parts attached."""
    manny = eal.load_asset("/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple")
    abp = unreal.load_class(None, "/Game/Characters/Mannequins/Anims/Unarmed/ABP_Unarmed.ABP_Unarmed_C")
    for name, mesh_scale, hh, radius in (("BP_Vesper", (1.05, 1.05, 1.2), 108.0, 38.0),
                                         ("BP_Axiom", (1.35, 1.35, 1.35), 120.0, 60.0)):
        c, bp = _cdo(name)
        mesh = c.get_editor_property("mesh")
        mesh.set_editor_property("skeletal_mesh_asset", manny)
        mesh.set_editor_property("anim_class", abp)
        mesh.set_editor_property("relative_location", unreal.Vector(0, 0, -hh if name == "BP_Vesper" else -70))
        mesh.set_editor_property("relative_rotation", unreal.Rotator(roll=0, pitch=0, yaw=-90))
        mesh.set_editor_property("relative_scale3d", unreal.Vector(*mesh_scale))
        cap = c.get_editor_property("capsule_component")
        cap.set_editor_property("capsule_half_height", hh)
        cap.set_editor_property("capsule_radius", radius)
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
        eal.save_loaded_asset(bp)
    _log("humanoid bosses set up")


# ------------------------------------------------------------------ iteration 2: parts on the mannequin
import json  # noqa: E402

REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
CHAR_INFO = os.path.join(REPO, "tempo", "env", "blender", "Exports", "characters.json")
PART_GROUPS = {"BP_Operative": ["operative"], "BP_Vesper": ["vesper"], "BP_Axiom": ["axiom"],
               "BP_Enemy": ["bot_heavy", "bot_spec"]}
# components from iteration 1 that the new parts replace (kept on the Blueprint with no mesh)
RETIRED = {"BP_Operative": ["Helmet", "ChestCell", "Belt"], "BP_Vesper": ["Head", "Collar", "Blade"],
           "BP_Axiom": ["Helm", "Chest"]}


def part_specs(bp_name):
    info = json.load(open(CHAR_INFO))["assets"]
    out = []
    for name, a in info.items():
        if a.get("group") in PART_GROUPS.get(bp_name, []) and a.get("bone"):
            folder = a["group"].capitalize()
            out.append(("P_" + name[3:], f"{MESH}/{folder}/{name}", a["bone"], a["group"]))
    return out


def write_parts_dsl(bp_name, specs):
    os.makedirs(os.path.join(DSL_DIR, "gen"), exist_ok=True)
    lines = ["; generated by eternals_game.build_parts from characters.json: do not edit",
             "(fn `AttachParts`"]
    for comp, _mesh, bone, _g in specs:
        lines.append(f'  (`SceneComponent.K2_AttachToComponent` :`self` (`self.{comp}`) :`Parent` (`self.Mesh`) '
                     f':`SocketName` "{bone}" :`LocationRule` (enumliteral `EAttachmentRule` "SnapToTarget") '
                     f':`RotationRule` (enumliteral `EAttachmentRule` "SnapToTarget") '
                     f':`ScaleRule` (enumliteral `EAttachmentRule` "SnapToTarget") :`bWeldSimulatedBodies` false)')
    lines[-1] += ")"
    with open(os.path.join(DSL_DIR, "gen", bp_name + "_parts.bpdsl"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


async def build_parts(call_tool):
    """Adds one StaticMeshComponent per body part (tagged BodyPart + group) and writes AttachParts."""
    report = {}
    for bp_name in PART_GROUPS:
        bp = eal.load_asset(f"{BP}/{bp_name}")
        specs = part_specs(bp_name)
        for comp, mesh, bone, group in specs:
            K.add_component(bp, comp, unreal.StaticMeshComponent, parent="Mesh", mesh=mesh,
                            props={"component_tags": ["BodyPart", group], "cast_shadow": True})
            t = K.component_template(bp, comp)
            t.set_collision_profile_name("NoCollision")
        for old in RETIRED.get(bp_name, []):
            t = K.component_template(bp, old)
            if t:
                t.set_editor_property("static_mesh", None)
        write_parts_dsl(bp_name, specs)
        await K.compile_bp(call_tool, bp)
        eal.save_loaded_asset(bp)
        report[bp_name] = len(specs)
    return report


# ------------------------------------------------------------------ iteration 2: low-health screen effect
MPC = f"{MAT}/MPC_Eternals"
PP_LOW = f"{MAT}/M_PP_LowHealth"


def build_lowhealth_pp():
    """Post-process material driven by MPC_Eternals.LowHealth (0..1) and .Glitch (0..1): red edges,
    colour drain and a horizontal RGB split. Added as a blendable on every level's post-process volume."""
    mel = unreal.MaterialEditingLibrary
    if not eal.does_asset_exist(MPC):
        mpc = tools.create_asset("MPC_Eternals", MAT, unreal.MaterialParameterCollection,
                                 unreal.MaterialParameterCollectionFactoryNew())
    mpc = eal.load_asset(MPC)
    sp = []
    for n in ("LowHealth", "Glitch"):
        p = unreal.CollectionScalarParameter()
        p.set_editor_property("parameter_name", n)
        p.set_editor_property("default_value", 0.0)
        sp.append(p)
    mpc.set_editor_property("scalar_parameters", sp)
    eal.save_loaded_asset(mpc)
    if eal.does_asset_exist(PP_LOW):
        eal.delete_asset(PP_LOW)
    m = tools.create_asset("M_PP_LowHealth", MAT, unreal.Material, unreal.MaterialFactoryNew())
    m.set_editor_property("material_domain", unreal.MaterialDomain.MD_POST_PROCESS)
    m.set_editor_property("blendable_location", unreal.BlendableLocation.BL_SCENE_COLOR_AFTER_TONEMAPPING)

    def E(cls, x, y):
        return mel.create_material_expression(m, cls, x, y)

    def C(a, ao, b, bi):
        mel.connect_material_expressions(a, ao, b, bi)

    def coll(name, y):
        e = E(unreal.MaterialExpressionCollectionParameter, -1600, y)
        e.set_editor_property("collection", mpc)
        e.set_editor_property("parameter_name", name)
        return e

    k = coll("LowHealth", 0)
    g = coll("Glitch", 150)
    uv = E(unreal.MaterialExpressionTextureCoordinate, -1600, -300)
    # RGB split: offset U by Glitch * 0.006
    off = E(unreal.MaterialExpressionMultiply, -1350, 150)
    C(g, "", off, "A")
    off.set_editor_property("const_b", 0.006)
    off2 = E(unreal.MaterialExpressionAppendVector, -1200, 150)
    C(off, "", off2, "A")
    z = E(unreal.MaterialExpressionConstant, -1350, 260)
    C(z, "", off2, "B")
    uvr = E(unreal.MaterialExpressionAdd, -1050, -200)
    C(uv, "", uvr, "A")
    C(off2, "", uvr, "B")
    uvb = E(unreal.MaterialExpressionSubtract, -1050, -50)
    C(uv, "", uvb, "A")
    C(off2, "", uvb, "B")

    def scene(y, uvin=None):
        t = E(unreal.MaterialExpressionSceneTexture, -850, y)
        t.set_editor_property("scene_texture_id", unreal.SceneTextureId.PPI_POST_PROCESS_INPUT0)
        if uvin is not None:
            C(uvin, "", t, "UVs")
        return t

    s0, sr, sb = scene(-400), scene(-200, uvr), scene(0, uvb)

    def mask(src, r, gg, b, y):
        e = E(unreal.MaterialExpressionComponentMask, -650, y)
        e.set_editor_property("r", r)
        e.set_editor_property("g", gg)
        e.set_editor_property("b", b)
        e.set_editor_property("a", False)
        C(src, "Color", e, "")
        return e

    cr, cg, cb = mask(sr, True, False, False, -200), mask(s0, False, True, False, -400), mask(sb, False, False, True, 0)
    rg = E(unreal.MaterialExpressionAppendVector, -450, -300)
    C(cr, "", rg, "A")
    C(cg, "", rg, "B")
    rgb = E(unreal.MaterialExpressionAppendVector, -300, -250)
    C(rg, "", rgb, "A")
    C(cb, "", rgb, "B")
    # colour drain
    de = E(unreal.MaterialExpressionDesaturation, -150, -250)
    C(rgb, "", de, "")
    dk = E(unreal.MaterialExpressionMultiply, -300, -50)
    C(k, "", dk, "A")
    dk.set_editor_property("const_b", 0.65)
    C(dk, "", de, "Fraction")
    # red vignette: distance from screen centre
    dist = E(unreal.MaterialExpressionDistance, -1300, -500)
    C(uv, "", dist, "A")
    c2 = E(unreal.MaterialExpressionConstant2Vector, -1500, -560)
    c2.set_editor_property("r", 0.5)
    c2.set_editor_property("g", 0.5)
    C(c2, "", dist, "B")
    vs = E(unreal.MaterialExpressionSubtract, -1100, -500)
    C(dist, "", vs, "A")
    vs.set_editor_property("const_b", 0.3)
    vm = E(unreal.MaterialExpressionMultiply, -950, -500)
    C(vs, "", vm, "A")
    vm.set_editor_property("const_b", 2.4)
    vsat = E(unreal.MaterialExpressionSaturate, -800, -500)
    C(vm, "", vsat, "")
    vk = E(unreal.MaterialExpressionMultiply, -650, -560)
    C(vsat, "", vk, "A")
    C(k, "", vk, "B")
    vk2 = E(unreal.MaterialExpressionAdd, -500, -560)
    C(vk, "", vk2, "A")
    kk = E(unreal.MaterialExpressionMultiply, -650, -460)
    C(k, "", kk, "A")
    kk.set_editor_property("const_b", 0.07)
    C(kk, "", vk2, "B")
    vs2 = E(unreal.MaterialExpressionSaturate, -350, -560)
    C(vk2, "", vs2, "")
    red = E(unreal.MaterialExpressionConstant3Vector, -350, -700)
    red.set_editor_property("constant", unreal.LinearColor(0.45, 0.0, 0.01, 1))
    tint = E(unreal.MaterialExpressionMultiply, -150, -450)
    C(de, "", tint, "A")
    tc = E(unreal.MaterialExpressionConstant3Vector, -350, -400)
    tc.set_editor_property("constant", unreal.LinearColor(1.0, 0.3, 0.26, 1))
    C(tc, "", tint, "B")
    redsum = E(unreal.MaterialExpressionAdd, 0, -500)
    C(tint, "", redsum, "A")
    C(red, "", redsum, "B")
    lerp = E(unreal.MaterialExpressionLinearInterpolate, 150, -300)
    C(de, "", lerp, "A")
    C(redsum, "", lerp, "B")
    C(vs2, "", lerp, "Alpha")
    mel.connect_material_property(lerp, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(m)
    eal.save_loaded_asset(m)
    return "pp built"


def add_pp_blendable():
    """Adds M_PP_LowHealth to the open level's post-process volume(s)."""
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    mat = eal.load_asset(PP_LOW)
    n = 0
    for a in eas.get_all_level_actors():
        if isinstance(a, unreal.PostProcessVolume):
            s = a.get_editor_property("settings")
            wb = s.get_editor_property("weighted_blendables")
            arr = [b for b in wb.get_editor_property("array") if b.get_editor_property("object") != mat]
            b = unreal.WeightedBlendable()
            b.set_editor_property("weight", 1.0)
            b.set_editor_property("object", mat)
            arr.append(b)
            wb.set_editor_property("array", arr)
            s.set_editor_property("weighted_blendables", wb)
            a.set_editor_property("settings", s)
            n += 1
    return n


def set_v2_defaults():
    """Crouch, slide, cover, gun animation and cover actor defaults (after build_shells/build_graphs)."""
    op, opbp = _cdo("BP_Operative")
    mv = op.get_editor_property("character_movement")
    nav = mv.get_editor_property("nav_agent_props")
    nav.set_editor_property("can_crouch", True)
    mv.set_editor_property("nav_agent_props", nav)
    mv.set_editor_property("crouched_half_height", 46.0)
    mv.set_editor_property("max_walk_speed_crouched", 280.0)
    op.set_editor_property("crouched_eye_height", 40.0)
    for k, v in {"ReloadTotal": 1.6, "EquipTimer": 0.7, "Health": 100.0, "MaxHealth": 100.0}.items():
        op.set_editor_property(k, v)
    op.set_editor_property("GunLoc", unreal.Vector(30, 16, -19))
    for c in ("GunMag", "GunBolt", "HandR", "HandL"):
        t = _tmpl("BP_Operative", c)
        t.set_collision_profile_name("NoCollision")
        t.set_editor_property("cast_shadow", False)
    cv, cbp = _cdo("BP_Cover")
    cv.set_editor_property("tags", ["Cover"])
    m = _tmpl("BP_Cover", "Mesh")
    m.set_collision_profile_name("BlockAll")
    m.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    m.set_editor_property("can_ever_affect_navigation", True)
    ax, axbp = _cdo("BP_Axiom")
    for name in ("BP_Operative", "BP_Cover", "BP_Axiom", "BP_Enemy", "BP_Vesper"):
        bp = eal.load_asset(f"{BP}/{name}")
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
        eal.save_loaded_asset(bp)
    return "v2 defaults set"


def set_v3_defaults():
    """Server model hookup, aim down the sights and headshots (after build_shells/build_graphs)."""
    gi, gibp = _cdo("BP_EternalsGI")
    for k, v in {"ServerUrl": "http://127.0.0.1:8010", "bModelEnabled": True, "ModelStatus": "rules",
                 "PendingKind": "check", "HazardScale": 1.0, "CoverShare": 0.8, "ModelTier": 3}.items():
        gi.set_editor_property(k, v)
    op, opbp = _cdo("BP_Operative")
    op.set_editor_property("HeadshotMul", 2.0)
    op.set_editor_property("AimLoc", unreal.Vector(23, 0, -12.4))   # carbine position when aiming: optic top just under the crosshair
    for bp in (gibp, opbp):
        eal.save_loaded_asset(bp)
    _log("v3 defaults set")
