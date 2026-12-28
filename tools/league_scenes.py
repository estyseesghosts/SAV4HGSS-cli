"""Compile Platinum League first-clear, rematch and encounter gates.

Run `python tools/league_scenes.py /path/to/pokeplatinum` to regenerate
`registry/league-scenes.json` deterministically. All requires are checked
against the named recorded or derived checkpoint.
"""
import base64
import json
import sys
from pathlib import Path

from compile_sinnoh import flags, maps, repo, registry

TIMELINE = registry / "timeline"
scenes = []
leaders = ["aaron", "bertha", "flint", "lucian"]
lobby = "pokemon_league_north_pokecenter_1f"
pt02 = json.loads((TIMELINE / "pt-02.json").read_text())["state"]
states = {p.stem: json.loads(p.read_text())["state"] for p in TIMELINE.glob("pt-*.json")}


def state_of(base):
    return states[base]


def assert_gates(scene):
    s = state_of(scene["base"])
    f = set(s["flags"])
    w = s["work"]
    if "requireBadges" in scene:
        assert s["badges"] == scene["requireBadges"], scene["id"]
    assert all(x in f for x in scene.get("requireSet", [])), scene["id"]
    assert all(x not in f for x in scene.get("requireClear", [])), scene["id"]
    assert all(w[int(k)] == v for k, v in scene.get("requireWork", {}).items()), scene["id"]
    if scene.get("requireNationalDex"):
        dex = base64.b64decode(s["regions"]["dexUnlocks"]) if isinstance(s["regions"]["dexUnlocks"], str) else s["regions"]["dexUnlocks"]
        assert dex[3] == 1, scene["id"]


def add(scene):
    assert_gates(scene)
    scenes.append(scene)


def base_requires(clear_charon=True, badges=255):
    req_set = [flags["FLAG_FIRST_ARRIVAL_POKEMON_LEAGUE"],
               flags["FLAG_POKEMON_LEAGUE_DOOR_GUARD_MOVED_AWAY"]]
    req_clear = []
    if clear_charon:
        req_clear.append(flags["FLAG_ARRESTED_CHARON_STARK_MOUNTAIN"])
    return dict(requireBadges=badges, requireSet=req_set, requireClear=req_clear)


# First-time League arrival: the door guard inspects all eight badges.
add(dict(
    id="pt-league-door-guard-first",
    title="Pokemon League door guard inspecting eight badges",
    kind="league", base="pt-league-first",
    map=maps["MAP_HEADER_" + lobby.upper()],
    x=11, y=3, direction=0,
    set=[flags["FLAG_POKEMON_LEAGUE_DOOR_GUARD_MOVED_AWAY"]],
    clear=[flags["FLAG_HIDE_POKEMON_LEAGUE_AARON_ROOM_ENTRANCE_DOOR"],
           flags["FLAG_HIDE_POKEMON_LEAGUE_BERTHA_ROOM_ENTRANCE_DOOR"],
           flags["FLAG_HIDE_POKEMON_LEAGUE_FLINT_ROOM_ENTRANCE_DOOR"],
           flags["FLAG_HIDE_POKEMON_LEAGUE_LUCIAN_ROOM_ENTRANCE_DOOR"],
           flags["FLAG_DEFEATED_AARON"], flags["FLAG_DEFEATED_BERTHA"],
           flags["FLAG_DEFEATED_FLINT"], flags["FLAG_DEFEATED_LUCIAN"]],
    work={},
    requireBadges=255,
    requireSet=[flags["FLAG_FIRST_ARRIVAL_POKEMON_LEAGUE"]],
    requireClear=[flags["FLAG_POKEMON_LEAGUE_DOOR_GUARD_MOVED_AWAY"]],
    sources=[f"{lobby}/scripts.s:16-31,37-73",
             f"{lobby}/events.json object_events LOCALID_LEAGUE_NORTH_DOOR_GUARD"],
    notes="Show all eight badges to the guard to open the Elite Four door. "
          "The guard's movement animation and badge fanfare are not modeled.",
))

