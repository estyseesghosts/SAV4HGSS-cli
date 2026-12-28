"""Generate Platinum story-scene gates from the pinned pret/pokeplatinum tree.

Run `python tools/platinum_scenes.py /path/to/pokeplatinum` to regenerate
`registry/platinum-scenes.json` and the derived `registry/timeline/pt-*.json`
checkpoints deterministically. Every scene's flags, work indices, items,
coordinates and source citations are resolved against the decomp symbols and
map event tables, and every require gate is checked against the named base.
"""

from __future__ import annotations

import base64
import json
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from derive_checkpoints import gym_win_pt, pt_gym, warp_platinum, write_derived

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry"
TIMELINE = REGISTRY / "timeline"
BADGE_RULES = REGISTRY / "platinum-us.badge-rules.json"
SINNOH = REGISTRY / "sinnoh.json"

DIR_NORTH = 0
DIR_SOUTH = 1
DIR_WEST = 2
DIR_EAST = 3
KEY_ITEM_FIRST = 428
KEY_ITEM_LAST = 468


def symbols(repo: Path, name: str) -> dict[str, int]:
    """Resolve the generated enum file the same way compile_sinnoh.py does."""
    result: dict[str, int] = {}
    value = -1
    for line in (repo / "generated" / (name + ".txt")).read_text().splitlines():
        key, sep, val = line.partition(" = ")
        if sep:
            value = int(val) if val.isdecimal() else result[val]
        else:
            value += 1
        result[key] = value
    return result


def events(repo: Path, folder: str) -> dict[str, Any]:
    """Read a map's event table."""
    path = repo / "res/field/maps" / folder / "events.json"
    return json.loads(path.read_text())


def key_items(state: dict[str, Any]) -> list[int]:
    """Read the Platinum Key Items pocket at bag 0x294."""
    bag = base64.b64decode(state["regions"]["bag"])
    pocket = bag[0x294 : 0x294 + 50 * 4]
    items = []
    for i in range(0, len(pocket), 4):
        item = struct.unpack_from("<H", pocket, i)[0]
        if item:
            items.append(item)
    return items


def load_state(name: str) -> dict[str, Any]:
    """Load a checkpoint state from the timeline catalog."""
    return json.loads((TIMELINE / f"{name}.json").read_text())["state"]


def derived_ops(
    parent: str,
    name: str,
    derivation: str,
    *,
    set_flags: list[int] | None = None,
    clear_flags: list[int] | None = None,
    work: dict[int, int] | None = None,
    grant_items: list[int] | None = None,
    dex_unlocks: bytes | None = None,
) -> dict[str, Any]:
    """Apply documented forward flag/work/key-item/dex operations to a parent."""
    state = load_state(parent)
    flags = set(state["flags"]) | set(set_flags or [])
    flags.difference_update(clear_flags or [])
    values = list(state["work"])
    for index, value in (work or {}).items():
        values[index] = value
    regions = dict(state["regions"])
    if dex_unlocks is not None:
        assert len(dex_unlocks) == 4, name
        before = base64.b64decode(regions["dexUnlocks"])
        assert all(a <= b for a, b in zip(before, dex_unlocks)), (name, "dex regression")
        regions["dexUnlocks"] = base64.b64encode(dex_unlocks).decode()
    if grant_items:
        bag = bytearray(base64.b64decode(regions["bag"]))
        items = key_items(state)
        for item in grant_items:
            assert item not in items, (name, item)
            items.append(item)
        assert len(items) <= 50, name
        pocket = bag[0x294 : 0x294 + 50 * 4]
        for i in range(len(pocket)):
            pocket[i] = 0
        for i, item in enumerate(items):
            struct.pack_into("<HH", bag, 0x294 + 4 * i, item, 1)
        regions["bag"] = base64.b64encode(bytes(bag)).decode()
    result = state | {"flags": sorted(flags), "work": values, "regions": regions}
    record = write_derived(name, result, parent, derivation)
    # Forward-only invariant: badges and key items never shrink.
    assert result["badges"] >= state["badges"], name
    assert set(key_items(state)).issubset(set(key_items(result))), name
    assert record["previousSha256"] == json.loads((TIMELINE / f"{parent}.json").read_text())["sourceSha256"]
    return result


def derive_checkpoints(repo: Path) -> None:
    """Write all derived Platinum timeline checkpoints in forward-only chains."""
    flag = symbols(repo, "vars_flags")
    item = symbols(repo, "items")
    rules = {r["badge"]["leader"]: r for r in json.loads(BADGE_RULES.read_text())["rules"]}

    def w(name: str) -> int:
        return flag[name] - flag["VARS_START"]

    def f(name: str) -> int:
        return flag[name]

    # Eight gym victories chained forward from the recorded pt-starter base.
    state = load_state("pt-starter")
    steps: list[str] = []
    for index, gym in enumerate(json.loads(SINNOH.read_text())["gyms"], 1):
        rule = rules[gym["leader"]]
        lines = f"{rule['source']['file']}:{rule['source']['lines'][0]}-{rule['source']['lines'][-1]}"
        step = (
            f"WarpPlatinum(map {gym['map']}, 11, 10, dir 1) "
            f"[src/HgssSave.Core/StoryState.cs:31]; "
            f"GymVictory.Win({gym['leader']}) "
            f"[src/HgssSave.Core/Sinnoh.cs:15; {lines}; "
            f"TM award {rule['conditionalReward']['scriptLines'][0]}-"
            f"{rule['conditionalReward']['scriptLines'][1]}]"
        )
        state = gym_win_pt(warp_platinum(state, gym["map"], 11, 10, 1), gym)
        steps.append(step)
        write_derived(f"pt-gym-{index}", state, "pt-starter" if index == 1 else f"pt-gym-{index - 1}",
                      "; ".join(steps))
        parent = load_state("pt-starter" if index == 1 else f"pt-gym-{index - 1}")
        assert state["badges"] > parent["badges"]
        assert set(key_items(parent)).issubset(set(key_items(state)))

    # pt-candice is the historical derived base (pt-01 + Candice's gym win).
    candice = pt_gym("Candice")
    raw_pt01 = load_state("pt-01")
    derived = gym_win_pt(warp_platinum(raw_pt01, candice["map"], 11, 28, 1), candice)
    write_derived(
        "pt-candice", derived, "pt-01",
        "src/HgssSave.Cli/Timeline.cs:175-180 (prior derivation); "
        "src/HgssSave.Core/StoryState.cs:31 WarpPlatinum(map 167, 11, 28, dir 1); "
        "src/HgssSave.Core/Sinnoh.cs:15 GymVictory.Win(Candice) plus TM72 "
        "pocket award (TryAwardTm) and flag " + str(candice["received"]) + ".",
    )

    # First-arrival League state, chained forward from the eight-badge gym base.
    league_set = [
        f("FLAG_FIRST_ARRIVAL_SUNYSHORE_CITY"),
        f("FLAG_VOLKNER_RETURNED_TO_GYM"),
        f("FLAG_FIRST_ARRIVAL_VICTORY_ROAD"),
        f("FLAG_FIRST_ARRIVAL_POKEMON_LEAGUE"),
    ] + [f(f"FLAG_HIDE_POKEMON_LEAGUE_{n.upper()}_ROOM_ENTRANCE_DOOR")
         for n in ("aaron", "bertha", "flint", "lucian")]
    league_clear = [
        f(f"FLAG_HIDE_POKEMON_LEAGUE_{n.upper()}_ROOM_EXIT_DOOR")
        for n in ("aaron", "bertha", "flint", "lucian")
    ] + [f(f"FLAG_DEFEATED_{n.upper()}") for n in ("aaron", "bertha", "flint", "lucian")]
    derived_ops(
        "pt-gym-8", "pt-league-first",
        "Forward story transition from eight badges: Sunyshore City Volkner "
        "[sunyshore_city/scripts.s:627], Victory Road first arrival "
        "[victory_road_1f/scripts.s:10], League first arrival, door guard "
        "badge check and E4 entrance/exit door and defeat reset "
        "[pokemon_league_north_pokecenter_1f/scripts.s:16-30].",
        set_flags=league_set,
        clear_flags=league_clear,
        work={w("VAR_SUNYSHORE_CITY_STATE"): 3},
    )

    # Door guard badge check opens the Elite Four entrance.
    derived_ops(
        "pt-league-first", "pt-league-guards-cleared",
        "Door guard badge check [pokemon_league_north_pokecenter_1f/scripts.s:37-73] "
        "sets FLAG_POKEMON_LEAGUE_DOOR_GUARD_MOVED_AWAY after examining all "
        "eight badges.",
        set_flags=[f("FLAG_POKEMON_LEAGUE_DOOR_GUARD_MOVED_AWAY")],
    )

    # First-time Elite Four victories, each chaining forward from the previous.
    order = ["aaron", "bertha", "flint", "lucian"]
    parent = "pt-league-guards-cleared"
    for index in range(4):
        leader = order[index]
        nxt = order[index + 1] if index < 3 else "cynthia"
        name = f"pt-e4-{nxt}-first"
        derived_ops(
            parent, name,
            f"First-time Elite Four victory over {leader.title()} "
            f"[pokemon_league_{leader}_room/scripts.s:14-24; "
            f"FLAG_ARRESTED_CHARON_STARK_MOUNTAIN unset selects the initial team "
            f"at line 18], then the exit door opens and the next room's entrance "
            f"door hides [pokemon_league_{leader}_room/scripts.s:22-24].",
            set_flags=[
                f(f"FLAG_DEFEATED_{leader.upper()}"),
                f(f"FLAG_HIDE_POKEMON_LEAGUE_{leader.upper()}_ROOM_EXIT_DOOR"),
            ],
            clear_flags=([f(f"FLAG_HIDE_POKEMON_LEAGUE_{nxt.upper()}_ROOM_ENTRANCE_DOOR")]
                         if index < 3 else []),
            work={w("VAR_MAP_LOCAL_0x01"): 0},
        )
        parent = name

    # First-time Champion Cynthia victory, before Hall of Fame entry.
    derived_ops(
        parent, "pt-hall-of-fame-first",
        "First-time Champion Cynthia victory "
        "[pokemon_league_champion_room/scripts.s:18-27, "
        "FLAG_ARRESTED_CHARON_STARK_MOUNTAIN unset at line 22 selects "
        "TRAINER_CHAMPION_CYNTHIA at line 63].",
        set_flags=[f("FLAG_DEFEATED_CYNTHIA")],
        work={w("VAR_MAP_LOCAL_0x01"): 0},
    )

    # Hall of Fame entry: postgame activation and victory flags.
    derived_ops(
        "pt-hall-of-fame-first", "pt-postgame-hof",
        "Hall of Fame entry [pokemon_league_hall_of_fame/scripts.s:47,56,123-144] "
        "and SystemFlag_SetGameCompleted [src/system_flags.c:64-67].",
        set_flags=[
            f("FLAG_UNLOCKED_VS_SEEKER_LVL_4"),
            f("FLAG_GAME_COMPLETED"),
            f("FLAG_HIDE_SENDOFF_SPRING_CYNTHIA"),
        ],
        clear_flags=[
            f("FLAG_HIDE_DAY_CARE_GYM_GUIDE"),
            f("FLAG_ALT_MUSIC_CHAMPION_ROOM"),
            f("FLAG_HIDE_SANDGEM_TOWN_COUNTERPART"),
            f("FLAG_HIDE_CANALAVE_LIBRARY_1F_LUCIAN"),
            f("FLAG_TALKED_TO_CELESTIC_TOWN_CAVE_CYNTHIA"),
        ],
        work={
            w("VAR_PLAYER_HOUSE_POSTGAME_STATE"): 1,
            w("VAR_SPEAR_PILLAR_DIALGA_STATE"): 0,
            w("VAR_SPEAR_PILLAR_PALKIA_STATE"): 0,
            w("VAR_ROAMING_MESPRIT_STATE"): 0,
            w("VAR_ROAMING_CRESSELIA_STATE"): 0,
        },
    )

    # Professor Oak's National Dex upgrade after completing the Sinnoh Dex
    # and the first Hall of Fame entry.
    derived_ops(
        "pt-postgame-hof", "pt-postgame-national-dex",
        "Forward National Dex upgrade at Sandgem Lab after the first Hall of "
        "Fame: SandgemTownLab_MetEverySinnohDex -> "
        "SandgemTownLab_EnableNationalDex "
        "[sandgem_town_pokemon_research_lab/scripts.s:477-512,514-574]: "
        "ClearFlag FLAG_HIDE_SANDGEM_TOWN_LAB_PROF_OAK (line 520), "
        "SetNationalDexEnabled (line 540; src/scrcmd.c:5466-5478, "
        "src/pokedex.c:1058-1062; modeled dexUnlocks region at "
        "src/HgssSave.PKHeX/TimelineSave.cs:35 set to pt-02's [1,0,1,1]), "
        "ITEM_POKE_RADAR gift (lines 563-565), and the conditional "
        "FLAG_HIDE_FIGHT_AREA_BLOCKADE (lines 539,572-574; "
        "fight_area/scripts.s:178-186 after the Fight Area visit).",
        set_flags=[f("FLAG_HIDE_FIGHT_AREA_BLOCKADE")],
        clear_flags=[f("FLAG_HIDE_SANDGEM_TOWN_LAB_PROF_OAK")],
        grant_items=[item["ITEM_POKE_RADAR"]],
        dex_unlocks=base64.b64decode(load_state("pt-02")["regions"]["dexUnlocks"]),
    )

    # Lake guardian reveal after returning to Sandgem Lab post-Distortion World.
    derived_ops(
        "pt-gym-8", "pt-sandgem-guardians",
        "Forward story transition SandgemTownLab_ObtainSunyshoresBadge "
        "[sandgem_town_pokemon_research_lab/scripts.s:105-117] and the "
        "Distortion World exit [sendoff_spring/scripts.s:37-47]: collector "
        "hidden, Sunyshore blocked, FLAG_GALACTIC_LEFT_LAKE_VALOR set and "
        "Uxie, Azelf and Mesprit reveal flags cleared.",
        set_flags=[f("FLAG_HIDE_VALOR_LAKEFRONT_COLLECTOR"),
                   f("FLAG_GALACTIC_LEFT_LAKE_VALOR")],
        clear_flags=[
            f("FLAG_HIDE_VERITY_CAVERN_MESPRIT"),
            f("FLAG_HIDE_VALOR_CAVERN_AZELF"),
            f("FLAG_HIDE_ACUITY_CAVERN_UXIE"),
        ],
        work={
            w("VAR_VALOR_LAKEFRONT_BLOCK_SUNYSHORE_STATE"): 1,
            w("VAR_SANDGEM_TOWN_LAB_STATE"): 3,
        },
    )

    # Turnback Cave Giratina's reveal is already applied on pt-postgame-hof
    # by Hall of Fame scripts.s:132,180-182 (its hide flag is clear on both
    # pt-02 and pt-postgame-hof), so no extra no-op derived checkpoint is made.

    # Verify the first-time E4 chain is forward of the recorded postgame pt-02
    # on shared progression gates and never loses a badge or key item.
    pt02 = load_state("pt-02")
    for name in ("pt-league-first", "pt-league-guards-cleared",
                 "pt-e4-bertha-first", "pt-e4-flint-first",
                 "pt-e4-lucian-first", "pt-e4-cynthia-first", "pt-hall-of-fame-first",
                 "pt-postgame-hof"):
        state = load_state(name)
        assert state["badges"] <= pt02["badges"], name
        shared = set(state["flags"]) & set(pt02["flags"])
        for leader in ("aaron", "bertha", "flint", "lucian"):
            defeated = f(f"FLAG_DEFEATED_{leader.upper()}")
            if defeated in shared:
                assert defeated in state["flags"], (name, defeated)
        if f("FLAG_GAME_COMPLETED") in pt02["flags"] and f("FLAG_GAME_COMPLETED") in state["flags"]:
            assert f("FLAG_UNLOCKED_VS_SEEKER_LVL_4") in state["flags"]


