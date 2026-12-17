"""Play-in-editor test helpers for ETERNALS (run through the editor's execute_python while PIE runs).

    import eternals_test as et
    et.state()                 # game mode, game instance, player and enemy state as a dict
    et.goto_core()             # teleport the player next to the nearest uncollected core
    et.kill_all()              # damage every enemy to death (tests drops, kill metrics, ambush flow)
    et.set_start_level(n)      # before PIE: the next PIE starts at level n (writes the save slot)
"""
import unreal

BP = "/Game/Eternals/Blueprints"


def world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()


def _cls(name):
    # EditorAssetLibrary is unavailable while PIE runs; load the generated class directly
    return unreal.load_class(None, f"{BP}/{name}.{name}_C")


def actors(name):
    w = world()
    return list(unreal.GameplayStatics.get_all_actors_of_class(w, _cls(name))) if w else []


def gm():
    return unreal.GameplayStatics.get_game_mode(world())


def gi():
    return unreal.GameplayStatics.get_game_instance(world())


def player():
    return unreal.GameplayStatics.get_player_character(world(), 0)


def g(o, k):
    try:
        v = o.get_editor_property(k)
        if isinstance(v, float):
            return round(v, 2)
        return v if isinstance(v, (int, bool, str)) else str(v)
    except Exception as e:
        return f"?{e}"


def state():
    if not world():
        return {"pie": False}
    m, i, p = gm(), gi(), player()
    loc = p.get_actor_location()
    return {
        "level": g(i, "CurrentLevel"),
        "gm": {k: g(m, k) for k in ("CoresCollected", "AliveEnemies", "LevelTime", "bExitOpen", "bLevelDone",
                                     "bInCutscene", "CutStep", "CutTime", "RespawnTimer", "bVesperTriggered")},
        "boss": str(m.get_editor_property("Boss").get_name()) if m.get_editor_property("Boss") else None,
        "ai": {k: g(i, k) for k in ("ProfileTier", "SkillScore", "Difficulty", "Strength", "Weakness", "CoachTip",
                                     "LvShots", "LvHits", "LvDamageTaken", "LvDeaths", "LvKills", "LvDashes",
                                     "LvReactionCount", "ExtraEnemies", "AggressionMul", "bVesperIntroDone")},
        "player": {"pos": [round(loc.x), round(loc.y), round(loc.z)],
                   **{k: g(p, k) for k in ("Health", "Mag", "Reserve", "bDead", "bInputLocked", "bReloading")}},
        "enemies": [(g(e, "EnemyType"), g(e, "Health"), g(e, "bEngaged"),
                     [round(c) for c in (e.get_actor_location().x, e.get_actor_location().y)]) for e in actors("BP_Enemy")],
        "cores": [[round(c.get_actor_location().x), round(c.get_actor_location().y)] for c in actors("BP_ResonanceCore")],
        "pickups": len(actors("BP_Pickup")),
        "exit": len(actors("BP_Extraction")),
    }


def teleport(x, y, z=150.0):
    p = player()
    p.set_actor_location(unreal.Vector(x, y, z), False, True)


def goto_core(offset=0.0):
    cores = actors("BP_ResonanceCore")
    if not cores:
        return "no cores"
    p = player()
    c = min(cores, key=lambda c: (c.get_actor_location() - p.get_actor_location()).length())
    l = c.get_actor_location()
    teleport(l.x + offset, l.y, 150.0)
    return [round(l.x), round(l.y)]


def goto_exit():
    ex = actors("BP_Extraction")
    if not ex:
        return "no exit"
    l = ex[0].get_actor_location()
    teleport(l.x, l.y, 150.0)
    return [round(l.x), round(l.y)]


def damage(actor, amount):
    unreal.GameplayStatics.apply_damage(actor, amount, None, player(), None)


def kill_all(name="BP_Enemy"):
    n = 0
    for e in actors(name):
        damage(e, 5000.0)
        n += 1
    return n


def damage_boss(amount):
    b = gm().get_editor_property("Boss")
    if b:
        damage(b, amount)
        return g(b, "Health")
    return None


def set_start_level(n, vesper_done=False, health=100.0):
    """Writes the save slot so the next PIE starts at level n with the given carried health (PIE stopped)."""
    sg_cls = _cls("SG_Eternals")
    sg = unreal.GameplayStatics.create_save_game_object(sg_cls)
    sg.set_editor_property("CurrentLevel", n)
    sg.set_editor_property("SkillScore", 0.45)
    sg.set_editor_property("Difficulty", 1.0)
    sg.set_editor_property("ProfileTier", "Unrated")
    sg.set_editor_property("bVesperIntroDone", vesper_done)
    sg.set_editor_property("CarryHealth", health)
    return unreal.GameplayStatics.save_game_to_slot(sg, "EternalsCampaign", 0)


def aim_at_nearest():
    p = player()
    es = actors("BP_Enemy")
    if not es:
        return None
    e = min(es, key=lambda e: (e.get_actor_location() - p.get_actor_location()).length())
    cam = p.get_editor_property("FirstPersonCamera").get_world_location()
    rot = unreal.MathLibrary.find_look_at_rotation(cam, e.get_actor_location())
    unreal.GameplayStatics.get_player_controller(world(), 0).set_control_rotation(rot)
    return [g(e, "EnemyType"), g(e, "Health"), round((e.get_actor_location() - p.get_actor_location()).length())]


def snap(name):
    """High-res screenshot of the PIE view into Saved/Screenshots."""
    unreal.SystemLibrary.execute_console_command(world(), f"HighResShot 1600x900 filename={name}")


def set_health(v):
    player().set_editor_property("Health", float(v))


def model_state():
    """Server model hookup and the new telemetry, as the game instance sees it."""
    i = gi()
    return {k: g(i, k) for k in ("ModelSession", "ModelStatus", "bUseExternalModel", "bModelWaiting", "ModelTier",
                                 "ExternalDifficulty", "Difficulty", "ModelFails", "HazardScale", "CoverShare",
                                 "LvHeadshots", "LvAimTime", "LvCoverTime", "LvSlides", "LvLowHealthTime",
                                 "LvCoverDestroyed", "AmbushJson")}


def force_check():
    """Run the 45 s check on the next frame."""
    gm().set_editor_property("AnalyzeTimer", 0.0)


def aim_at_head(index=0):
    """Point the view at the top of the nearest enemy's body (headshot zone). Returns its type and health."""
    p = player()
    es = sorted(actors("BP_Enemy"), key=lambda e: (e.get_actor_location() - p.get_actor_location()).length())
    if len(es) <= index:
        return None
    e = es[index]
    half = e.get_editor_property("capsule_component").get_scaled_capsule_half_height()
    cam = p.get_editor_property("FirstPersonCamera").get_world_location()
    target = e.get_actor_location() + unreal.Vector(0, 0, half * 0.75)
    rot = unreal.MathLibrary.find_look_at_rotation(cam, target)
    unreal.GameplayStatics.get_player_controller(world(), 0).set_control_rotation(rot)
    return [g(e, "EnemyType"), g(e, "Health"), round((e.get_actor_location() - p.get_actor_location()).length())]