# First-time Platform Lift entrance to Aaron's room.
add(dict(
    id="pt-league-elevator-first",
    title="Pokemon League platform lift to Aaron's room",
    kind="league", base="pt-league-guards-cleared",
    map=maps["MAP_HEADER_POKEMON_LEAGUE_ELEVATOR_TO_AARON_ROOM"],
    x=4, y=11, direction=0,
    set=[], clear=[],
    work={"0": 1},
    requireBadges=255,
    requireSet=[flags["FLAG_POKEMON_LEAGUE_DOOR_GUARD_MOVED_AWAY"]],
    requireWork={"0": 0},
    sources=["pokemon_league_elevator_to_aaron_room/scripts.s:9-23",
             "pokemon_league_elevator_to_aaron_room/events.json coord_events[0]"],
    notes="CheckPlatformLiftNotUsedWhenEnteredMap sets VAR_MAP_LOCAL_0x00=1 "
          "to disable the lift, or the coord event triggers the platform lift. "
          "The physical lift animation is not modeled.",
))

# First-time rival encounter in the north Pokemon Center.
add(dict(
    id="pt-league-rival-first",
    title="First-time Pokemon League rival battle aftermath",
    kind="league", base="pt-league-guards-cleared",
    map=maps["MAP_HEADER_" + lobby.upper()],
    x=10, y=4, direction=0,
    set=[flags["FLAG_HIDE_POKEMON_LEAGUE_NORTH_POKECENTER_1F_RIVAL"]],
    clear=[],
    work={str(flags["VAR_RIVAL_BEAT_SUNYSHORE_GYM"] - 0x4000): 1},
    requireBadges=255,
    requireWork={str(flags["VAR_RIVAL_BEAT_SUNYSHORE_GYM"] - 0x4000): 0},
    sources=[f"{lobby}/scripts.s:108-117,140-168,185-191",
             f"{lobby}/events.json coord_events[0]"],
    notes="The coord event clears FLAG_HIDE_POKEMON_LEAGUE_NORTH_POKECENTER_1F_"
          "RIVAL to bring the rival in; after defeating him the hide flag is "
          "restored and VAR_RIVAL_BEAT_SUNYSHORE_GYM=1. Actor movement and "
          "the party-dependent rival team are not modeled.",
))

# First-time Elite Four rooms, staged from the forward-chained derived bases.
first_bases = ["pt-league-guards-cleared", "pt-e4-bertha-first", "pt-e4-flint-first",
               "pt-e4-lucian-first", "pt-e4-cynthia-first"]
for index, leader in enumerate(leaders + ["champion"]):
    folder = f"pokemon_league_{leader}_room"
    events = json.loads((repo / "res/field/maps" / folder / "events.json").read_text())
    entry = next(w for w in events["warp_events"]
                 if w["dest_header_id"].endswith(f"ELEVATOR_TO_{leader.upper()}_ROOM"))
    tag = leader.upper()
    init = (repo / "res/field/maps" / folder / "init.s").read_text()
    local = 3 if index == 4 else 1
    assert f"InitScriptGoToIfEqual VAR_MAP_LOCAL_0x0{local}, 0, 2" in init
    req = base_requires()
    if leader == "champion":
        # OnFrame_EnterRoom auto-starts Cynthia's initial battle and sets
        # FLAG_ALT_MUSIC_CHAMPION_ROOM; Hall of Fame clears it afterward.
        add(dict(
            id="pt-first-e4-cynthia",
            title="First-time Champion Cynthia battle approach",
            kind="league", base=first_bases[index],
            map=maps["MAP_HEADER_" + folder.upper()],
            x=entry["x"], y=entry["z"], direction=0,
            set=[flags["FLAG_ALT_MUSIC_CHAMPION_ROOM"]],
            clear=[],
            work={str(local): 1},
            requireBadges=255,
            requireSet=req["requireSet"],
            requireClear=req["requireClear"] + [flags["FLAG_DEFEATED_CYNTHIA"],
                                                 flags["FLAG_GAME_COMPLETED"]],
            sources=[f"{lobby}/scripts.s:16-30", f"{folder}/events.json {entry['id']}",
                     f"{folder}/init.s:4-11", f"{folder}/scripts.s:14-25,62-63"],
            notes="OnFrame_EnterRoom walks the player to Cynthia, sets "
                  "FLAG_ALT_MUSIC_CHAMPION_ROOM and starts "
                  "TRAINER_CHAMPION_CYNTHIA because "
                  "FLAG_ARRESTED_CHARON_STARK_MOUNTAIN is unset. Platform lift "
                  "movement and the battle are not modeled.",
        ))
    else:
        add(dict(
            id=f"pt-first-e4-{leader}",
            title=f"First-time Elite Four {leader.title()} battle approach",
            kind="league", base=first_bases[index],
            map=maps["MAP_HEADER_" + folder.upper()],
            x=entry["x"], y=entry["z"], direction=0,
            set=[],
            clear=[flags[f"FLAG_HIDE_POKEMON_LEAGUE_{tag}_ROOM_ENTRANCE_DOOR"]],
            work={str(local): 1},
            requireBadges=255,
            requireSet=req["requireSet"],
            requireClear=req["requireClear"] + [flags[f"FLAG_DEFEATED_{tag}"]],
            requireWork={str(local): 0},
            sources=[f"{lobby}/scripts.s:16-30", f"{folder}/events.json {entry['id']}",
                     f"{folder}/init.s:4-11", f"{folder}/scripts.s:10-24,61-70"],
            notes=f"OnFrame_EnterRoom clears the entrance-door hide flag and "
                  f"sets VAR_MAP_LOCAL_0x0{local}=1. Talking to {leader.title()} "
                  f"then starts the first-time trainer battle because "
                  f"FLAG_ARRESTED_CHARON_STARK_MOUNTAIN is unset at line 18. "
                  f"Actor movement and the battle are not modeled.",
        ))