def load_states(repo: Path) -> dict[str, dict[str, Any]]:
    """Load every recorded and derived checkpoint used as a scene base."""
    states = {}
    for path in sorted(TIMELINE.glob("pt-*.json")):
        base = path.stem
        state = json.loads(path.read_text())["state"]
        state["keyItems"] = key_items(state)
        state["dexUnlocks"] = base64.b64decode(state["regions"]["dexUnlocks"])
        states[base] = state
    return states


def build_scenes(
    repo: Path, states: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Compose every scene with symbol and event-table assertions."""
    flag = symbols(repo, "vars_flags")
    map_id = symbols(repo, "map_headers")
    item = symbols(repo, "items")

    def f(name: str) -> int:
        return flag[name]

    def w(name: str) -> str:
        return str(flag[name] - flag["VARS_START"])

    def m(folder: str) -> int:
        return map_id["MAP_HEADER_" + folder.upper()]

    def it(name: str) -> int:
        return item[name]

    def coord(folder: str, script: str) -> tuple[int, int]:
        table = events(repo, folder)["coord_events"]
        entry = next(e for e in table if e["script"] == script)
        return entry["x"], entry["z"]

    def warp(
        folder: str, dest: str, dest_warp_id: str | None = None
    ) -> tuple[int, int]:
        table = events(repo, folder)["warp_events"]
        entry = next(
            e for e in table
            if e["dest_header_id"] == dest
            and (dest_warp_id is None or e.get("id") == dest_warp_id)
        )
        return entry["x"], entry["z"]

    def obj(folder: str, local_id: str) -> tuple[int, int]:
        table = events(repo, folder)["object_events"]
        entry = next(e for e in table if e.get("id") == local_id)
        return entry["x"], entry["z"]

    def bg(folder: str, script: str) -> tuple[int, int]:
        table = events(repo, folder)["bg_events"]
        entry = next(e for e in table if e.get("script") == script)
        return entry["x"], entry["z"]

    def scene(
        scene_id: str,
        title: str,
        kind: str,
        base: str,
        folder: str,
        pos: tuple[int, int],
        direction: int,
        sources: list[str],
        notes: str,
        set_flags: list[int] | None = None,
        clear_flags: list[int] | None = None,
        work: dict[str, int] | None = None,
        require_badges: int | None = None,
        require_set: list[int] | None = None,
        require_clear: list[int] | None = None,
        require_work: dict[str, int] | None = None,
        require_national_dex: bool = False,
        require_items: list[int] | None = None,
        grant_items: list[int] | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": scene_id,
            "title": title,
            "kind": kind,
            "base": base,
            "map": m(folder),
            "x": pos[0],
            "y": pos[1],
            "direction": direction,
            "set": sorted(set(set_flags or [])),
            "clear": sorted(set(clear_flags or [])),
            "work": dict(sorted((work or {}).items())),
            "sources": sources,
            "notes": notes,
        }
        if require_badges is not None:
            result["requireBadges"] = require_badges
        if require_set is not None:
            result["requireSet"] = sorted(set(require_set))
        if require_clear is not None:
            result["requireClear"] = sorted(set(require_clear))
        if require_work is not None:
            result["requireWork"] = dict(sorted(require_work.items()))
        if require_national_dex:
            result["requireNationalDex"] = True
        if require_items is not None:
            result["requireItems"] = sorted(set(require_items))
        if grant_items is not None:
            result["grantItems"] = sorted(set(grant_items))
        return result

    scenes: list[dict[str, Any]] = []
    candice_badges = states["pt-candice"]["badges"]
    assert candice_badges == 127, candice_badges

    # ------------------------------------------------------------------
    # Early story: Twinleaf, Route 201, Sandgem Lab, Jubilife, Oreburgh.
    # ------------------------------------------------------------------
    scenes.append(scene(
        "pt-twinleaf-rival-runs",
        "Twinleaf Town rival leaving home",
        "story", "pt-00", "twinleaf_town",
        coord("twinleaf_town", "TwinleafTown_CoordEvent_RivalWasLookingForYou"),
        DIR_WEST,
        ["twinleaf_town/scripts.s:14-24,39-41,394,423-424",
         "twinleaf_town/events.json coord_events[0],object_events LOCALID_RIVAL"],
        "Forward transition from the pre-starter checkpoint: the rival runs "
        "out of his house and VAR_TWINLEAF_TOWN_RIVAL_TRIGGER_STATE=1 plus "
        "VAR_TWINLEAF_TOWN_GUITARIST_TRIGGER_STATE=1 arm the guitarist "
        "blockade. Dialogue, actor movement and the starter selection are "
        "not modeled.",
        clear_flags=[f("FLAG_HIDE_TWINLEAF_TOWN_RIVAL")],
        work={w("VAR_TWINLEAF_TOWN_RIVAL_TRIGGER_STATE"): 1,
              w("VAR_TWINLEAF_TOWN_GUITARIST_TRIGGER_STATE"): 1},
        require_badges=0,
        require_work={w("VAR_TWINLEAF_TOWN_RIVAL_TRIGGER_STATE"): 0,
                      w("VAR_PLAYER_STARTER"): 0},
    ))

    scenes.append(scene(
        "pt-route201-rowan-briefcase",
        "Route 201 briefcase and Professor Rowan introduction",
        "story", "pt-00", "route_201",
        coord("route_201", "Route201_CoordEvent_ChooseStarterScene"),
        DIR_NORTH,
        ["route_201/scripts.s:122,208,224,270,278,301,334,340-361,401-407",
         "route_201/events.json coord_events[0],object_events LOCALID_BRIEFCASE"],
        "Forward transition staging the briefcase cutscene persistent state: "
        "Rowan, the counterpart and the briefcase are visible, "
        "VAR_FOLLOWER_RIVAL_STATE=1 and VAR_PLAYER_HOUSE_STATE=3 before the "
        "first rival battle. Party species, battle outcome and the warp home "
        "are not modeled.",
        clear_flags=[f("FLAG_HIDE_ROUTE_201_PROF_ROWAN"),
                     f("FLAG_HIDE_ROUTE_201_COUNTERPART"),
                     f("FLAG_HIDE_ROUTE_201_BRIEFCASE")],
        work={w("VAR_FOLLOWER_RIVAL_STATE"): 1, w("VAR_PLAYER_HOUSE_STATE"): 3},
        require_badges=0,
        require_clear=[f("FLAG_HAS_POKEDEX")],
        require_work={w("VAR_PLAYER_STARTER"): 0},
    ))

    scenes.append(scene(
        "pt-sandgem-lab-pokedex",
        "Sandgem Lab Pokedex and starter handoff",
        "story", "pt-00", "sandgem_town_pokemon_research_lab",
        obj("sandgem_town_pokemon_research_lab", "LOCALID_PROF_ROWAN"),
        DIR_SOUTH,
        ["sandgem_town_pokemon_research_lab/scripts.s:231,251,308-313",
         "sandgem_town_pokemon_research_lab/events.json object_events LOCALID_PROF_ROWAN"],
        "Forward transition from the pre-starter checkpoint applying the "
        "persistent effects of receiving the Pokedex and the counterpart's "
        "first Pokemon: FLAG_HAS_POKEDEX, FLAG_ALT_MUSIC_ROWANS_LAB, "
        "VAR_SANDGEM_TOWN_LAB_STATE=1 and the Sandgem counterpart visible. "
        "The starter choice and party are not modeled; the recorded pt-starter "
        "checkpoint supplies VAR_PLAYER_STARTER=387.",
        set_flags=[f("FLAG_HAS_POKEDEX"), f("FLAG_ALT_MUSIC_ROWANS_LAB")],
        clear_flags=[f("FLAG_HIDE_SANDGEM_TOWN_LAB_COUNTERPART")],
        work={w("VAR_SANDGEM_TOWN_LAB_STATE"): 1},
        require_badges=0,
        require_clear=[f("FLAG_HAS_POKEDEX")],
        require_work={w("VAR_SANDGEM_TOWN_LAB_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-poketch-received",
        "Jubilife Poketch Co. President giving the Poketch",
        "story", "pt-starter", "jubilife_city",
        obj("jubilife_city", "LOCALID_POKETCH_CO_PRESIDENT"),
        DIR_NORTH,
        ["jubilife_city/scripts.s:1402-1419,1429-1431,1464-1468",
         "jubilife_city/events.json object_events LOCALID_POKETCH_CO_PRESIDENT",
         "jubilife_city/events.json coord_events[4]"],
        "Forward transition from the starter checkpoint applying the "
        "Poketch campaign finish: FLAG_RECEIVED_POKETCH, Looker hidden, "
        "Poketch Co. President visible in the Poketch Company and "
        "VAR_JUBILIFE_CITY_STATE=2. The three coupon items and the Poketch "
        "apps themselves are not modeled.",
        set_flags=[f("FLAG_RECEIVED_POKETCH"), f("FLAG_HIDE_JUBILIFE_CITY_LOOKER")],
        clear_flags=[f("FLAG_HIDE_JUBILIFE_CITY_POKETCH_CO_PRESIDENT")],
        work={w("VAR_JUBILIFE_CITY_STATE"): 2, w("VAR_POKETCH_CAMPAIGN_STATE"): 2},
        require_badges=0,
        require_clear=[f("FLAG_RECEIVED_POKETCH")],
        require_work={w("VAR_JUBILIFE_CITY_STATE"): 0,
                      w("VAR_PLAYER_STARTER"): 387},
    ))

    scenes.append(scene(
        "pt-oreburgh-gate-hm06",
        "Oreburgh Gate hiker giving HM06 Rock Smash",
        "story", "pt-gym-1", "oreburgh_gate_1f",
        coord("oreburgh_gate_1f", "OreburghGate1F_CoordEvent_Hiker"),
        DIR_NORTH,
        ["oreburgh_gate_1f/scripts.s:12,19-20,28-33,43-45",
         "oreburgh_gate_1f/events.json coord_events[0]"],
        "Forward transition after the Coal Badge: the hiker checks "
        "BADGE_ID_COAL and grants ITEM_HM06, setting FLAG_RECEIVED_HM06 and "
        "VAR_OREBURGH_GATE_1F_HIKER_STATE=2. HMs live in the regular TM/HM "
        "pocket, so the item award is cited but not staged.",
        set_flags=[f("FLAG_RECEIVED_HM06"), f("FLAG_FIRST_ARRIVAL_OREBURGH_GATE")],
        work={w("VAR_OREBURGH_GATE_1F_HIKER_STATE"): 2},
        require_badges=1,
        require_clear=[f("FLAG_RECEIVED_HM06")],
        require_work={w("VAR_OREBURGH_GATE_1F_HIKER_STATE"): 1},
    ))

    scenes.append(scene(
        "pt-pal-pad-looker",
        "Jubilife Looker giving the Pal Pad after the Galactic battle",
        "story", "pt-gym-1", "jubilife_city",
        obj("jubilife_city", "LOCALID_LOOKER"),
        DIR_WEST,
        ["jubilife_city/scripts.s:958-959,1625-1650",
         "jubilife_city/events.json object_events LOCALID_LOOKER"],
        "Forward transition applying the Pal Pad gift from Looker after the "
        "Jubilife Galactic confrontation: VAR_JUBILIFE_LOOKER_PAL_PAD_STATE=2, "
        "Looker visible and ITEM_PAL_PAD granted in the Key Items pocket. "
        "Friend codes and the Pal Pad menu are not modeled.",
        clear_flags=[f("FLAG_HIDE_JUBILIFE_CITY_LOOKER")],
        work={w("VAR_JUBILIFE_LOOKER_PAL_PAD_STATE"): 2},
        require_badges=1,
        require_clear=[f("FLAG_RECEIVED_POKETCH")],
        require_work={w("VAR_JUBILIFE_LOOKER_PAL_PAD_STATE"): 1},
        grant_items=[it("ITEM_PAL_PAD")],
    ))

    scenes.append(scene(
        "pt-valley-windworks-mars",
        "Valley Windworks Commander Mars approach",
        "story", "pt-gym-1", "valley_windworks_building",
        obj("valley_windworks_building", "LOCALID_MARS"),
        DIR_NORTH,
        ["valley_windworks_building/scripts.s:17,32-40,60-88",
         "valley_windworks_building/events.json object_events LOCALID_MARS"],
        "Gate arming after the Coal Badge: FLAG_FIRST_ARRIVAL_VALLEY_WINDWORKS "
        "and VAR_VALLEY_WINDWORKS_TEAM_GALACTIC_STATE=1 arm the Mars "
        "confrontation before the windworks are restored. The trainer battle, "
        "Drifloon daily flag and actor movement are not modeled.",
        set_flags=[f("FLAG_FIRST_ARRIVAL_VALLEY_WINDWORKS")],
        work={w("VAR_VALLEY_WINDWORKS_TEAM_GALACTIC_STATE"): 1},
        require_badges=1,
        require_work={w("VAR_VALLEY_WINDWORKS_STATE"): 0,
                      w("VAR_VALLEY_WINDWORKS_TEAM_GALACTIC_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-eterna-galactic-looker",
        "Team Galactic Eterna Building Looker reveal",
        "story", "pt-gym-1", "team_galactic_eterna_building_1f",
        obj("team_galactic_eterna_building_1f", "LOCALID_LOOKER"),
        DIR_NORTH,
        ["team_galactic_eterna_building_1f/scripts.s:37-51",
         "team_galactic_eterna_building_1f/events.json object_events LOCALID_LOOKER"],
        "Forward transition after the Coal Badge: the Galactic grunt in "
        "disguise reveals himself as Looker "
        "(FLAG_HIDE_TEAM_GALACTIC_ETERNA_BUILDING_1F_LOOKER clear, "
        "FLAG_DUMMY_0x0071 set, VAR_TEAM_GALACTIC_ETERNA_BUILDING_1F_STATE=1). "
        "The Galactic building interiors and battles are not modeled.",
        set_flags=[f("FLAG_DUMMY_0x0071"),
                   f("FLAG_HIDE_TEAM_GALACTIC_ETERNA_BUILDING_1F_GRUNT_M_LOOKER")],
        clear_flags=[f("FLAG_HIDE_TEAM_GALACTIC_ETERNA_BUILDING_1F_LOOKER")],
        work={w("VAR_TEAM_GALACTIC_ETERNA_BUILDING_1F_STATE"): 1},
        require_badges=1,
        require_set=[f("FLAG_HIDE_TEAM_GALACTIC_ETERNA_BUILDING_1F_LOOKER")],
        require_work={w("VAR_TEAM_GALACTIC_ETERNA_BUILDING_1F_STATE"): 0},
    ))

    # ------------------------------------------------------------------
    # Eight first-time gym leader approaches, chained from pt-gym-0..7.
    # ------------------------------------------------------------------
    gym_setup = [
        # (leader folder, leader local id, base, prior badge mask, set, clear, work, sources, notes)
        ("oreburgh_city_gym", "LOCALID_ROARK", "pt-starter", 0,
         [f("FLAG_FIRST_ARRIVAL_OREBURGH_GATE")], [],
         {w("VAR_OREBURGH_CITY_STATE"): 1, w("VAR_OREBURGH_GATE_1F_HIKER_STATE"): 2},
         ["oreburgh_city_gym/scripts.s:10-18,28",
          "oreburgh_gate_1f/scripts.s:28-45",
          "oreburgh_city_gym/events.json object_events LOCALID_ROARK"],
         "First-time Coal Badge approach after entering Oreburgh through the "
         "gate. The badge branch at oreburgh_city_gym/scripts.s:14 is open "
         "because BADGE_ID_COAL is absent, and the trainer battle and victory "
         "effects are not modeled."),
        ("eterna_city_gym", "LOCALID_GARDENIA", "pt-gym-1", 1,
         [f("FLAG_FIRST_ARRIVAL_ETERNA_CITY"), f("FLAG_TRAVELED_WITH_CHERYL")], [],
         {w("VAR_ETERNA_FOREST_FOLLOWER_CHERYL_STATE"): 2},
         ["eterna_city_gym/scripts.s:60-76",
          "eterna_forest/scripts.s:206-213",
          "eterna_city_gym/events.json object_events LOCALID_GARDENIA"],
         "First-time Forest Badge approach after traveling through Eterna "
         "Forest with Cheryl. The gym's feature initialization and the "
         "Gardenia battle are not modeled."),
        ("veilstone_city_gym", "LOCALID_MAYLENE", "pt-gym-2", 3,
         [f("FLAG_FIRST_ARRIVAL_VEILSTONE_CITY")], [],
         {w("VAR_VEILSTONE_CITY_GALACTIC_WAREHOUSE_STATE"): 2,
          w("VAR_VEILSTONE_WAREHOUSE_GUARDS_FIGHTABLE"): 1},
         ["veilstone_city_gym/scripts.s:18-34",
          "veilstone_city/scripts.s:1078-1082",
          "veilstone_city_gym/events.json object_events LOCALID_MAYLENE"],
         "First-time Cobble Badge approach with the Galactic warehouse "
         "guards already fought. The warehouse key is a regular item and is "
         "not modeled; the Maylene battle is not represented."),
        ("pastoria_city_gym", "LOCALID_CRASHER_WAKE", "pt-gym-3", 7,
         [f("FLAG_FIRST_ARRIVAL_PASTORIA_CITY")], [],
         {w("VAR_PASTORIA_CITY_STATE"): 2},
         ["pastoria_city_gym/scripts.s:52-58",
          "pastoria_city/events.json object_events LOCALID_WAKE"],
         "First-time Fen Badge approach after the Pastoria Galactic incident. "
         "The Great Marsh Safari and water puzzles are not modeled."),
        ("hearthome_city_gym_leader_room", "LOCALID_FANTINA", "pt-gym-4", 15,
         [f("FLAG_FIRST_ARRIVAL_HEARTHOME_CITY")],
         [f("FLAG_HIDE_HEARTHOME_CITY_ROUTE_209_GATE_RIVAL")],
         {w("VAR_ROUTE_209_GATE_TO_HEARTHOME_CITY_STATE"): 0},
         ["hearthome_city_gym_leader_room/scripts.s:65-71",
          "route_209_gate_to_hearthome_city/scripts.s",
          "hearthome_city_gym_leader_room/events.json object_events LOCALID_FANTINA"],
         "First-time Relic Badge approach with the Route 209 rival gate open. "
         "The Hearthome Gym elevator puzzle and the Fantina battle are not "
         "modeled."),
        ("canalave_city_gym", "LOCALID_BYRON", "pt-gym-5", 31,
         [f("FLAG_FIRST_ARRIVAL_CANALAVE_CITY")], [],
         {w("VAR_CANALAVE_CITY_STATE"): 1},
         ["canalave_city_gym/scripts.s:25-31",
          "canalave_city/scripts.s:229-230",
          "canalave_city_gym/events.json object_events LOCALID_BYRON"],
         "First-time Mine Badge approach before the Canalave Library events. "
         "The gym's switch puzzle and the Byron battle are not modeled."),
        ("snowpoint_city_gym", "LOCALID_CANDICE", "pt-gym-6", 63,
         [f("FLAG_FIRST_ARRIVAL_SNOWPOINT_CITY")], [],
         {w("VAR_SNOWPOINT_CITY_STATE"): 0},
         ["snowpoint_city_gym/scripts.s:29-35",
          "route_217/scripts.s:24-47",
          "snowpoint_city_gym/events.json object_events LOCALID_CANDICE"],
         "First-time Icicle Badge approach, after the Route 217 Maylene "
         "cutscene and before the Lake Acuity confrontation. The ice puzzle "
         "and battle are not modeled."),
        ("sunyshore_city_gym_room_3", "LOCALID_VOLKNER", "pt-gym-7", 127,
         [f("FLAG_FIRST_ARRIVAL_SUNYSHORE_CITY"), f("FLAG_VOLKNER_RETURNED_TO_GYM")], [],
         {w("VAR_SUNYSHORE_CITY_STATE"): 1},
         ["sunyshore_city_gym_room_3/scripts.s:35-41",
          "sunyshore_city/scripts.s:627",
          "sunyshore_city_gym_room_3/events.json object_events LOCALID_VOLKNER"],
         "First-time Beacon Badge approach after Volkner returns to the gym. "
         "The gym's puzzle, the HM07 gift and the battle are not modeled."),
    ]
    for index, spec in enumerate(gym_setup, 1):
        folder, local, base, badges, sflags, cflags, wvars, src, note = spec
        rule = json.loads(BADGE_RULES.read_text())["rules"][index - 1]
        reward_flag = flag[rule["conditionalReward"]["receivedFlag"]]
        sources = src + [f"registry/platinum-us.badge-rules.json badge {index - 1}"]
        scenes.append(scene(
            f"pt-gym-{index}-approach",
            f"First-time {rule['badge']['leader']} gym battle approach",
            "gym", base, folder, obj(folder, local), DIR_NORTH,
            sources, note,
            set_flags=sflags, clear_flags=cflags, work=wvars,
            require_badges=badges,
            require_clear=[reward_flag],
        ))

    # ------------------------------------------------------------------
    # Story beats from the derived gym checkpoints.
    # ------------------------------------------------------------------
    scenes.append(scene(
        "pt-jubilife-after-grunts",
        "Jubilife Galactic grunts defeated and Fashion Case gift",
        "story", "pt-gym-1", "jubilife_city",
        obj("jubilife_city", "LOCALID_COLLECTOR"),
        DIR_NORTH,
        ["jubilife_city/scripts.s:888,954-986",
         "jubilife_city/events.json object_events LOCALID_COLLECTOR"],
        "Forward transition from the Coal Badge: applies the Jubilife "
        "Galactic battle aftermath (grunts hidden, Rowan and the counterpart "
        "leave, VAR_JUBILIFE_CITY_STATE=4, VAR_OREBURGH_CITY_STATE=3), then "
        "the collector's ITEM_FASHION_CASE gift. The double battle and "
        "accessory selection are not modeled.",
        set_flags=[f("FLAG_HIDE_JUBILIFE_GALACTIC_GRUNTS"),
                   f("FLAG_RECEIVED_FASHION_CASE")],
        clear_flags=[f("FLAG_HIDE_JUBILIFE_CITY_COLLECTOR"),
                     f("FLAG_HIDE_SANDGEM_TOWN_LAB_PROF_ROWAN")],
        work={w("VAR_JUBILIFE_CITY_STATE"): 4,
              w("VAR_JUBILIFE_LOOKER_PAL_PAD_STATE"): 2,
              w("VAR_OREBURGH_CITY_STATE"): 3},
        require_badges=1,
        require_clear=[f("FLAG_HIDE_JUBILIFE_GALACTIC_GRUNTS")],
        require_work={w("VAR_JUBILIFE_CITY_STATE"): 3},
        grant_items=[it("ITEM_FASHION_CASE")],
    ))

    scenes.append(scene(
        "pt-eterna-forest-cheryl-exit",
        "Eterna Forest Cheryl partnership complete",
        "story", "pt-gym-2", "eterna_forest",
        obj("eterna_forest", "LOCALID_CHERYL"),
        DIR_WEST,
        ["eterna_forest/scripts.s:206-213",
         "eterna_forest/events.json object_events LOCALID_CHERYL"],
        "Forward transition completing the Cheryl escort through Eterna "
        "Forest: FLAG_TRAVELED_WITH_CHERYL and "
        "VAR_ETERNA_FOREST_FOLLOWER_CHERYL_STATE=2 after the double battle. "
        "The follower system and healing are not modeled.",
        set_flags=[f("FLAG_TRAVELED_WITH_CHERYL")],
        work={w("VAR_ETERNA_FOREST_FOLLOWER_CHERYL_STATE"): 2},
        require_badges=3,
        require_clear=[f("FLAG_TRAVELED_WITH_CHERYL")],
        require_work={w("VAR_ETERNA_FOREST_FOLLOWER_CHERYL_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-veilstone-warehouse-storage-key",
        "Veilstone Galactic warehouse Storage Key grunt",
        "story", "pt-gym-3", "veilstone_city",
        obj("veilstone_city", "LOCALID_GALACTIC_GRUNT_M_STORAGE_KEY")
        if any(e.get("id") == "LOCALID_GALACTIC_GRUNT_M_STORAGE_KEY"
               for e in events(repo, "veilstone_city")["object_events"])
        else obj("veilstone_city", "LOCALID_LOOKER"),
        DIR_NORTH,
        ["veilstone_city/scripts.s:1078-1082,1139-1146",
         "veilstone_city/events.json object_events"],
        "Forward transition from the Cobble Badge: the warehouse grunt drops "
        "ITEM_STORAGE_KEY (FLAG_VEILSTONE_CITY_GRUNT_DROPPED_STORAGE_KEY) "
        "and Looker agrees to enter the hideout, setting warehouse state 3. "
        "ITEM_STORAGE_KEY is a regular item and is not modeled.",
        set_flags=[f("FLAG_VEILSTONE_CITY_GRUNT_DROPPED_STORAGE_KEY"),
                   f("FLAG_AGREED_WITH_LOOKER_TO_ENTER_HIDEOUT")],
        clear_flags=[f("FLAG_HIDE_VEILSTONE_CITY_LOOKER")],
        work={w("VAR_VEILSTONE_CITY_GALACTIC_WAREHOUSE_STATE"): 3},
        require_badges=7,
        require_clear=[f("FLAG_VEILSTONE_CITY_GRUNT_DROPPED_STORAGE_KEY"),
                       f("FLAG_AGREED_WITH_LOOKER_TO_ENTER_HIDEOUT")],
        require_work={w("VAR_VEILSTONE_CITY_GALACTIC_WAREHOUSE_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-lake-valor-saturn",
        "Lake Valor Commander Saturn after draining the lake",
        "story", "pt-gym-4", "valor_cavern",
        obj("valor_cavern", "LOCALID_SATURN"),
        DIR_NORTH,
        ["valor_cavern/scripts.s:14-15,82-89",
         "valor_cavern/events.json object_events LOCALID_SATURN"],
        "Forward transition after the Fen Badge: Saturn is defeated in "
        "Valor Cavern (FLAG_DEFEATED_COMMANDER_SATURN_VALOR_CAVERN, "
        "FLAG_ALT_MUSIC_LAKE_VALOR). The drained-lake warp persists until "
        "FLAG_GALACTIC_LEFT_LAKE_VALOR is set at the Distortion World exit "
        "[sendoff_spring/scripts.s:46]. The Azelf encounter and battle are "
        "not modeled.",
        set_flags=[f("FLAG_DEFEATED_COMMANDER_SATURN_VALOR_CAVERN"),
                   f("FLAG_ALT_MUSIC_LAKE_VALOR")],
        require_badges=15,
        require_clear=[f("FLAG_DEFEATED_COMMANDER_SATURN_VALOR_CAVERN")],
    ))

    scenes.append(scene(
        "pt-lake-verity-mars",
        "Lake Verity Commander Mars and Lake Acuity lead",
        "story", "pt-gym-5", "lake_verity",
        obj("lake_verity", "LOCALID_MARS"),
        DIR_NORTH,
        ["lake_verity/scripts.s:179,200-225",
         "lake_verity/events.json object_events LOCALID_MARS"],
        "Forward transition after the Relic Badge: Mars is defeated at Lake "
        "Verity, setting FLAG_ALT_MUSIC_LAKE_VERITY and "
        "FLAG_TEAM_GALACTIC_LEFT_LAKE_VERITY, revealing Jupiter at Lake "
        "Acuity and arming VAR_LAKE_ACUITY_STATE=1. The Mesprit roaming "
        "trigger and battle are not modeled.",
        set_flags=[f("FLAG_ALT_MUSIC_LAKE_VERITY"),
                   f("FLAG_TEAM_GALACTIC_LEFT_LAKE_VERITY"),
                   f("FLAG_HIDE_MT_CORONET_1F_NORTH_ROOM_1_GRUNTS_M")],
        clear_flags=[f("FLAG_HIDE_LAKE_ACUITY_JUPITER")],
        work={w("VAR_LAKE_ACUITY_STATE"): 1,
              w("VAR_LAKE_VERITY_PROF_ROWAN_STATE"): 1},
        require_badges=31,
        require_clear=[f("FLAG_TEAM_GALACTIC_LEFT_LAKE_VERITY")],
        require_work={w("VAR_LAKE_ACUITY_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-canalave-library-rowan",
        "Canalave Library Professor Rowan after Byron",
        "story", "pt-gym-6", "canalave_city",
        obj("canalave_city", "LOCALID_PROF_ROWAN"),
        DIR_NORTH,
        ["canalave_city/scripts.s:296-299",
         "canalave_city/events.json object_events LOCALID_PROF_ROWAN"],
        "Forward transition from the Mine Badge: Canalave City state 5 sends "
        "the counterpart, Rowan and the rival to Lake Verity, Acuity and "
        "Valor. The crossing to Lake Verity and the accompanying dialogue "
        "are not modeled.",
        work={w("VAR_CANALAVE_CITY_STATE"): 5,
              w("VAR_CANALAVE_LIBRARY_STATE"): 2},
        clear_flags=[f("FLAG_HIDE_CANALAVE_CITY_PROF_ROWAN")],
        require_badges=63,
        require_set=[f("FLAG_HIDE_CANALAVE_CITY_PROF_ROWAN")],
        require_work={w("VAR_CANALAVE_CITY_STATE"): 2},
    ))

    scenes.append(scene(
        "pt-sunyshore-flint",
        "Sunyshore City Flint rematch after the Icicle Badge",
        "story", "pt-gym-7", "sunyshore_city",
        obj("sunyshore_city", "LOCALID_FLINT"),
        DIR_NORTH,
        ["sunyshore_city/scripts.s:480-486,575-645",
         "sunyshore_city/events.json object_events LOCALID_FLINT"],
        "Forward transition after the Icicle Badge: Flint appears at the "
        "Sunyshore gate (VAR_SUNYSHORE_CITY_STATE=1, FLINT visible), and "
        "defeating him clears the path to Volkner's gym. The trainer battle "
        "and HM07 Rock Climb award are not modeled.",
        set_flags=[f("FLAG_FIRST_ARRIVAL_SUNYSHORE_CITY")],
        clear_flags=[f("FLAG_HIDE_SUNYSHORE_CITY_FLINT")],
        work={w("VAR_SUNYSHORE_CITY_STATE"): 1},
        require_badges=127,
        require_clear=[f("FLAG_HIDE_SUNYSHORE_CITY_FLINT")],
        require_work={w("VAR_SUNYSHORE_CITY_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-victory-road-first-arrival",
        "Victory Road entrance after the Beacon Badge",
        "story", "pt-gym-8", "victory_road_1f",
        warp("victory_road_1f", "MAP_HEADER_POKEMON_LEAGUE", "WARP_POKEMON_LEAGUE_1"),
        DIR_NORTH,
        ["victory_road_1f/scripts.s:10-14",
         "victory_road_1f/events.json warp_events WARP_POKEMON_LEAGUE_1"],
        "Forward transition from the eight-badge base: Victory Road first "
        "arrival sets FLAG_FIRST_ARRIVAL_VICTORY_ROAD, with the collector "
        "still visible because FLAG_GAME_COMPLETED is unset at "
        "victory_road_1f/scripts.s:11. The cave navigation is not modeled.",
        set_flags=[f("FLAG_FIRST_ARRIVAL_VICTORY_ROAD")],
        require_badges=255,
        require_clear=[f("FLAG_FIRST_ARRIVAL_VICTORY_ROAD"),
                       f("FLAG_GAME_COMPLETED")],
    ))

    # ------------------------------------------------------------------
    # Story beats from pt-01 and pt-candice.
    # ------------------------------------------------------------------
    scenes.append(scene(
        "pt-celestic-cave-painting",
        "Celestic Town cave painting and Cynthia",
        "story", "pt-gym-5", "celestic_town_cave",
        obj("celestic_town_cave", "LOCALID_CYNTHIA"),
        DIR_NORTH,
        ["celestic_town_cave/scripts.s:14-32,442-447",
         "celestic_town_cave/events.json object_events LOCALID_CYNTHIA"],
        "Gate arming on the six-badge base before Team Galactic's arrest: "
        "examining the painting sets FLAG_EXAMINED_CELESTIC_TOWN_CAVE_PAINTING "
        "and reveals the elder.Talking to Cynthia afterward is a separate "
        "postgame beat (pt-celestic-cave-cynthia-postgame). The Cyrus "
        "conversation is not modeled.",
        set_flags=[f("FLAG_EXAMINED_CELESTIC_TOWN_CAVE_PAINTING"),
                   f("FLAG_HIDE_CELESTIC_TOWN_ELDER")],
        clear_flags=[f("FLAG_HIDE_CELESTIC_TOWN_CAVE_ELDER")],
        work={w("VAR_CELESTIC_TOWN_STATE"): 1},
        require_badges=31,
        require_clear=[f("FLAG_EXAMINED_CELESTIC_TOWN_CAVE_PAINTING"),
                       f("FLAG_ARRESTED_CHARON_STARK_MOUNTAIN")],
        require_work={w("VAR_CELESTIC_TOWN_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-celestic-cave-cyrus",
        "Celestic Town cave Cyrus first encounter",
        "story", "pt-01", "celestic_town_cave",
        obj("celestic_town_cave", "LOCALID_CYRUS"),
        DIR_NORTH,
        ["celestic_town_cave/scripts.s:19,49-61",
         "celestic_town_cave/events.json object_events LOCALID_CYRUS"],
        "Gate arming after examining the cave painting: Cyrus becomes visible "
        "in the Celestic Town cave for the first conversation. The dialogue "
        "menu and battle are not modeled.",
        clear_flags=[f("FLAG_HIDE_CELESTIC_TOWN_CAVE_CYRUS"),
                     f("FLAG_HIDE_CELESTIC_TOWN_ELDER")],
        work={w("VAR_CELESTIC_TOWN_STATE"): 1},
        require_badges=63,
        require_set=[f("FLAG_EXAMINED_CELESTIC_TOWN_CAVE_PAINTING")],
        require_clear=[f("FLAG_ARRESTED_CHARON_STARK_MOUNTAIN")],
    ))

    scenes.append(scene(
        "pt-valor-cavern-saturn",
        "Valor Cavern Saturn confrontation approach",
        "story", "pt-gym-4", "valor_cavern",
        obj("valor_cavern", "LOCALID_SATURN"),
        DIR_NORTH,
        ["valor_cavern/scripts.s:14-15,70-89",
         "valor_cavern/events.json object_events LOCALID_SATURN"],
        "Gate arming after the Fen Badge: FLAG_GALACTIC_LEFT_LAKE_VALOR is "
        "clear so ValorCavern_OnTransition keeps the normal-lake warp, while "
        "Saturn's object is visible for the confrontation. The battle, "
        "FLAG_DEFEATED_COMMANDER_SATURN_VALOR_CAVERN and Azelf are not modeled.",
        set_flags=[f("FLAG_FIRST_ARRIVAL_VALOR_CAVERN")],
        require_badges=15,
        require_clear=[f("FLAG_DEFEATED_COMMANDER_SATURN_VALOR_CAVERN"),
                       f("FLAG_GALACTIC_LEFT_LAKE_VALOR"),
                       f("FLAG_HIDE_LAKE_VALOR_GALACTIC")],
    ))

    scenes.append(scene(
        "pt-veilstone-warehouse-looker-key",
        "Veilstone warehouse Looker with the Storage Key",
        "story", "pt-candice", "veilstone_city_galactic_warehouse",
        coord("veilstone_city_galactic_warehouse",
              "VeilstoneCityGalacticWarehouse_CoordEvent_LookerOpenDoor"),
        DIR_NORTH,
        ["veilstone_city/scripts.s:1078-1082,1139-1146",
         "veilstone_city_galactic_warehouse/scripts.s:138-172",
         "veilstone_city_galactic_warehouse/events.json coord_events[0]"],
        "Forward transition from the derived pt-candice base: the grunt "
        "drops ITEM_STORAGE_KEY (regular item, unmodeled), Looker reappears "
        "and agrees to open the Galactic HQ door, setting warehouse state 3. "
        "ITEM_STORAGE_KEY is not staged in the Key Items pocket.",
        set_flags=[f("FLAG_VEILSTONE_CITY_GRUNT_DROPPED_STORAGE_KEY"),
                   f("FLAG_AGREED_WITH_LOOKER_TO_ENTER_HIDEOUT")],
        clear_flags=[f("FLAG_HIDE_VEILSTONE_CITY_LOOKER")],
        work={w("VAR_VEILSTONE_CITY_GALACTIC_WAREHOUSE_STATE"): 3},
        require_badges=candice_badges,
        require_work={w("VAR_LAKE_ACUITY_STATE"): 1,
                      w("VAR_VEILSTONE_CITY_GALACTIC_WAREHOUSE_STATE"): 2},
    ))

    scenes.append(scene(
        "pt-galactic-hq-b2f-galactic-key",
        "Galactic HQ B2F Galactic Key pickup",
        "story", "pt-candice", "galactic_hq_b2f",
        obj("galactic_hq_b2f", "LOCALID_ITEM_GALACTIC_KEY"),
        DIR_NORTH,
        ["res/field/scripts/visible_items.s:1757-1761",
         "galactic_hq_b2f/events.json object_events LOCALID_ITEM_GALACTIC_KEY",
         "veilstone_city_galactic_warehouse/scripts.s:154-170"],
        "Forward transition from the derived pt-candice base: Looker opens "
        "the Galactic HQ door with ITEM_STORAGE_KEY, the Team Galactic "
        "objects disappear from the HQ, and the B2F visible item grants "
        "ITEM_GALACTIC_KEY in the Key Items pocket. The HQ exploration and "
        "regular-item Storage Key are not modeled.",
        set_flags=[f("FLAG_USED_STORAGE_KEY"),
                   f("FLAG_HIDE_VEILSTONE_CITY_LOOKER"),
                   f("FLAG_OBTAINED_GALACTIC_HQ_B2F_GALACTIC_KEY")],
        clear_flags=[f("FLAG_HIDE_GALACTIC_HQ_TEAM_GALACTIC")],
        work={w("VAR_VEILSTONE_CITY_GALACTIC_WAREHOUSE_STATE"): 4},
        require_badges=candice_badges,
        require_clear=[f("FLAG_USED_STORAGE_KEY"),
                       f("FLAG_OBTAINED_GALACTIC_HQ_B2F_GALACTIC_KEY")],
        require_work={w("VAR_VEILSTONE_CITY_GALACTIC_WAREHOUSE_STATE"): 2},
        grant_items=[it("ITEM_GALACTIC_KEY")],
    ))

    # ------------------------------------------------------------------
    # Postgame and legendaries from pt-02 and derived postgame bases.
    # ------------------------------------------------------------------
    scenes.append(scene(
        "pt-uxie-acuity-cavern",
        "Acuity Cavern Uxie after Sandgem Lab reveal",
        "legendary", "pt-sandgem-guardians", "acuity_cavern",
        obj("acuity_cavern", "LOCALID_UXIE"),
        DIR_NORTH,
        ["sandgem_town_pokemon_research_lab/scripts.s:105-117",
         "acuity_cavern/scripts.s:12-39",
         "acuity_cavern/events.json object_events LOCALID_UXIE"],
        "Post-Distortion-World gate: Sandgem Lab clears "
        "FLAG_HIDE_ACUITY_CAVERN_UXIE and Uxie's hide flag stays clear on "
        "pt-sandgem-guardians, so the OnLoad and object checks leave the "
        "legendary encounter available. The battle, catch and capture flag "
        "are not modeled.",
        require_badges=255,
        require_clear=[f("FLAG_HIDE_ACUITY_CAVERN_UXIE"),
                       f("FLAG_CAUGHT_UXIE")],
        require_work={w("VAR_SANDGEM_TOWN_LAB_STATE"): 3,
                      w("VAR_VALOR_LAKEFRONT_BLOCK_SUNYSHORE_STATE"): 1},
        set_flags=[f("FLAG_FIRST_ARRIVAL_ACUITY_CAVERN")],
    ))

    scenes.append(scene(
        "pt-azelf-valor-cavern",
        "Valor Cavern Azelf after Sandgem Lab reveal",
        "legendary", "pt-sandgem-guardians", "valor_cavern",
        obj("valor_cavern", "LOCALID_AZELF"),
        DIR_NORTH,
        ["sandgem_town_pokemon_research_lab/scripts.s:105-117",
         "valor_cavern/scripts.s:27-53",
         "valor_cavern/events.json object_events LOCALID_AZELF"],
        "Post-Distortion-World gate: Sandgem Lab clears "
        "FLAG_HIDE_VALOR_CAVERN_AZELF and keeps FLAG_GALACTIC_LEFT_LAKE_VALOR "
        "set on pt-sandgem-guardians, so the drained-lake warp and Azelf's "
        "object are armed. The battle and capture are not modeled.",
        require_badges=255,
        require_set=[f("FLAG_GALACTIC_LEFT_LAKE_VALOR")],
        require_clear=[f("FLAG_HIDE_VALOR_CAVERN_AZELF"),
                       f("FLAG_CAUGHT_AZELF")],
        require_work={w("VAR_SANDGEM_TOWN_LAB_STATE"): 3},
        set_flags=[f("FLAG_FIRST_ARRIVAL_VALOR_CAVERN")],
    ))

    scenes.append(scene(
        "pt-mesprit-verity-cavern",
        "Verity Cavern Mesprit roaming trigger",
        "legendary", "pt-sandgem-guardians", "verity_cavern",
        obj("verity_cavern", "LOCALID_MESPRIT"),
        DIR_NORTH,
        ["sandgem_town_pokemon_research_lab/scripts.s:105-117",
         "verity_cavern/scripts.s:10-47,105-108",
         "verity_cavern/events.json object_events LOCALID_MESPRIT"],
        "Forward transition from the Sandgem Lab reveal: talking to Mesprit "
        "sets FLAG_HIDE_VERITY_CAVERN_MESPRIT after ActivateRoamingPokemon "
        "and VAR_ROAMING_MESPRIT_STATE=1 (ROAMER_STATE_ROAMING). Rowan's "
        "entrance and the roaming encounter system are not modeled.",
        set_flags=[f("FLAG_HIDE_VERITY_CAVERN_MESPRIT")],
        work={w("VAR_ROAMING_MESPRIT_STATE"): 1},
        require_badges=255,
        require_clear=[f("FLAG_HIDE_VERITY_CAVERN_MESPRIT")],
        require_work={w("VAR_ROAMING_MESPRIT_STATE"): 0,
                      w("VAR_SANDGEM_TOWN_LAB_STATE"): 3},
    ))

    scenes.append(scene(
        "pt-giratina-turnback-cave",
        "Turnback Cave Giratina after Hall of Fame",
        "legendary", "pt-postgame-national-dex", "turnback_cave_giratina_room",
        obj("turnback_cave_giratina_room", "LOCALID_GIRATINA"),
        DIR_NORTH,
        ["pokemon_league_hall_of_fame/scripts.s:132,180-182",
         "turnback_cave_giratina_room/scripts.s:17-46,66",
         "turnback_cave_giratina_room/events.json object_events LOCALID_GIRATINA"],
        "Postgame gate: Hall of Fame clears "
        "FLAG_HIDE_TURNBACK_CAVE_GIRATINA_ROOM_GIRATINA when Giratina has "
        "not been caught, so the Turnback Cave encounter is armed. "
        "VAR_TURNBACK_CAVE_ROOMS_VISITED=3 governs the Reaper Cloth reward "
        "at line 66; the cave puzzles, battle and capture are not modeled.",
        work={w("VAR_TURNBACK_CAVE_ROOMS_VISITED"): 3},
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_HIDE_TURNBACK_CAVE_GIRATINA_ROOM_GIRATINA"),
                       f("FLAG_CAUGHT_GIRATINA")],
    ))

    scenes.append(scene(
        "pt-regigigas-snowpoint-temple",
        "Snowpoint Temple B5F Regigigas awakening",
        "legendary", "pt-02", "snowpoint_temple_b5f",
        obj("snowpoint_temple_b5f", "LOCALID_REGIGIGAS"),
        DIR_NORTH,
        ["snowpoint_city/scripts.s:28-49,65-116",
         "snowpoint_temple_b5f/scripts.s:20-35",
         "snowpoint_temple_b5f/events.json object_events LOCALID_REGIGIGAS"],
        "Postgame gate: after National Dex and game completion the guard "
        "opens the temple, and FLAG_AWAKENED_REGIGIGAS lets "
        "SnowpointTempleB5F_Regigigas skip the party check. "
        "CheckHasAllLegendaryTitansInParty (Regirock, Regice, Registeel in "
        "party) is not representable in flags/work/key items, so this scene "
        "stages the awakened gate and notes that party requirement.",
        set_flags=[f("FLAG_AWAKENED_REGIGIGAS")],
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_AWAKENED_REGIGIGAS"),
                       f("FLAG_CAUGHT_REGIGIGAS"),
                       f("FLAG_HIDE_SNOWPOINT_TEMPLE_B5F_REGIGIGAS")],
    ))

    scenes.append(scene(
        "pt-darkrai-newmoon-island",
        "Newmoon Island Forest Darkrai encounter approach",
        "legendary", "pt-02", "newmoon_island_forest",
        obj("newmoon_island_forest", "LOCALID_DARKRAI"),
        DIR_NORTH,
        ["newmoon_island_forest/scripts.s:12-25,37-58",
         "newmoon_island_forest/events.json object_events LOCALID_DARKRAI"],
        "Postgame gate: the National Dex, ITEM_MEMBER_CARD and the story "
        "Lunar Wing sequence gate Darkrai's appearance. The required "
        "distribution event DISTRIBUTION_EVENT_DARKRAI and the clock are not "
        "representable; this scene requires ITEM_MEMBER_CARD and stages "
        "VAR_DARKRAI_EVENT_STATE=2 plus the post-battle guide hide flag from "
        "line 52. ITEM_LUNAR_WING is a regular item in this script and is "
        "not staged.",
        set_flags=[f("FLAG_HIDE_CANALAVE_CITY_HARBOR_INN_GYM_GUIDE")],
        work={w("VAR_DARKRAI_EVENT_STATE"): 2},
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED"),
                     f("FLAG_TALKED_TO_BATTLEGROUND_BUCK")],
        require_clear=[f("FLAG_CAUGHT_DARKRAI"),
                       f("FLAG_HIDE_CANALAVE_CITY_HARBOR_INN_GYM_GUIDE")],
        require_items=[it("ITEM_MEMBER_CARD")],
    ))

    scenes.append(scene(
        "pt-fight-area-palmer",
        "Fight Area Frontier Brain Palmer arrival",
        "postgame", "pt-02", "fight_area",
        obj("fight_area", "LOCALID_PALMER"),
        DIR_NORTH,
        ["fight_area/scripts.s:132-133,170-187",
         "fight_area/events.json object_events LOCALID_PALMER"],
        "Postgame gate: with the National Dex enabled and the Fight Area "
        "blockade already lifted on pt-02, the rival battle aftermath clears "
        "FLAG_HIDE_FIGHT_AREA_PALMER so Palmer appears at the Battle Frontier "
        "gate. The Battle Tower challenges are not modeled.",
        clear_flags=[f("FLAG_HIDE_FIGHT_AREA_PALMER")],
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED"),
                     f("FLAG_HIDE_FIGHT_AREA_BLOCKADE"),
                     f("FLAG_HIDE_FIGHT_AREA_PALMER")],
        require_work={w("VAR_FIGHT_AREA_STATE"): 2},
    ))

    scenes.append(scene(
        "pt-battle-frontier-gate",
        "Battle Frontier gate first arrival",
        "postgame", "pt-02", "battle_frontier_gate_to_fight_area",
        warp("battle_frontier_gate_to_fight_area",
             "MAP_HEADER_BATTLE_FRONTIER_GATE_TO_FIGHT_AREA",
             "WARP_FIGHT_AREA")
        if any(e.get("dest_header_id") == "MAP_HEADER_BATTLE_FRONTIER_GATE_TO_FIGHT_AREA"
               for e in events(repo, "battle_frontier_gate_to_fight_area")["warp_events"])
        else obj("battle_frontier_gate_to_fight_area", "LOCALID_ATTENDANT_GENERAL"),
        DIR_NORTH,
        ["battle_frontier_gate_to_fight_area/scripts.s:21-28",
         "battle_frontier_gate_to_fight_area/events.json"],
        "Postgame gate: first arrival sets FLAG_FIRST_ARRIVAL_BATTLE_PARK, "
        "VAR_BATTLE_FRONTIER_GATE_TO_FIGHT_AREA_STATE=1 and hides the "
        "Jubilife TV ranking room workers. The seven Battle Frontier "
        "facilities and Battle Points are not modeled.",
        set_flags=[f("FLAG_FIRST_ARRIVAL_BATTLE_PARK"),
                   f("FLAG_HIDE_JUBILIFE_TV_3F_GLOBAL_RANKING_ROOM_WORKER"),
                   f("FLAG_HIDE_JUBILIFE_TV_3F_GROUP_RANKING_ROOM_WORKER")],
        work={w("VAR_BATTLE_FRONTIER_GATE_TO_FIGHT_AREA_STATE"): 1},
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_FIRST_ARRIVAL_BATTLE_PARK")],
        require_work={w("VAR_BATTLE_FRONTIER_GATE_TO_FIGHT_AREA_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-pal-park-lobby",
        "Pal Park receptionist after National Dex",
        "postgame", "pt-02", "pal_park_lobby",
        obj("pal_park_lobby", "LOCALID_WORKER"),
        DIR_NORTH,
        ["pal_park_lobby/scripts.s:25-27,51-66",
         "pal_park_lobby/events.json object_events"],
        "Postgame gate: National Dex and game completion open Pal Park. "
        "Talking to the receptionist sets "
        "FLAG_TALKED_TO_PAL_PARK_LOBBY_RECEPTIONIST; the six-species catching "
        "show and transfer from GBA cartridges are not modeled.",
        set_flags=[f("FLAG_TALKED_TO_PAL_PARK_LOBBY_RECEPTIONIST")],
        clear_flags=[f("FLAG_ALT_MUSIC_PAL_PARK")],
        work={w("VAR_PAL_PARK_STATE"): 1},
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_TALKED_TO_PAL_PARK_LOBBY_RECEPTIONIST")],
    ))

    scenes.append(scene(
        "pt-celestic-cave-cynthia-postgame",
        "Celestic Town cave Cynthia after Stark Mountain",
        "postgame", "pt-02", "celestic_town_cave",
        obj("celestic_town_cave", "LOCALID_CYNTHIA"),
        DIR_NORTH,
        ["celestic_town_cave/scripts.s:14,442-447",
         "pokemon_league_hall_of_fame/scripts.s:142",
         "celestic_town_cave/events.json object_events LOCALID_CYNTHIA"],
        "Postgame gate from Hall of Fame line 142 and the cave painting "
        "branch: with FLAG_ARRESTED_CHARON_STARK_MOUNTAIN set, Cynthia "
        "appears in the cave and FLAG_TALKED_TO_CELESTIC_TOWN_CAVE_CYNTHIA "
        "is set. The postgame dialogue is not modeled.",
        set_flags=[f("FLAG_TALKED_TO_CELESTIC_TOWN_CAVE_CYNTHIA")],
        clear_flags=[f("FLAG_HIDE_CELESTIC_TOWN_CAVE_CYNTHIA")],
        require_badges=255,
        require_set=[f("FLAG_GAME_COMPLETED"),
                     f("FLAG_ARRESTED_CHARON_STARK_MOUNTAIN")],
        require_clear=[f("FLAG_TALKED_TO_CELESTIC_TOWN_CAVE_CYNTHIA")],
    ))

    scenes.append(scene(
        "pt-canalave-library-lucian-postgame",
        "Canalave Library Lucian after Hall of Fame",
        "postgame", "pt-02", "canalave_library_1f",
        obj("canalave_library_1f", "LOCALID_LUCIAN"),
        DIR_NORTH,
        ["pokemon_league_hall_of_fame/scripts.s:141",
         "canalave_library_1f/scripts.s:95-125",
         "canalave_library_1f/events.json object_events LOCALID_LUCIAN"],
        "Postgame gate: Hall of Fame clears "
        "FLAG_HIDE_CANALAVE_LIBRARY_1F_LUCIAN so Lucian appears in Canalave "
        "Library for the postgame battle. The dialogue and rematch are not "
        "modeled.",
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_HIDE_CANALAVE_LIBRARY_1F_LUCIAN")],
        work={w("VAR_CANALAVE_LIBRARY_STATE"): 2},
    ))

    scenes.append(scene(
        "pt-veilstone-store-rowan",
        "Veilstone Store B1F Professor Rowan after Hall of Fame",
        "postgame", "pt-02", "veilstone_store_b1f",
        obj("veilstone_store_b1f", "LOCALID_PROF_ROWAN"),
        DIR_NORTH,
        ["pokemon_league_hall_of_fame/scripts.s:140,206-208",
         "veilstone_store_b1f/scripts.s:53-55",
         "veilstone_store_b1f/events.json object_events LOCALID_PROF_ROWAN"],
        "Postgame gate: Hall of Fame clears "
        "FLAG_HIDE_VEILSTONE_STORE_B1F_PROF_ROWAN so Rowan appears in the "
        "Veilstone Store basement; speaking to him sets "
        "FLAG_TALKED_TO_VEILSTONE_STORE_B1F_PROF_ROWAN and hides him. The "
        "dialogue is not modeled.",
        set_flags=[f("FLAG_TALKED_TO_VEILSTONE_STORE_B1F_PROF_ROWAN"),
                   f("FLAG_HIDE_VEILSTONE_STORE_B1F_PROF_ROWAN")],
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_HIDE_VEILSTONE_STORE_B1F_PROF_ROWAN"),
                       f("FLAG_TALKED_TO_VEILSTONE_STORE_B1F_PROF_ROWAN")],
    ))

    scenes.append(scene(
        "pt-battle-frontier-reporter",
        "Battle Frontier reporter after National Dex",
        "postgame", "pt-02", "battle_frontier",
        obj("battle_frontier", "LOCALID_REPORTER"),
        DIR_NORTH,
        ["battle_frontier/scripts.s:47-58",
         "battle_frontier/events.json object_events LOCALID_REPORTER"],
        "Postgame gate: with the National Dex enabled and postgame flag set, "
        "BattleFrontier_OnTransition clears "
        "FLAG_HIDE_BATTLE_FRONTIER_REPORTER and hides "
        "FLAG_HIDE_BATTLE_HALL_MAJOR_NPC. The reporter's random position and "
        "Battle Point rewards are not modeled.",
        set_flags=[f("FLAG_HIDE_BATTLE_HALL_MAJOR_NPC")],
        clear_flags=[f("FLAG_HIDE_BATTLE_FRONTIER_REPORTER")],
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_HIDE_BATTLE_FRONTIER_REPORTER")],
    ))

    scenes.append(scene(
        "pt-victory-road-collector-postgame",
        "Victory Road collector dialogue after National Dex",
        "postgame", "pt-02", "victory_road_1f",
        obj("victory_road_1f", "LOCALID_COLLECTOR"),
        DIR_NORTH,
        ["victory_road_1f/scripts.s:9-16,18-36",
         "victory_road_1f/events.json object_events LOCALID_COLLECTOR"],
        "Postgame gate: VictoryRoad_OnTransition checks both "
        "FLAG_GAME_COMPLETED and GetNationalDexEnabled before setting "
        "FLAG_HIDE_VICTORY_ROAD_1F_COLLECTOR; the recorded pt-02 base already "
        "has that hide flag, so the scene arms the collector's postgame "
        "dialogue branch at line 22 by revealing him. The dialogue itself is "
        "not modeled.",
        clear_flags=[f("FLAG_HIDE_VICTORY_ROAD_1F_COLLECTOR")],
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED"),
                     f("FLAG_HIDE_VICTORY_ROAD_1F_COLLECTOR")],
    ))


    scenes.append(scene(
        "pt-valley-windworks-after-mars",
        "Valley Windworks restored after Commander Mars",
        "story", "pt-gym-1", "valley_windworks_building",
        obj("valley_windworks_building", "LOCALID_SCIENTIST_PAPA"),
        DIR_SOUTH,
        ["valley_windworks_building/scripts.s:104-112,135-138,184-187",
         "valley_windworks_building/events.json object_events LOCALID_SCIENTIST_PAPA"],
        "Forward transition after the Mars battle: Galactic grunts hide, the "
        "Route 205 South Youngster reappears, VAR_VALLEY_WINDWORKS_STATE=2 "
        "and Looker's follow-up state is armed. The Drifloon daily encounter "
        "and the battle are not modeled.",
        set_flags=[f("FLAG_HIDE_ROUTE_205_SOUTH_GRUNTS"),
                   f("FLAG_DAILY_WON_AGAINST_VALLEY_WINDWORKS_OUTSIDE_DRIFLOON"),
                   f("FLAG_HIDE_ROUTE_205_SOUTH_LITTLE_GIRL")],
        clear_flags=[f("FLAG_HIDE_ROUTE_205_SOUTH_YOUNGSTER"),
                     f("FLAG_HIDE_VALLEY_WINDWORKS_BUILDING_LITTLE_GIRL")],
        work={w("VAR_VALLEY_WINDWORKS_STATE"): 2,
              w("VAR_VALLEY_WINDWORKS_TEAM_GALACTIC_STATE"): 2,
              w("VAR_VALLEY_WINDWORKS_LOOKER_STATE"): 1},
        require_badges=1,
        require_work={w("VAR_VALLEY_WINDWORKS_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-route209-gate-rival",
        "Route 209 Hearthome gate rival battle aftermath",
        "story", "pt-gym-4", "route_209_gate_to_hearthome_city",
        obj("route_209_gate_to_hearthome_city", "LOCALID_RIVAL"),
        DIR_NORTH,
        ["route_209_gate_to_hearthome_city/scripts.s:16-36,52-66",
         "route_209_gate_to_hearthome_city/events.json object_events LOCALID_RIVAL"],
        "Gate arming at the Hearthome gate: clearing the rival's hide flag "
        "brings him in for the scripted battle, after which "
        "VAR_ROUTE_209_GATE_TO_HEARTHOME_CITY_STATE=2 at line 66. The battle, "
        "party-dependent team and actor movement are not modeled.",
        clear_flags=[f("FLAG_HIDE_HEARTHOME_CITY_ROUTE_209_GATE_RIVAL")],
        work={w("VAR_ROUTE_209_GATE_TO_HEARTHOME_CITY_STATE"): 2},
        require_badges=15,
        require_set=[f("FLAG_HIDE_HEARTHOME_CITY_ROUTE_209_GATE_RIVAL")],
        require_work={w("VAR_ROUTE_209_GATE_TO_HEARTHOME_CITY_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-mt-coronet-looker-black-flute",
        "Mt. Coronet 2F Looker Black Flute gift",
        "story", "pt-01", "mt_coronet_2f",
        coord("mt_coronet_2f", "MtCoronet2F_CoordEvent_Looker"),
        DIR_NORTH,
        ["mt_coronet_2f/scripts.s:23-28,42-52,135-145",
         "mt_coronet_2f/events.json coord_events[0]"],
        "Forward transition on the six-badge base: Looker appears on Mt. "
        "Coronet 2F (VAR_MT_CORONET_2F_STATE=2) and gives ITEM_BLACK_FLUTE, "
        "setting FLAG_RECEIVED_MT_CORONET_2F_BLACK_FLUTE. The Black Flute is "
        "a regular item, so only its received flag is staged.",
        set_flags=[f("FLAG_RECEIVED_MT_CORONET_2F_BLACK_FLUTE")],
        clear_flags=[f("FLAG_HIDE_MT_CORONET_2F_LOOKER")],
        work={w("VAR_MT_CORONET_2F_STATE"): 2},
        require_badges=63,
        require_set=[f("FLAG_HIDE_MT_CORONET_2F_LOOKER")],
        require_clear=[f("FLAG_RECEIVED_MT_CORONET_2F_BLACK_FLUTE")],
        require_work={w("VAR_MT_CORONET_2F_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-galactic-hq-control-room-saturn",
        "Galactic HQ control room Commander Saturn",
        "story", "pt-candice", "galactic_hq_control_room",
        coord("galactic_hq_control_room", "GalacticHQControlRoom_CoordEvent_Saturn"),
        DIR_NORTH,
        ["galactic_hq_control_room/scripts.s:39-47",
         "galactic_hq_control_room/events.json coord_events[0]"],
        "Forward transition from the derived pt-candice base: Saturn is "
        "defeated in the control room, setting "
        "FLAG_DEFEATED_GALACTIC_HQ_CONTROL_ROOM_SATURN and "
        "VAR_GALACTIC_HQ_CONTROL_ROOM_STATE=1. The button puzzle and battle "
        "are not modeled.",
        set_flags=[f("FLAG_DEFEATED_GALACTIC_HQ_CONTROL_ROOM_SATURN")],
        work={w("VAR_GALACTIC_HQ_CONTROL_ROOM_STATE"): 1},
        require_badges=candice_badges,
        require_clear=[f("FLAG_DEFEATED_GALACTIC_HQ_CONTROL_ROOM_SATURN"),
                       f("FLAG_FREED_GALACTIC_HQ_POKEMON")],
        require_work={w("VAR_GALACTIC_HQ_CONTROL_ROOM_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-galactic-hq-lake-guardians-freed",
        "Galactic HQ control room lake guardians freed",
        "story", "pt-candice", "galactic_hq_control_room",
        bg("galactic_hq_control_room", "GalacticHQControlRoom_Button"),
        DIR_NORTH,
        ["galactic_hq_control_room/scripts.s:176-190,216-219,249-254",
         "galactic_hq_control_room/events.json bg_events GalacticHQControlRoom_Button"],
        "Forward transition after pressing the control room button: "
        "FLAG_FREED_GALACTIC_HQ_POKEMON, the lake guardian visible flag is "
        "cleared, the Mt. Coronet 2F cave painting is hidden and its shards "
        "and VAR_MT_CORONET_2F_STATE=1 are set. The guardian release "
        "animation is not modeled.",
        set_flags=[f("FLAG_FREED_GALACTIC_HQ_POKEMON"),
                   f("FLAG_HIDE_MT_CORONET_2F_CAVE_PAINTING")],
        clear_flags=[f("FLAG_HIDE_MT_CORONET_1F_NORTH_ROOM_1_GRUNT_F"),
                     f("FLAG_HIDE_GALACTIC_HQ_CONTROL_ROOM_LAKE_GUARDIANS"),
                     f("FLAG_HIDE_MT_CORONET_2F_CAVE_PAINTING_SHARDS")],
        work={w("VAR_GALACTIC_HQ_CONTROL_ROOM_STATE"): 0,
              w("VAR_MT_CORONET_2F_STATE"): 1},
        require_badges=candice_badges,
        require_clear=[f("FLAG_FREED_GALACTIC_HQ_POKEMON")],
    ))

    scenes.append(scene(
        "pt-spiritomb-hallowed-tower",
        "Route 209 Hallowed Tower Odd Keystone placement",
        "story", "pt-01", "route_209",
        bg("route_209", "Route209_HallowedTower"),
        DIR_NORTH,
        ["route_209/scripts.s:45-61,63-83",
         "route_209/events.json bg_events Route209_HallowedTower"],
        "Forward transition placing ITEM_ODD_KEYSTONE in the Hallowed Tower, "
        "setting VAR_HALLOWED_TOWER_STATE=1. The 32 Spiritomb wisp counter "
        "(GetSpiritombCounter) and ITEM_ODD_KEYSTONE in the normal bag are "
        "not representable in flags/work/key items.",
        work={w("VAR_HALLOWED_TOWER_STATE"): 1},
        require_badges=63,
        require_work={w("VAR_HALLOWED_TOWER_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-sendoff-spring-cynthia",
        "Sendoff Spring Cynthia after the Distortion World",
        "postgame", "pt-02", "sendoff_spring",
        obj("sendoff_spring", "LOCALID_CYNTHIA"),
        DIR_NORTH,
        ["sendoff_spring/scripts.s:25-49",
         "sendoff_spring/events.json object_events LOCALID_CYNTHIA"],
        "Postgame gate: Hall of Fame hides Cynthia at Sendoff Spring on "
        "pt-02; clearing that hide flag arms her postgame conversation and "
        "the Distortion World aftermath flags set at lines 37-47. The "
        "dialogue is not modeled.",
        set_flags=[f("FLAG_GALACTIC_LEFT_LAKE_VALOR"),
                   f("FLAG_HIDE_MT_CORONET_GALACTIC_GRUNTS")],
        clear_flags=[f("FLAG_HIDE_SENDOFF_SPRING_CYNTHIA")],
        work={w("VAR_EXITED_DISTORTION_WORLD_STATE"): 3},
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED"),
                     f("FLAG_HIDE_SENDOFF_SPRING_CYNTHIA")],
    ))

    scenes.append(scene(
        "pt-darkrai-harbor-inn",
        "Canalave Harbor Inn Lunar Wing and Newmoon Island warp",
        "legendary", "pt-02", "canalave_city_harbor_inn",
        obj("canalave_city_harbor_inn", "LOCALID_GYM_GUIDE"),
        DIR_NORTH,
        ["canalave_city_harbor_inn/scripts.s:12-42,53-75",
         "canalave_city_harbor_inn/events.json object_events LOCALID_GYM_GUIDE"],
        "Postgame gate: with ITEM_MEMBER_CARD in the Key Items pocket, "
        "VAR_DARKRAI_EVENT_STATE=2 and FLAG_TRAVELED_TO_NEWMOON_ISLAND arm "
        "the warp to Newmoon Island. DISTRIBUTION_EVENT_DARKRAI at line 27, "
        "the night clock and ITEM_LUNAR_WING (regular item) are not "
        "representable.",
        set_flags=[f("FLAG_TRAVELED_TO_NEWMOON_ISLAND"),
                   f("FLAG_HIDE_CANALAVE_CITY_HARBOR_INN_GYM_GUIDE")],
        work={w("VAR_DARKRAI_EVENT_STATE"): 2},
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED"),
                     f("FLAG_WOKE_UP_CANALAVE_CITY_SAILOR_ELDRITCH_HOUSE_LITTLE_BOY")],
        require_clear=[f("FLAG_CAUGHT_DARKRAI")],
        require_work={w("VAR_DARKRAI_EVENT_STATE"): 0},
        require_items=[it("ITEM_MEMBER_CARD")],
    ))

    scenes.append(scene(
        "pt-cresselia-fullmoon-forest",
        "Fullmoon Island Forest Cresselia roaming release",
        "legendary", "pt-postgame-national-dex", "fullmoon_island_forest",
        obj("fullmoon_island_forest", "LOCALID_CRESSELIA"),
        DIR_NORTH,
        ["fullmoon_island_forest/scripts.s:13-42",
         "fullmoon_island_forest/events.json object_events LOCALID_CRESSELIA"],
        "Forward transition from the post-Hall-of-Fame National Dex base: "
        "interacting with Cresselia sets FLAG_MET_CRESSELIA and "
        "FLAG_HIDE_FULLMOON_ISLAND_FOREST_CRESSELIA, clears "
        "FLAG_OBTAINED_FULLMOON_ISLAND_FOREST_LUNAR_WING so the Lunar Wing "
        "item object spawns, and sets VAR_ROAMING_CRESSELIA_STATE=1. The "
        "roaming encounter system and the Lunar Wing item itself are not "
        "modeled.",
        set_flags=[f("FLAG_MET_CRESSELIA"),
                   f("FLAG_HIDE_FULLMOON_ISLAND_FOREST_CRESSELIA")],
        clear_flags=[f("FLAG_OBTAINED_FULLMOON_ISLAND_FOREST_LUNAR_WING")],
        work={w("VAR_ROAMING_CRESSELIA_STATE"): 1},
        require_badges=255,
        require_national_dex=True,
        require_clear=[f("FLAG_MET_CRESSELIA"),
                       f("FLAG_HIDE_FULLMOON_ISLAND_FOREST_CRESSELIA")],
        require_set=[f("FLAG_OBTAINED_FULLMOON_ISLAND_FOREST_LUNAR_WING"),
                     f("FLAG_GAME_COMPLETED")],
        require_work={w("VAR_ROAMING_CRESSELIA_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-shaymin-flower-paradise",
        "Flower Paradise Shaymin encounter",
        "legendary", "pt-postgame-national-dex", "flower_paradise",
        obj("flower_paradise", "LOCALID_SHAYMIN"),
        DIR_NORTH,
        ["flower_paradise/scripts.s:12-26,38-54",
         "flower_paradise/events.json object_events LOCALID_SHAYMIN"],
        "Forward transition from the post-Hall-of-Fame National Dex base: "
        "first arrival "
        "sets FLAG_FIRST_ARRIVAL_FLOWER_PARADISE, and the encounter sets "
        "FLAG_CAUGHT_SHAYMIN. DISTRIBUTION_EVENT_SHAYMIN and the "
        "ITEM_OAKS_LETTER gift are not representable on this modeled base.",
        set_flags=[f("FLAG_FIRST_ARRIVAL_FLOWER_PARADISE"),
                   f("FLAG_CAUGHT_SHAYMIN"),
                   f("FLAG_HIDE_FLOWER_PARADISE_SHAYMIN")],
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_CAUGHT_SHAYMIN"),
                       f("FLAG_HIDE_FLOWER_PARADISE_SHAYMIN")],
    ))

    scenes.append(scene(
        "pt-arceus-hall-of-origin",
        "Hall of Origin Arceus encounter",
        "legendary", "pt-postgame-national-dex", "hall_of_origin",
        coord("hall_of_origin", "HallOfOrigin_CoordEvent_Arceus"),
        DIR_NORTH,
        ["hall_of_origin/scripts.s:12-22,37-59",
         "hall_of_origin/events.json coord_events[0]"],
        "Forward transition from the post-Hall-of-Fame National Dex base: "
        "the Arceus "
        "encounter sets FLAG_CAUGHT_ARCEUS, hides the object and sets "
        "VAR_ARCEUS_EVENT_STATE=1. DISTRIBUTION_EVENT_ARCEUS and the "
        "ITEM_AZURE_FLUTE distribution item are not representable on this "
        "modeled base.",
        set_flags=[f("FLAG_CAUGHT_ARCEUS"),
                   f("FLAG_HIDE_HALL_OF_ORIGIN_ARCEUS")],
        work={w("VAR_ARCEUS_EVENT_STATE"): 1, w("VAR_HALL_OF_ORIGIN_STATE"): 0},
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED")],
        require_clear=[f("FLAG_CAUGHT_ARCEUS"),
                       f("FLAG_HIDE_HALL_OF_ORIGIN_ARCEUS")],
        require_work={w("VAR_ARCEUS_EVENT_STATE"): 0},
    ))

    scenes.append(scene(
        "pt-sandgem-lab-oak",
        "Sandgem Lab Professor Oak and National Dex upgrade",
        "postgame", "pt-02", "sandgem_town_pokemon_research_lab",
        obj("sandgem_town_pokemon_research_lab", "LOCALID_PROF_OAK"),
        DIR_NORTH,
        ["sandgem_town_pokemon_research_lab/scripts.s:514-574",
         "sandgem_town_pokemon_research_lab/events.json object_events LOCALID_PROF_OAK"],
        "Postgame gate: Professor Oak appears in Sandgem Lab after game "
        "completion and the National Dex is enabled; clearing his hide flag "
        "arms the Poke Radar gift and Pal Park introduction. "
        "ITEM_POKE_RADAR is already in pt-02's Key Items pocket and "
        "SetNationalDexEnabled is a C-side operation, so neither is restaged.",
        clear_flags=[f("FLAG_HIDE_SANDGEM_TOWN_LAB_PROF_OAK")],
        require_badges=255,
        require_national_dex=True,
        require_set=[f("FLAG_GAME_COMPLETED"),
                     f("FLAG_HIDE_SANDGEM_TOWN_LAB_PROF_OAK")],
        require_items=[it("ITEM_POKE_RADAR")],
    ))

    return scenes


def validate(
    scenes: list[dict[str, Any]],
    states: dict[str, dict[str, Any]],
    repo: Path,
) -> None:
    """Check scene shape, decomp symbols, event coordinates and base gates."""
    items = symbols(repo, "items")
    item_names = {v: k for k, v in items.items()}
    ids: set[str] = set()
    for s in scenes:
        assert s["id"] not in ids, s["id"]
        ids.add(s["id"])
        assert s["base"] in states, s["id"]
        assert 1 <= s["map"] <= 592, s["id"]
        assert s["x"] >= 0 and s["y"] >= 0, s["id"]
        assert 0 <= s["direction"] <= 3, s["id"]
        assert s["sources"] and all(s["sources"]), s["id"]
        assert s["notes"] and "placeholder" not in s["notes"], s["id"]
        set_flags = set(s["set"])
        clear_flags = set(s["clear"])
        assert not set_flags & clear_flags, s["id"]
        checked = (
            set_flags | clear_flags | set(s.get("requireSet", []))
            | set(s.get("requireClear", []))
        )
        for flag_id in checked:
            assert 0 <= flag_id <= 2911, (s["id"], flag_id)
        for key in list(s["work"]) + list(s.get("requireWork", {})):
            assert 0 <= int(key) < 288, (s["id"], key)
        assert all(0 <= v <= 65535 for v in s["work"].values()), s["id"]
        gates = (
            len(set_flags) + len(clear_flags) + len(s["work"])
            + len(s.get("requireSet", [])) + len(s.get("requireClear", []))
            + len(s.get("requireWork", {}))
            + len(s.get("requireItems", [])) + len(s.get("grantItems", []))
        )
        assert gates > 0, s["id"]
        for field in ("requireItems", "grantItems", "removeItems"):
            for item_id in s.get(field, []):
                assert KEY_ITEM_FIRST <= item_id <= KEY_ITEM_LAST, (
                    s["id"], item_id, item_names.get(item_id),
                )

        base = states[s["base"]]
        flags = set(base["flags"])
        work = base["work"]
        if "requireBadges" in s:
            assert base["badges"] == s["requireBadges"], s["id"]
        assert all(f in flags for f in s.get("requireSet", [])), s["id"]
        assert all(f not in flags for f in s.get("requireClear", [])), s["id"]
        assert all(
            work[int(k)] == v for k, v in s.get("requireWork", {}).items()
        ), s["id"]
        if s.get("requireNationalDex"):
            assert base["game"] == "Pt" and base["dexUnlocks"][3] == 1, s["id"]
        assert all(
            i in base["keyItems"] for i in s.get("requireItems", [])
        ), s["id"]
        if "grantItems" in s:
            total = set(base["keyItems"]) | set(s["grantItems"])
            assert len(total) <= 50, s["id"]
            assert not set(s["grantItems"]) & set(base["keyItems"]), s["id"]
    assert len(ids) == len(scenes)


def main() -> None:
    """Regenerate the scene registry from the pinned decomp checkout."""
    if len(sys.argv) != 2:
        raise SystemExit("usage: platinum_scenes.py /path/to/pokeplatinum")
    repo = Path(sys.argv[1])
    rules = json.loads(BADGE_RULES.read_text())
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    if head != rules["source"]["commit"]:
        expected = rules["source"]["commit"]
        raise ValueError(f"Expected pokeplatinum {expected}, got {head}")

    derive_checkpoints(repo)
    states = load_states(repo)
    scenes = build_scenes(repo, states)
    validate(scenes, states, repo)
    (REGISTRY / "platinum-scenes.json").write_text(
        json.dumps(scenes, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{len(scenes)} Platinum scenes written")


if __name__ == "__main__":
    main()