# First-time Hall of Fame recording from the Champion-victory derived base.
hof = "pokemon_league_hall_of_fame"
add(dict(
    id="pt-first-hall-of-fame",
    title="First Hall of Fame entry and postgame activation",
    kind="league", base="pt-hall-of-fame-first",
    map=maps["MAP_HEADER_" + hof.upper()],
    x=8, y=15, direction=0,
    set=[flags["FLAG_UNLOCKED_VS_SEEKER_LVL_4"],
         flags["FLAG_GAME_COMPLETED"],
         flags["FLAG_HIDE_SENDOFF_SPRING_CYNTHIA"]],
    clear=[flags["FLAG_HIDE_DAY_CARE_GYM_GUIDE"],
           flags["FLAG_ALT_MUSIC_CHAMPION_ROOM"],
           flags["FLAG_HIDE_SANDGEM_TOWN_COUNTERPART"],
           flags["FLAG_HIDE_CANALAVE_LIBRARY_1F_LUCIAN"],
           flags["FLAG_TALKED_TO_CELESTIC_TOWN_CAVE_CYNTHIA"]],
    work={"271": 1, "196": 0, "197": 0, "89": 0, "88": 0},
    requireBadges=255,
    requireSet=[flags["FLAG_DEFEATED_CYNTHIA"]],
    requireClear=[flags["FLAG_GAME_COMPLETED"]],
    sources=[f"{hof}/scripts.s:10-19,39-62,123-144,146-208",
             "src/system_flags.c:64-67",
             f"{hof}/events.json warp_events WARP_POKEMON_LEAGUE_HALLWAY_TO_HALL_OF_FAME"],
    notes="GetLeagueVictories=0 selects the first-victory messages. "
          "FLAG_GAME_COMPLETED is set by SystemFlag_SetGameCompleted after "
          "the Hall of Fame recording; the postgame flag reset shows Cynthia, "
          "Rowan, Lucian and the guardians. The Hall of Fame animation and "
          "party healing are not modeled.",
))

# Elite Four rematches on the recorded postgame pt-02 base.
for index, leader in enumerate(leaders + ["champion"]):
    folder = f"pokemon_league_{leader}_room"
    path = repo / "res/field/maps" / folder
    events = json.loads((path / "events.json").read_text())
    entry = next(w for w in events["warp_events"] if w["dest_header_id"].endswith(f"ELEVATOR_TO_{leader.upper()}_ROOM"))
    init = (path / "init.s").read_text()
    local = 3 if index == 4 else 1
    assert f"InitScriptGoToIfEqual VAR_MAP_LOCAL_0x0{local}, 0, 2" in init
    on, off = [], []
    for j, opponent in enumerate(leaders):
        tag = opponent.upper()
        (on if j < index else off).append(flags[f"FLAG_DEFEATED_{tag}"])
        (off if j < index else on).append(flags[f"FLAG_HIDE_POKEMON_LEAGUE_{tag}_ROOM_ENTRANCE_DOOR"])
        (on if j < index else off).append(flags[f"FLAG_HIDE_POKEMON_LEAGUE_{tag}_ROOM_EXIT_DOOR"])
    name = "Cynthia" if index == 4 else leader.title()
    add(dict(id="pt-rematch-" + name.lower(), title=f"League rematch with {name}",
        kind="league", base="pt-02", map=maps["MAP_HEADER_" + folder.upper()],
        x=entry["x"], y=entry["z"], direction=0,
        set=sorted(on), clear=sorted(off), work={str(local): 0}, requireBadges=255,
        requireSet=[flags["FLAG_" + f] for f in ("GAME_COMPLETED", "ARRESTED_CHARON_STARK_MOUNTAIN",
                    "POKEMON_LEAGUE_DOOR_GUARD_MOVED_AWAY")],
        sources=[f"{lobby}/scripts.s:16-30", f"{folder}/events.json {entry['id']}",
                 f"{folder}/init.s:4-11",
                 f"{folder}/scripts.s:10-32"] + [f"pokemon_league_{earlier}_room/scripts.s:10-28" for earlier in leaders[:index]],
        notes="The room entry script moves the player. " + ("Cynthia starts automatically." if index == 4 else f"Talk to {name} to battle.")))

# Heatran after Buck's Stark Mountain errand.
add(dict(id="pt-heatran", title="Heatran after Buck returns to the Battleground", kind="legendary",
    base="pt-02", map=maps["MAP_HEADER_STARK_MOUNTAIN_ROOM_3"], x=7, y=7, direction=0,
    requireBadges=255, requireNationalDex=True,
    requireSet=[flags["FLAG_" + f] for f in ("GAME_COMPLETED", "ARRESTED_CHARON_STARK_MOUNTAIN",
                 "TALKED_TO_BATTLEGROUND_BUCK", "BUCK_LEFT_BATTLEGROUND")],
    requireClear=[flags["FLAG_CAUGHT_HEATRAN"], flags["FLAG_BATTLED_STARK_MOUNTAIN_ROOM_3_HEATRAN"]],
    set=[flags["FLAG_HIDE_STARK_MOUNTAIN_ROOM_3_BUCK"]],
    clear=[flags["FLAG_HIDE_STARK_MOUNTAIN_ROOM_3_HEATRAN"], flags["FLAG_MAP_LOCAL_REMOVE_OBJECT"]],
    work={str(flags["VAR_STARK_MOUNTAIN_ROOM_3_STATE"] - 0x4000): 1},
    sources=["battleground/scripts.s:114-127", "stark_mountain_room_3/scripts.s:13-44,73-100",
             "stark_mountain_room_3/events.json LOCALID_HEATRAN", "stark_mountain_room_3/init.s:4-11"],
    notes="Face north and interact. The map transition checks the National Dex, Buck, game completion and room state."))

# Old Chateau TV before Rotom (night clock requirement is unmodeled).
add(dict(id="pt-rotom-tv", title="Old Chateau TV before Rotom", kind="encounter",
    base="pt-01", map=maps["MAP_HEADER_OLD_CHATEAU_BACK_MIDDLE_WEST_ROOM"], x=11, y=4, direction=0,
    requireClear=[flags["FLAG_CAUGHT_OLD_CHATEAU_ROTOM"], flags["FLAG_DAILY_BATTLED_OLD_CHATEAU_ROTOM"]],
    set=[], clear=[], work={},
    sources=["old_chateau_back_middle_west_room/scripts.s:8-29",
             "old_chateau_back_middle_west_room/events.json bg_events[0]"],
    notes="Requires night on the game clock. Interact with the TV and answer yes. Daytime takes the ordinary TV branch."))

ids = [s["id"] for s in scenes]
assert len(ids) == len(set(ids))
assert not (set(ids) & {s["id"] for s in json.loads((registry / "platinum-scenes.json").read_text())})
(registry / "league-scenes.json").write_text(json.dumps(scenes, indent=2) + "\n")
print(f"{len(scenes)} League scenes written")
