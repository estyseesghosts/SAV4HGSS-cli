"""Generate the scene registry (hgss-save.scenes/v1).

A scene is everything needed to put a save at one point of the story:

  base preset   a whole played milestone (registry/presets, tools/make_presets.py)
  badges        the badge set for that point; consequences come from
                registry/hgss-us.badge-rules.json (docs/archive/state-log.md F8/F13)
  ops           explicit flag/variable/item writes for the scene itself
  warp          a real warp event (WarpRegistry, docs/archive/state-log.md F5)

Machine data is not hand-typed where the decomp already has it:

  gym scenes       badge rule -> gym script -> zone_event file -> leader object
                   (sprite, tile, hide flag, script) -> map id and warp tile
  actor hide flags zone_event objects[].eventFlag; set = hidden
                   (scr_seq_0859_T22GYM0101.s:55 is the game's own ClearFlag)
  map ids/warps    registry/hgss-us.warp-spawns.json
  flag/item ids    registry/hgss-us.symbols.json

The registry is a plan, not a claim: `story scene apply` audits the result and
the runtime check (tools/scene_boot_check.py) boots every scene in melonDS and
asserts the live Location.

usage: make_scenes.py --out registry/hgss-us.scenes.json
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DECOMP = ROOT.parent / "pokeheartgold"
if not DECOMP.exists():
    # The project is also built from Kohjoh's checked-out upstream snapshot.
    DECOMP = ROOT.parent / "kohjoh" / "build" / "upstream"
ZONE = DECOMP / "files" / "fielddata" / "eventdata" / "zone_event"

GAME = "HG"

# Gym leaders in badge order (BADGE_ZEPHYR..BADGE_EARTH, registry/hgss-us.badge-rules.json).
# The map is the room that holds the leader object. The badge script in the rules file is the
# script that gives the badge, which for Clair is the Dragons Den test, not the gym arena, so the
# arena is named here and the leader object is still resolved from the zone-event JSON.
LEADERS = ["Falkner", "Bugsy", "Whitney", "Morty", "Chuck", "Jasmine", "Pryce", "Clair",
           "Brock", "Misty", "Lt. Surge", "Erika", "Janine", "Sabrina", "Blaine", "Blue"]
GYM_MAPS = ["MAP_VIOLET_GYM", "MAP_AZALEA_GYM", "MAP_GOLDENROD_GYM", "MAP_ECRUTEAK_GYM",
            "MAP_CIANWOOD_GYM", "MAP_OLIVINE_GYM", "MAP_MAHOGANY_GYM_LEADER_ROOM",
            "MAP_BLACKTHORN_GYM", "MAP_PEWTER_GYM", "MAP_CERULEAN_GYM", "MAP_VERMILION_GYM",
            "MAP_CELADON_GYM", "MAP_FUCHSIA_GYM", "MAP_SAFFRON_GYM",
            "MAP_SEAFOAM_ISLANDS_CINNABAR_GYM", "MAP_VIRIDIAN_GYM"]

# Ecruteak is the one gym whose "before" state is not simply the previous badge save. The
# Burned Tower event is mandatory between the Plain and Fog badges, and while VAR_UNK_4079
# is 0 the gym header runs the old man's ejection script
# (scr_seq_0695_T27GYM0101_hdr.s:13 -> _EV_scr_seq_T27GYM0101_004; 0922_T27GYM0101.s:71
# sets 1). The real 4-badge save is the first one holding the post-tower value 2, so the
# before scene is composed from it with the Fog badge and Morty's rewards taken back out.
GYM_BEFORE_OVERRIDES = {
    3: {
        "base": "hg-04-fog",
        "ops": [
            {"op": "flag.set", "id": 166, "value": False},                 # FLAG_GOT_TM30_FROM_MORTY
            {"op": "inventory.quantity.set", "item": 357, "quantity": 0},  # TM30
        ],
        "sources": [
            "scr_seq_0695_T27GYM0101_hdr.s:13 (VAR_UNK_4079 == 0 runs the ejection)",
            "scr_seq_0920_T27.s:65,120 (the city/rival scenes set 0 and 4)",
            "scr_seq_0024_D18R0102.s:133 (the Burned Tower completion sets 2)",
            "registry/presets/hg-04-fog.json holds VAR_UNK_4079=2",
            "registry/hgss-us.badge-rules.json badge 3 FOG effects",
        ],
    },
}

# Static legendary battles: (id, title, game, map symbol, sprite prefix, hide flag,
# base preset, Kanto badge mask, extra ops, sources).
#
# game and Kanto mask are data, not taste:
#   * include/config.h:9-10   VERSION_HEARTGOLD 7, VERSION_SOULSILVER 8
#   * scr_seq_0133_D52R0101.s:20-26  Groudon's room hides him when version == 7 (HG)
#   * scr_seq_0134_D52R0102.s:20-26  Kyogre's room hides him when version != 7 (SS)
#   * scr_seq_0750_T03.s:238-245      Pewter shows Latios on version 7, Latias otherwise
#   * scr_seq_0825_T10R0701.s:142-145 the post-League script clears Zapdos only with BADGE_EARTH,
#                                     so the 16-badge state is where the game produces that actor
# The Kanto mask 255 composes the remaining badges with consequences (F8/F13); the base is the
# real 8-Johto + 4-Kanto save (hg-kanto-4) or the real 16-badge SS save (ss-kanto-8).
LEGENDARIES = [
    ("lugia", "Lugia, Whirl Islands B3F", "HG", "MAP_WHIRL_ISLANDS_B3F_LUGIA_CAVE",
     "SPRITE_LUG_OBJ01", "FLAG_HIDE_WHIRL_ISLAND_LUGIA", "hg-08-rising", 0,
     [("flag", "FLAG_CAUGHT_LUGIA", False)],
     ["files/fielddata/script/scr_seq/scr_seq_0104_D40R0107.s:112 (capture sets FLAG_CAUGHT_LUGIA)",
      "scr_seq_0104_D40R0107.s:38 (GoToIfSet FLAG_HIDE_WHIRL_ISLAND_LUGIA = actor hidden)",
      "fixtures/event-prereqs.json lugia-whirl-islands"]),
    ("ho-oh", "Ho-Oh, Bell Tower roof", "HG", "MAP_BELL_TOWER_ROOF",
     "SPRITE_HOU_OBJ01", "FLAG_HIDE_BELL_TOWER_HO_OH", "hg-08-rising", 0,
     [("flag", "FLAG_CAUGHT_HO_OH", False)],
     ["zone_event 311_D17R0110.json objects[5] (SPRITE_HOU_OBJ01 at 15,16)",
      "scr_seq_0021_D17R0110.s:21 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "fixtures/event-prereqs.json ho-oh-bell-tower"]),
    ("articuno", "Articuno, Seafoam Islands B4F", "HG", "MAP_SEAFOAM_ISLANDS_B4F",
     "SPRITE_FOLLOWER_MON_STATIC_ARTICUNO", "FLAG_HIDE_SEAFOAM_ISLAND_ARTICUNO",
     "hg-kanto-4", 255, [("flag", "FLAG_CAUGHT_ARTICUNO", False)],
     ["zone_event 411_D11R0105.json (static Articuno object)",
      "scr_seq_0014_D11R0105.s:12 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "scr_seq_0825_T10R0701.s:138 (the post-League script clears this flag)",
      "fixtures/event-prereqs.json kanto-arc"]),
    ("zapdos", "Zapdos, Route 10", "HG", "MAP_ROUTE_10",
     "SPRITE_FOLLOWER_MON_STATIC_ZAPDOS", "FLAG_HIDE_ROUTE_10_ZAPDOS",
     "hg-kanto-4", 255, [("flag", "FLAG_CAUGHT_ZAPDOS", False),
                         ("flag", "FLAG_RESTORED_POWER", True)],
     ["zone_event 015_R10.json (static Zapdos object)",
      "scr_seq_0825_T10R0701.s:142-145 (the post-League script clears this flag only with BADGE_EARTH)",
      "fixtures/event-prereqs.json kanto-arc"]),
    ("moltres", "Moltres, Mt. Silver cave", "HG", "MAP_MOUNT_SILVER_CAVE_MOLTRES_CHAMBER",
     "SPRITE_FOLLOWER_MON_STATIC_MOLTRES", "FLAG_HIDE_MT_SILVER_CAVE_MOLTRES",
     "hg-kanto-4", 255, [("flag", "FLAG_CAUGHT_MOLTRES", False)],
     ["zone_event 416_D41R0105.json (static Moltres object)",
      "scr_seq_0106_D41R0105.s:12 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "fixtures/event-prereqs.json kanto-arc"]),
    ("mewtwo", "Mewtwo, Cerulean Cave B1F", "HG", "MAP_CERULEAN_CAVE_B1F",
     "SPRITE_FOLLOWER_MON_STATIC_MEWTWO", "FLAG_HIDE_CERULEAN_CAVE_MEWTWO",
     "hg-kanto-4", 255, [("flag", "FLAG_CAUGHT_MEWTWO", False)],
     ["zone_event 406_D03R0103.json (static Mewtwo object at 56,24)",
      "scr_seq_0011_D03R0103.s:12 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "scr_seq_0825_T10R0701.s:134 (the post-League script clears this flag)",
      "fixtures/event-prereqs.json kanto-arc (FLAG_CAUGHT_MEWTWO at 16 badges)"]),
    ("suicune", "Suicune, Route 25", "HG", "MAP_ROUTE_25",
     "SPRITE_FOLLOWER_MON_STATIC_SUICUNE", "FLAG_HIDE_ROUTE_25_SUICUNE",
     "hg-kanto-4", 255, [("flag", "FLAG_CAUGHT_SUICUNE", False)],
     ["zone_event 026_R25.json (static Suicune object at 1421,37; Eusine scene scr_seq_R25_005/006)",
      "scr_seq_0216_R25.s:88-92 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "scr_seq_0825_T10R0701.s:161-164 (cleared when VAR_SCENE_ROUTE_25 == 3)",
      "fixtures/event-prereqs.json kanto-arc (FLAG_CAUGHT_SUICUNE at 16 badges)"]),
    ("kyogre", "Kyogre, Embedded Tower", "HG", "MAP_EMBEDDED_TOWER_KYOGRE_ROOM",
     "SPRITE_FOLLOWER_MON_STATIC_KYOGRE", "FLAG_HIDE_EMBEDDED_TOWER_KYOGRE",
     "hg-kanto-4", 255,
     [("flag", "FLAG_CAUGHT_KYOGRE", False), ("item", "ITEM_BLUE_ORB", 1),
      ("var", "VAR_SCENE_EMBEDDED_TOWER", 0)],
     ["zone_event 477_D52R0102.json (static Kyogre object at 16,11)",
      "scr_seq_0134_D52R0102.s:20-26 (version 7/HG runs the orb check; SS hides the actor)",
      "scr_seq_0134_D52R0102.s:35-38 (HasItem ITEM_BLUE_ORB gates ClearFlag)",
      "fixtures/event-prereqs.json kyogre-embedded-tower"]),
    ("groudon", "Groudon, Embedded Tower", "SS", "MAP_EMBEDDED_TOWER_GROUDON_ROOM",
     "SPRITE_FOLLOWER_MON_STATIC_GROUDON", "FLAG_HIDE_EMBEDDED_TOWER_GROUDON",
     "ss-kanto-8", 255,
     [("flag", "FLAG_CAUGHT_GROUDON", False), ("item", "ITEM_RED_ORB", 1),
      ("var", "VAR_SCENE_EMBEDDED_TOWER", 0)],
     ["zone_event 476_D52R0101.json (static Groudon object at 16,11)",
      "scr_seq_0133_D52R0101.s:20-26 (version 7/HG sets the hide flag; SS runs the orb check)",
      "scr_seq_0133_D52R0101.s:35-38 (HasItem ITEM_RED_ORB gates ClearFlag)",
      "fixtures/event-prereqs.json kyogre-embedded-tower"]),
    ("rayquaza", "Rayquaza, Embedded Tower", "HG", "MAP_EMBEDDED_TOWER_RAYQUAZA_ROOM",
     "SPRITE_FOLLOWER_MON_STATIC_RAYQUAZA", "FLAG_HIDE_EMBEDDED_TOWER_RAYQUAZA",
     "hg-kanto-4", 255,
     [("flag", "FLAG_CAUGHT_RAYQUAZA", False), ("item", "ITEM_JADE_ORB", 1),
      ("var", "VAR_SCENE_EMBEDDED_TOWER", 0)],
     ["zone_event 478_D52R0103.json (static Rayquaza object at 16,11)",
      "scr_seq_0135_D52R0103.s:16-25 (OnTransition clears the hide flag while VAR_SCENE_EMBEDDED_TOWER < 7)",
      "fixtures/event-prereqs.json kyogre-embedded-tower"]),
    # The talk script refuses to run unless ScrCmd_546(0) is nonzero, which compares VAR_UNK_4043
    # against _020FE4A4[0] = 0x06F2 (scr_seq_0750_T03.s:360-362; src/sys_vars.c:10-13,117-121).
    # The only writer is the Enigma Stone mystery gift (src/scrcmd_mystery_gift.c:347-348), so the
    # stone alone is not enough: the var has to carry the value the gift writes.
    ("latios", "Latios, Pewter City (Enigma Stone)", "HG", "MAP_PEWTER",
     "SPRITE_FOLLOWER_MON_STATIC_LATIOS", "FLAG_HIDE_PEWTER_CITY_LATIOS",
     "hg-kanto-4", 60,
     [("item", "ITEM_ENIGMA_STONE", 1), ("var", "VAR_UNK_4083", 3), ("var", "VAR_UNK_4043", 0x06F2)],
     ["zone_event 048_T03.json (static Latios object at 1039,83)",
      "scr_seq_0750_T03.s:238-245 (version 7/HG clears the Latios hide flag)",
      "scr_seq_0750_T03.s:356-379 (the battle species is chosen by version)",
      "scr_seq_0750_T03.s:360-362 (ScrCmd_546 gate returns to _0649 without a battle)",
      "src/sys_vars.c:10-13,117-121 (the gate is VAR_UNK_4043 == 0x06F2)",
      "src/scrcmd_mystery_gift.c:347-348 (the Enigma Stone gift is what writes VAR_UNK_4043)",
      "scr_seq_0750_T03.s:226-232 (the Pewter transition only shows the actor for VAR_UNK_4083 2..4)",
      "fixtures/event-prereqs.json enigma-stone-pewter"]),
    ("latias", "Latias, Pewter City (Enigma Stone)", "SS", "MAP_PEWTER",
     "SPRITE_FOLLOWER_MON_STATIC_LATIAS", "FLAG_HIDE_PEWTER_CITY_LATIAS",
     "ss-kanto-8", 255,
     [("item", "ITEM_ENIGMA_STONE", 1), ("var", "VAR_UNK_4083", 3), ("var", "VAR_UNK_4043", 0x06F2)],
     ["zone_event 048_T03.json (static Latias object at 1039,83)",
      "scr_seq_0750_T03.s:238-245 (version 8/SS clears the Latias hide flag)",
      "scr_seq_0750_T03.s:356-379 (the battle species is chosen by version)",
      "scr_seq_0750_T03.s:360-362 (ScrCmd_546 gate returns to _0649 without a battle)",
      "src/sys_vars.c:10-13,117-121 (the gate is VAR_UNK_4043 == 0x06F2)",
      "src/scrcmd_mystery_gift.c:347-348 (the Enigma Stone gift is what writes VAR_UNK_4043)",
      "scr_seq_0750_T03.s:226-232 (the Pewter transition only shows the actor for VAR_UNK_4083 2..4)",
      "fixtures/event-prereqs.json enigma-stone-pewter"]),
    # SS share the story core with HG but swap the bell/legendary order and level:
    #   scr_seq_0928_T27R0501.s:807-816  SS Kimono sequence gives ITEM_TIDAL_BELL and sets FLAG_UNK_104
    #   scr_seq_0104_D40R0107.s:75-82    SS Lugia is level 45 (HG 70)
    #   scr_seq_0825_T10R0701.s:52,119   the first Hall of Fame clears FLAG_HIDE_BELL_TOWER_HO_OH
    #                                    when FLAG_CAUGHT_HO_OH is unset, so SS Ho-Oh is postgame
    #   scr_seq_0021_D17R0110.s:63-73    SS Ho-Oh is level 70 (HG 45)
    ("lugia-ss", "Lugia, Whirl Islands B3F (SoulSilver)", "SS",
     "MAP_WHIRL_ISLANDS_B3F_LUGIA_CAVE", "SPRITE_LUG_OBJ01",
     "FLAG_HIDE_WHIRL_ISLAND_LUGIA", "ss-07-badges", 0,
     [("flag", "FLAG_CAUGHT_LUGIA", False),
      ("flag", "FLAG_UNK_104", True), ("flag", "FLAG_UNK_10B", True),
      ("var", "VAR_UNK_410C", 6), ("var", "VAR_UNK_40FA", 2),
      ("item", "ITEM_TIDAL_BELL", 1)],
     ["zone_event 230_D40R0107.json (SPRITE_LUG_OBJ01 and VAR_UNK_40FA == 1 coord at 16,36)",
      "scr_seq_0104_D40R0107.s:75-82 (version 8/SS sets level 45 for Lugia)",
      "scr_seq_0104_D40R0107.s:404,445-446 (the summon cutscene clears the hide flag, sets FLAG_UNK_10B and VAR_UNK_40FA = 2)",
      "scr_seq_0928_T27R0501.s:807-816 (version 8/SS Kimono sequence gives ITEM_TIDAL_BELL and sets FLAG_UNK_104)",
      "scr_seq_0928_T27R0501.s:863-867 (the end sets VAR_UNK_410C = 6 and VAR_UNK_40FA = 1)",
      "registry/presets/ss-07-badges.json (7 badges, FLAG_CAUGHT_LUGIA clear, VAR_UNK_40FA = 0)"]),
    ("ho-oh-ss", "Ho-Oh, Bell Tower roof (SoulSilver)", "SS", "MAP_BELL_TOWER_ROOF",
     "SPRITE_HOU_OBJ01", "FLAG_HIDE_BELL_TOWER_HO_OH", "ss-champion", 0,
     [("flag", "FLAG_CAUGHT_HO_OH", False)],
     ["zone_event 311_D17R0110.json objects[5] (SPRITE_HOU_OBJ01 at 15,16)",
      "scr_seq_0825_T10R0701.s:52,119 (the first Hall of Fame clears FLAG_HIDE_BELL_TOWER_HO_OH while FLAG_CAUGHT_HO_OH is unset)",
      "scr_seq_0021_D17R0110.s:17-25,63-73 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON; version 8/SS sets level 70)",
      "registry/presets/ss-champion.json (FLAG_GAME_CLEAR set, FLAG_HIDE_BELL_TOWER_HO_OH clear, FLAG_CAUGHT_HO_OH clear)"]),
    ("rayquaza-ss", "Rayquaza, Embedded Tower (SoulSilver)", "SS",
     "MAP_EMBEDDED_TOWER_RAYQUAZA_ROOM", "SPRITE_FOLLOWER_MON_STATIC_RAYQUAZA",
     "FLAG_HIDE_EMBEDDED_TOWER_RAYQUAZA", "ss-kanto-8", 255,
     [("flag", "FLAG_CAUGHT_RAYQUAZA", False), ("item", "ITEM_JADE_ORB", 1),
      ("var", "VAR_SCENE_EMBEDDED_TOWER", 0)],
     ["zone_event 478_D52R0103.json (static Rayquaza object at 16,11)",
      "scr_seq_0135_D52R0103.s:16-25 (OnTransition clears the hide flag while VAR_SCENE_EMBEDDED_TOWER < 7)",
      "scr_seq_0740_T01R0301.s:346 (Oak gives ITEM_JADE_ORB in the postgame lab)",
      "registry/presets/ss-kanto-8.json (16 badges, FLAG_CAUGHT_RAYQUAZA clear)"]),
]
# Not shipped as a scene: the Silph Co. Rotom room
# (scr_seq_0838_T11R0702.s:17-34) sets all five appliance hide flags on every transition and
# then clears only the forms the player owns (GetOwnedRotomForms). The actor cannot be produced
# by flags alone, and Rotom is not a legendary encounter.

# The Mt. Silver / Red unlock is a chain of writes, not one flag. Each entry below is a write the
# game itself performs on the way to it:
#   scr_seq_0743_T02GYM0101.s:65   beating Blue sets VAR_UNK_4096 = 1
#   scr_seq_0514_T02_hdr.s:13      Viridian's header runs scr_seq_T02_011 while that var is 1
#   scr_seq_0741_T02.s:42-44       that script sets FLAG_UNLOCKED_WEST_KANTO and VAR_UNK_4121 = 1
#   scr_seq_0741_T02.s:48-51       then sets VAR_UNK_4096 = 2 after Oak's phone call
#   scr_seq_0740_T01R0301.s:95-96  Oak's lab branch requires VAR_UNK_4096 == 2
#   scr_seq_0740_T01R0301.s:198-208 gives ITEM_HM08, sets VAR_UNK_4110 = 2,
#                                  FLAG_UNLOCKED_MT_SILVER and FLAG_GOT_HM08
# The Route 22 state read by the guards matches those pieces:
#   scr_seq_0213_R22R0101.s:19-23  the policemen step aside only for the two flags
#   zone_event 270_R22R0101.json   coord scripts run while VAR_UNK_4121 == 0 (west path, 14,8)
#                                  and while VAR_UNK_4110 == 1 (north gate, 8,8)
MT_SILVER_UNLOCK_EXTRAS = [
    ("flag", "FLAG_UNLOCKED_MT_SILVER", True),
    ("flag", "FLAG_UNLOCKED_WEST_KANTO", True),
    ("flag", "FLAG_GOT_HM08", True),
    ("var", "VAR_UNK_4096", 2),
    ("var", "VAR_UNK_4110", 2),
    ("var", "VAR_UNK_4121", 1),
    ("item", "ITEM_HM08", 1),
]
MT_SILVER_UNLOCK_SOURCES = [
    "scr_seq_0743_T02GYM0101.s:65 (Blue's defeat sets VAR_UNK_4096 = 1)",
    "scr_seq_0514_T02_hdr.s:13 (Viridian header runs scr_seq_T02_011 while VAR_UNK_4096 == 1)",
    "scr_seq_0741_T02.s:42-44 (FLAG_UNLOCKED_WEST_KANTO, VAR_UNK_4121 = 1)",
    "scr_seq_0741_T02.s:48-51 (Oak's call, VAR_UNK_4096 = 2)",
    "scr_seq_0740_T01R0301.s:95-96,198-208 (Oak gives HM08; VAR_UNK_4110 = 2, FLAG_UNLOCKED_MT_SILVER, FLAG_GOT_HM08)",
    "scr_seq_0213_R22R0101.s:19-23,388 (the Route 22 policemen read both unlock flags)",
    "zone_event 270_R22R0101.json coords (VAR_UNK_4121 == 0 west path, VAR_UNK_4110 == 1 north gate)",
]

# Milestone scenes whose value is the state and the spawn, not a forced cutscene: base preset + warp.
# extra = list of ("flag", NAME, value) / ("var", NAME, value) / ("item", NAME, qty).
MILESTONES = [
    ("event-dragons-den-shrine", "Dragons Den shrine (Dratini gift)", "hg-08-rising",
     "MAP_DRAGONS_DEN_SHRINE", [], ["zone_event 259_D44R0103.json (shrine objects)",
                                    "census: Pre-Dratini.sav stands at this shrine at 8 badges"]),
    ("event-dragons-den-test", "Dragons Den (Clair's test)", "hg-08-rising",
     "MAP_DRAGONS_DEN", [], ["zone_event 239_D44R0102.json"]),
    ("event-hall-of-fame", "Hall of Fame (champion)", "hg-champion",
     "MAP_POKEMON_LEAGUE_HALL_OF_FAME", [], ["census: Pokemon_HeartGoldposE4 save is on map 306"]),
    ("event-burned-tower", "Burned Tower B1F (the beasts flee)", "hg-03-plain",
     "MAP_BURNED_TOWER_B1F", [], ["fixtures/event-prereqs.json burned-tower-dogs-flee"]),
    ("event-sprout-tower", "Sprout Tower 3F (Elder Li battle)", "hg-00-cherrygrove",
     "MAP_SPROUT_TOWER_3F", [("flag", "FLAG_UNK_076", False)],
     ["zone_event 151_D15R0103.json object SPRITE_CHOUROU at (12,9) with FLAG_NOTHING",
      "scr_seq_0018_D15R0103.s:111-118 (Elder Li's talk script and TRAINER_ELDER_LI)",
      "scr_seq_0018_D15R0103.s:124 (the win sets FLAG_UNK_076, which the battle branch tests)"]),
    ("event-slowpoke-well", "Slowpoke Well B2F", "hg-01-zephyr",
     "MAP_SLOWPOKE_WELL_B2F", [], ["zone_event 174_D26R0103.json"]),
    # Renamed from event-victory-road-rival: the id differed from event-rival-victory-road
    # (map 179, Victory Road 3F) only in word order while naming a different map and battle.
    ("event-league-gate-rival", "Indigo Plateau entrance (rival battle)", "hg-e4-gate",
     "MAP_POKEMON_LEAGUE_ENTRANCE", [("var", "VAR_UNK_40FC", 2)],
     ["zone_event 271_T10R0101.json object SPRITE_GSRIVEL at (10,24) FLAG_HIDE_INDIGO_PLATEAU_RIVAL; "
      "coord (10,14) 3x1 runs the battle while VAR_UNK_4119 == 1",
      "scr_seq_0819_T10R0101.s:31-33 (_005 ends unless VAR_UNK_40FC > 1 and FLAG_UNK_AA9 is clear)",
      "scr_seq_0111_D44R0102.s:465 (the Dragons Den departure sets VAR_UNK_40FC = 2, the only writer of 2)",
      "scr_seq_0819_T10R0101.s:34-47 (every map entry re-derives VAR_UNK_4119 from GetWeekday: 1 or 3 only)",
      "scr_seq_0819_T10R0101.s:100-110 (TRAINER_RIVAL_SILVER_20/21/19 by starter id)",
      "scr_seq_0819_T10R0101.s:121-122 (the win zeroes VAR_UNK_4119 and sets FLAG_UNK_AA9)",
      "runtime: the battle starts on the trigger tile and is won from this state "
      "(docs/archive/runtime-results.md)"]),
    ("event-starter", "New Bark Town, Elm's lab (starter)", "hg-00-cherrygrove",
     "MAP_NEW_BARK_ELMS_LAB_1F", [], ["zone_event for MAP_NEW_BARK_ELMS_LAB_1F"]),
    ("event-mr-pokemon", "Route 30, Mr. Pokemon's house", "hg-00-cherrygrove",
     "MAP_ROUTE_30_MR_POKEMON_HOUSE", [], ["zone_event 052_T30R0201.json"]),
    ("event-cherrygrove-rival", "Cherrygrove City (first rival battle)", "hg-00-cherrygrove",
     "MAP_CHERRYGROVE", [], ["census: the 0-badge donor save stands here"]),
    ("event-ilex-forest", "Ilex Forest (Farfetch'd and Cut)", "hg-02-hive",
     "MAP_ILEX_FOREST", [], ["zone_event 114_D36R0101.json"]),
    ("event-sudowoodo", "Route 36 (Sudowoodo)", "hg-03-plain",
     "MAP_ROUTE_36", [], ["zone_event 100_R36.json"]),
    ("event-kimono-dance", "Ecruteak Dance Theater (Kimono Girls)", "hg-08-rising",
     "MAP_ECRUTEAK_DANCE_THEATER", [], ["zone_event for MAP_ECRUTEAK_DANCE_THEATER"]),
    ("event-rocket-hq", "Team Rocket HQ B1F (Mahogany)", "hg-06-mineral",
     "MAP_TEAM_ROCKET_HEADQUARTERS_B1F", [], ["zone_event 148_D35R0101.json"]),
    ("event-lake-of-rage", "Lake of Rage (red Gyarados)", "hg-06-mineral",
     "MAP_LAKE_OF_RAGE", [("flag", "FLAG_HIDE_LAKE_OF_RAGE_RED_GYARADOS", False),
                          ("flag", "FLAG_CAUGHT_RED_GYARADOS", False)],
     ["zone_event 085_T29.json object SPRITE_RGYARADOSU at 525,71",
      "scr_seq_0938_T29.s:135 (the scene's own hide-flag write)"]),
    ("event-radio-tower", "Goldenrod Radio Tower 1F (takeover)", "hg-06-mineral",
     "MAP_GOLDENROD_RADIO_TOWER_1F", [], ["docs/archive/state-log.md F10/F11 (header script starts the takeover on load)"]),
    ("event-ice-path", "Ice Path 1F", "hg-07-glacier",
     "MAP_ICE_PATH_1F", [], ["zone_event 117_D39R0101.json"]),
    ("event-olivine-lighthouse", "Olivine Lighthouse light room", "hg-05-storm",
     "MAP_OLIVINE_LIGHTHOUSE_LIGHT_ROOM", [], ["docs/archive/state-log.md F8 (VAR_SCENE_LIGHTHOUSE_JASMINE gates this room)"]),
    ("event-mt-silver", "Route 28 (the road to Mt. Silver)", "hg-kanto-4",
     "MAP_ROUTE_28", MT_SILVER_UNLOCK_EXTRAS,
     ["fixtures/event-prereqs.json kanto-arc (FLAG_UNLOCKED_MT_SILVER at 16 badges)"] + MT_SILVER_UNLOCK_SOURCES),
]

# Milestones whose generic "state + spawn" note would hide a real condition. Keep the note next to
# the entry it belongs to so a reader of the registry sees the same caveat the source shows.
MILESTONE_NOTES = {
    "event-league-gate-rival":
        "State + spawn. VAR_UNK_40FC = 2 is the Dragons Den state and FLAG_UNK_AA9 stays clear; "
        "with either one wrong, scr_seq_T10R0101_005 exits before it can arm the trigger. On every "
        "map entry that script re-derives VAR_UNK_4119 from GetWeekday and arms the coord only when "
        "the weekday is 1 or 3 (scr_seq_0819_T10R0101.s:34-47, GetWeekday in src/scrcmd_c.c:3553), "
        "so a hand-written VAR_UNK_4119 does not survive the load. Spawn is warp 0 of the same map, "
        "eleven tiles south of the (10..12,14) trigger row.",
}

# The Route 28 unlock chain is written only after Blue's eighth Kanto badge.
# This scene starts from a played four-badge save and composes the rest of the
# badge consequences before applying the source-backed chain.
MILESTONE_BADGE_OVERRIDES = {"event-mt-silver": (255, 255)}


# Rival and executive battles that are not gyms: each is a real map plus the gate the map's own
# script reads. The gate is a variable or a hide flag, never an invented one:
#   Burned Tower   005_D18R0101.json coord (22,19) runs scr_seq_D18R0101_003 while VAR_UNK_40A6 == 0;
#                  the rival object is (23,14) FLAG_HIDE_BURNED_TOWER_1F_RIVAL and the win sets
#                  that flag plus VAR_UNK_40A6 = 1 (scr_seq_0023_D18R0101.s:53-56).
#   Azalea         071_T23.json coord (395,462) 1x5 runs scr_seq_T23_002 while VAR_UNK_4075 == 1;
#                  the win sets VAR_UNK_4075 = 2 (scr_seq_0866_T23.s:125).
#   Goldenrod Tunnel
#                  194_D37R0104.json coord (19,5) runs scr_seq_D37R0104_004 while VAR_UNK_40A0 == 0;
#                  the win sets VAR_UNK_40A0 = 1 (scr_seq_0096_D37R0104.s:444). The battle is
#                  during the Rocket disguise, which is VAR_SCENE_ROCKET_TAKEOVER = 3
#                  (scr_seq_0094_D37R0102.s:695).
#   Victory Road   172_D43R0103.json coord (37,21) 3x1 runs scr_seq_D43R0103_000 while
#                  VAR_UNK_40C5 == 0; that cutscene clears FLAG_HIDE_VICTORY_ROAD_RIVAL itself
#                  (:21) and the win sets VAR_UNK_40C5 = 1 (:90).
#   Mt. Moon       104_D02R0101.json header frame table runs scr_seq_D02R0101_000 while
#                  VAR_UNK_40F5 == 0; the rival object is (10,4) FLAG_UNK_25C and the win sets
#                  that flag plus VAR_UNK_40F5 = 1 (scr_seq_0007_D02R0101.s:52-55).
#   Radio Tower 5F 182_D23R0105.json: the disguised director SPRITE_GSGENTLEMAN (5,13) and
#                  SPRITE_RKANBUM2 share script _002; the talk branch requires
#                  VAR_SCENE_ROCKET_TAKEOVER == 4 (scr_seq_0033_D23R0105.s:30-39) and the reveal
#                  battle is :100-135. Var 4 is written by the tower-entrance rival
#                  (scr_seq_0029_D23R0101.s:457).
#   Observation deck
#                  183_D23R0106.json SPRITE_RKANBUM (8,3) FLAG_HIDE_ROCKET_TAKEOVER_1; the map's
#                  transition sets both takeover flags and clears them only at
#                  VAR_SCENE_ROCKET_TAKEOVER == 4 (scr_seq_0034_D23R0106.s:11-20).
#   Rocket HQ B3F  235_D35R0104.json coord (23,12) 2x1 runs scr_seq_D35R0104_003 while
#                  VAR_UNK_40AC == 3; the cutscene reveals Petrel and battles at
#                  scr_seq_0091_D35R0104.s:285. 0 calls Lance (:63), 2 is the post-grunt state
#                  (:23), 3 is the door checkpoint (:198).
#   Dance Theater  083_T27R0501.json: the frame table runs scr_seq_T27R0501_016 at
#                  VAR_UNK_410C == 4 (scr_seq_0701_T27R0501_hdr.s:12-14); that cutscene is the
#                  five Kimono Girl battles (scr_seq_0928_T27R0501.s:749-797) and hides them at
#                  the end (:862). 4 is set by the city script (scr_seq_0920_T27.s:121).
STORY_BATTLES = [
    {
        "id": "event-rival-burned-tower",
        "title": "Burned Tower 1F (rival battle)",
        "base": "hg-03-plain", "map": "MAP_BURNED_TOWER_1F", "warp": 1,
        "ops": [("flag", "FLAG_HIDE_BURNED_TOWER_1F_RIVAL", False),
                ("var", "VAR_UNK_40A6", 0)],
        "actor": ("SPRITE_GSRIVEL", 23, 14, "FLAG_HIDE_BURNED_TOWER_1F_RIVAL"),
        "sources": [
            "scr_seq_0023_D18R0101.s:13-35 (SILVER_8/11/4 by starter choice)",
            "scr_seq_0023_D18R0101.s:53-56 (the win hides the rival, sets FLAG_HIDE_BURNED_TOWER_1F_RIVAL and VAR_UNK_40A6)",
            "005_D18R0101.json objects SPRITE_GSRIVEL at (23,14); coord (22,19) while VAR_UNK_40A6 == 0",
            "scr_seq_0284_D18R0101_hdr.s has no init entries (the object state is the flag alone)",
        ],
        "note": "Warp 1 is the arrival from B1F, three tiles north of the coord that starts the battle.",
    },
    {
        "id": "event-rival-azalea",
        "title": "Azalea Town (rival battle)",
        "base": "hg-02-hive", "map": "MAP_AZALEA", "warp": 0,
        "ops": [("var", "VAR_UNK_4075", 1)],
        "actor": ("SPRITE_GSRIVEL", 384, 448, None),
        "sources": [
            "scr_seq_0866_T23.s:54-116 (cutscene and SILVER_7/10/SILVER)",
            "scr_seq_0866_T23.s:125 (the win sets VAR_UNK_4075 = 2)",
            "scr_seq_0060_D26R0102.s:88 (Slowpoke Well sets VAR_UNK_4075 = 1, the armed state)",
            "071_T23.json objects SPRITE_GSRIVEL at (384,448) with FLAG_NOTHING; coord (395,462) 1x5 while VAR_UNK_4075 == 1",
            "scr_seq_0639_T23_hdr.s:10 (OnTransition scr_seq_T23_004 only clears the civilian flags)",
        ],
        "note": "The rival object is always present; the coord column east of the warp tile starts the battle.",
    },
    {
        "id": "event-rival-goldenrod-tunnel",
        "title": "Goldenrod Tunnel B2F (rival battle)",
        "base": "hg-06-mineral", "map": "MAP_GOLDENROD_TUNNEL_B2F", "warp": 0,
        "ops": [("var", "VAR_UNK_40A0", 0), ("var", "VAR_SCENE_ROCKET_TAKEOVER", 3)],
        "actor": ("SPRITE_GSRIVEL", 29, 29, None),
        "sources": [
            "scr_seq_0096_D37R0104.s:405-435 (SILVER_18/12/17)",
            "scr_seq_0096_D37R0104.s:444 (the win sets VAR_UNK_40A0 = 1)",
            "194_D37R0104.json objects SPRITE_GSRIVEL at (29,29) with FLAG_NOTHING; coord (19,5) while VAR_UNK_40A0 == 0",
            "scr_seq_0094_D37R0102.s:695 (the Rocket disguise sets VAR_SCENE_ROCKET_TAKEOVER = 3)",
        ],
        "note": "The battle is during the Rocket disguise; the tunnel itself has no badge or story guard.",
    },
    {
        "id": "event-rival-victory-road",
        "title": "Victory Road 3F (rival battle)",
        "base": "hg-08-rising", "map": "MAP_VICTORY_ROAD_3F", "warp": 0,
        "ops": [("var", "VAR_UNK_40C5", 0)],
        "actor": None,
        "sources": [
            "scr_seq_0110_D43R0103.s:16-63 (cutscene and SILVER_9/13/5)",
            "scr_seq_0110_D43R0103.s:21 (the cutscene clears FLAG_HIDE_VICTORY_ROAD_RIVAL)",
            "scr_seq_0110_D43R0103.s:90 (the win sets VAR_UNK_40C5 = 1)",
            "172_D43R0103.json objects SPRITE_GSRIVEL at (33,29) FLAG_HIDE_VICTORY_ROAD_RIVAL; coord (37,21) 3x1 while VAR_UNK_40C5 == 0",
            "registry/hgss-us.warp-spawns.json map 179 MAP_VICTORY_ROAD_3F",
        ],
        "note": "The rival is hidden until the coord cutscene reveals him, which is the game's own order; the save keeps FLAG_HIDE_VICTORY_ROAD_RIVAL set.",
        "expect_flags_on": ["FLAG_HIDE_VICTORY_ROAD_RIVAL"],
    },
    {
        "id": "event-rival-mount-moon",
        "title": "Mt. Moon (rival battle)",
        "base": "hg-kanto-4", "map": "MAP_MOUNT_MOON", "warp": 0, "kanto": 255,
        "ops": [("flag", "FLAG_UNK_25C", False), ("var", "VAR_UNK_40F5", 0)],
        "actor": ("SPRITE_GSRIVEL", 10, 4, "FLAG_UNK_25C"),
        "spawn_after": (5, 4),
        "spawn_after_sources": [
            "scr_seq_0007_D02R0101.s:16,70-73 (the cutscene applies _00DC: Delay8 4, WalkNormalEast)"],
        "sources": [
            "scr_seq_0007_D02R0101.s:10-38 (SILVER_15/16/14)",
            "scr_seq_0007_D02R0101.s:50-56 (the win sets FLAG_UNK_25C and VAR_UNK_40F5 = 1)",
            "scr_seq_0268_D02R0101_hdr.s:10-12 (OnFrameTable runs scr_seq_D02R0101_000 while VAR_UNK_40F5 == 0)",
            "104_D02R0101.json objects SPRITE_GSRIVEL at (10,4) FLAG_UNK_25C",
        ],
        "note": "The frame table starts the cutscene on load; 16 badges is the story state for the Kanto rival, composed from hg-kanto-4 like the Kanto legendaries.",
    },
    {
        "id": "event-petrel-radio-tower",
        "title": "Radio Tower 5F (Petrel reveal)",
        "base": "hg-06-mineral", "map": "MAP_GOLDENROD_RADIO_TOWER_5F", "warp": 0,
        "ops": [("var", "VAR_SCENE_ROCKET_TAKEOVER", 4)],
        "actor": ("SPRITE_GSGENTLEMAN", 5, 13, "FLAG_HIDE_RADIO_TOWER_5F_OFFICE_DIRECTOR"),
        "sources": [
            "scr_seq_0033_D23R0105.s:30-39 (the talk branch requires VAR_SCENE_ROCKET_TAKEOVER == 4)",
            "scr_seq_0033_D23R0105.s:100-135 (hides the director, shows Petrel, battles, gives ITEM_BASEMENT_KEY)",
            "182_D23R0105.json SPRITE_GSGENTLEMAN and SPRITE_RKANBUM2 both at (5,13) with script _002; the director's flag is the visible one",
            "scr_seq_0029_D23R0101.s:457 (the tower-entrance rival sets VAR_SCENE_ROCKET_TAKEOVER = 4)",
        ],
        "note": "Talk to the director on the warp-0 side of the room; the reveal is the first talk after var 4.",
    },
    {
        "id": "event-archer-radio-tower",
        "title": "Radio Tower observation deck (Archer)",
        "base": "hg-06-mineral", "map": "MAP_GOLDENROD_RADIO_TOWER_OBSERVATION_DECK", "warp": 0,
        "ops": [("var", "VAR_SCENE_ROCKET_TAKEOVER", 4),
                ("flag", "FLAG_HIDE_ROCKET_TAKEOVER_1", False)],
        "actor": ("SPRITE_RKANBUM", 8, 3, "FLAG_HIDE_ROCKET_TAKEOVER_1"),
        "sources": [
            "scr_seq_0034_D23R0106.s:11-20 (the transition sets both takeover flags, then clears them only at VAR_SCENE_ROCKET_TAKEOVER == 4)",
            "scr_seq_0034_D23R0106.s:22-28 (the talk script is the Archer battle)",
            "183_D23R0106.json SPRITE_RKANBUM at (8,3) FLAG_HIDE_ROCKET_TAKEOVER_1",
        ],
        "note": "The save writes the same two pieces the transition writes at var 4; the boot check also sees the gate fire.",
    },
    {
        "id": "event-petrel-rocket-hq",
        "title": "Rocket HQ B3F (Petrel and Giovanni)",
        "base": "hg-06-mineral", "map": "MAP_TEAM_ROCKET_HEADQUARTERS_B3F", "warp": 1,
        "ops": [("var", "VAR_UNK_40AC", 3),
                # The checkpoint variable is only reachable after both corridor grunts are beaten
                # (_006 at :18-25 raises it to 2 only when both trainer flags are set), and the door
                # object at (23,15) re-checks them before it steps aside (_004 at :427-428). Without
                # these two the scene composes clean but the corridor stays shut.
                ("flag", "FLAG_TRAINER_TEAM_ROCKET_F_GRUNT_5", True),
                ("flag", "FLAG_TRAINER_TEAM_ROCKET_GRUNT_19", True)],
        "actor": None,
        "sources": [
            "scr_seq_0091_D35R0104.s:18-25 (the transition steps 0/1 to 2 once the two grunts are beaten)",
            "scr_seq_0091_D35R0104.s:198 (VAR_UNK_40AC = 3 at the door checkpoint)",
            "scr_seq_0091_D35R0104.s:427-428 (_004's door object requires both trainer flags before it moves west)",
            "scr_seq_0091_D35R0104.s:246-285 (coord cutscene: Giovanni moves, Petrel is revealed, PETREL_2 battles at 285)",
            "235_D35R0104.json coords (23,12) 2x1 while VAR_UNK_40AC == 3; SPRITE_RKANBUM2 at (21,7) FLAG_HIDE_ROCKET_HIDEOUT_B3F_PETREL",
        ],
        "note": "Petrel stays hidden until the cutscene shows him; the save carries the checkpoint variable, the two grunt trainer flags that gate the door, and warps to the nearer arrival (warp 1).",
        "expect_flags_on": ["FLAG_HIDE_ROCKET_HIDEOUT_B3F_PETREL"],
    },
    {
        "id": "event-kimono-battles",
        "title": "Ecruteak Dance Theater (five Kimono Girl battles)",
        "base": "hg-08-rising", "map": "MAP_ECRUTEAK_DANCE_THEATER", "warp": 0,
        "ops": [("var", "VAR_UNK_410C", 4),
                ("flag", "FLAG_HIDE_DANCE_STUDIO_KIMONO_GIRLS", False),
                ("flag", "FLAG_UNK_23B", False)],
        "actor": ("SPRITE_DANCER", 2, 6, "FLAG_HIDE_DANCE_STUDIO_KIMONO_GIRLS"),
        "spawn_after": (7, 7),
        "spawn_after_sources": [
            "scr_seq_0928_T27R0501.s:721,911-917 (the cutscene applies _0BF4: north 5, west 4, north 5, east 4)"],
        "sources": [
            "scr_seq_0701_T27R0501_hdr.s:12-14 (OnFrameTable: VAR_UNK_410C == 4 runs scr_seq_T27R0501_016)",
            "scr_seq_0928_T27R0501.s:713-797 (the cutscene and ZUKI/NAOKO/MIKI/SAYO/KUNI)",
            "scr_seq_0928_T27R0501.s:863-867 (the end hides the dancers, sets VAR_UNK_410C = 6 and VAR_UNK_40FA = 1)",
            "scr_seq_0920_T27.s:121 (VAR_UNK_410C = 4 is the city's post-dance state)",
            "083_T27R0501.json five SPRITE_DANCER objects on FLAG_HIDE_DANCE_STUDIO_KIMONO_GIRLS and one on FLAG_UNK_23B",
        ],
        "note": "The five battles are one scripted sequence; setting 410C = 4 makes the map run it on load, with the girls visible.",
    },
]


# SoulSilver Radio Tower executives. ss-07-badges is the played 7-badge takeover checkpoint:
# VAR_SCENE_ROCKET_TAKEOVER = 2, FLAG_ROCKET_TAKEOVER_ACTIVE set,
# FLAG_HIDE_ROCKET_TAKEOVER_1 set, FLAG_BEAT_RADIO_TOWER_ROCKETS clear. The 1F entrance rival
# writes var 4 (scr_seq_0029_D23R0101.s:458) after taking the Rocket costume off (:371-373),
# and the 4F/5F/observation-deck transitions show the executives at var 4. Both var 2 -> 4 and
# clearing hide flag 1 are forward writes from the played base, with no disguise bits needed.
SS_STORY_BATTLES = [
    {
        "id": "event-ss-radio-tower-proton",
        "title": "Radio Tower 4F (Executive Proton)",
        "base": "ss-07-badges", "map": "MAP_GOLDENROD_RADIO_TOWER_4F", "warp": 3,
        "ops": [("var", "VAR_SCENE_ROCKET_TAKEOVER", 4),
                ("flag", "FLAG_HIDE_ROCKET_TAKEOVER_1", False)],
        "actor": ("SPRITE_RKANBUM3", 23, 8, "FLAG_HIDE_ROCKET_TAKEOVER_1"),
        "sources": [
            "scr_seq_0032_D23R0104.s:19-25 (the 4F transition sets both takeover hide flags and clears hide flag 1 at VAR_SCENE_ROCKET_TAKEOVER == 4)",
            "181_D23R0104.json objects[] SPRITE_RKANBUM3 at (23,8) FLAG_HIDE_ROCKET_TAKEOVER_1 std_trainer(TRAINER_EXECUTIVE_PROTON_PROTON_2)",
            "scr_seq_0029_D23R0101.s:458 (the Radio Tower 1F entrance rival sets VAR_SCENE_ROCKET_TAKEOVER = 4)",
            "scr_seq_0029_D23R0101.s:371-373 (that cutscene clears the Rocket costume before the executives)",
            "registry/presets/ss-07-badges.json (VAR_SCENE_ROCKET_TAKEOVER = 2, FLAG_HIDE_ROCKET_TAKEOVER_1 set)",
        ],
        "note": ("Forward from the played 7-badge SS takeover checkpoint: the entrance rival writes "
                 "var 4, and the 4F transition reveals Proton. Warp 3 is the elevator arrival three "
                 "tiles north of him."),
    },
    {
        "id": "event-ss-radio-tower-ariana",
        "title": "Radio Tower 5F (Executive Ariana)",
        "base": "ss-07-badges", "map": "MAP_GOLDENROD_RADIO_TOWER_5F", "warp": 1,
        "ops": [("var", "VAR_SCENE_ROCKET_TAKEOVER", 4),
                ("flag", "FLAG_HIDE_ROCKET_TAKEOVER_1", False)],
        "actor": ("SPRITE_RKANBUW", 11, 4, "FLAG_HIDE_ROCKET_TAKEOVER_1"),
        "sources": [
            "scr_seq_0033_D23R0105.s:14-20 (the 5F transition sets hide flag 1 and clears it at VAR_SCENE_ROCKET_TAKEOVER == 4)",
            "182_D23R0105.json objects[] SPRITE_RKANBUW at (11,4) FLAG_HIDE_ROCKET_TAKEOVER_1 std_trainer(TRAINER_EXECUTIVE_ARIANA_ARIANA)",
            "scr_seq_0029_D23R0101.s:458 (the Radio Tower 1F entrance rival sets VAR_SCENE_ROCKET_TAKEOVER = 4)",
            "scr_seq_0029_D23R0101.s:371-373 (that cutscene clears the Rocket costume before the executives)",
            "registry/presets/ss-07-badges.json (VAR_SCENE_ROCKET_TAKEOVER = 2, FLAG_HIDE_ROCKET_TAKEOVER_1 set)",
        ],
        "note": ("Forward from the played 7-badge SS takeover checkpoint: the entrance rival writes "
                 "var 4, and the 5F transition reveals Ariana. Warp 1 is the elevator arrival."),
    },
]


def load(path: Path):
    return json.load(open(path, encoding="utf-8"))


class Registry:
    def __init__(self) -> None:
        self.symbols = load(ROOT / "registry" / "hgss-us.symbols.json")["symbols"]
        self.warps = load(ROOT / "registry" / "hgss-us.warp-spawns.json")["maps"]
        self.badges = load(ROOT / "registry" / "hgss-us.badge-rules.json")["badges"]
        self.presets = load(ROOT / "registry" / "presets" / "index.json")["presets"]
        self.flag_id = {s["name"]: s["id"] for s in self.symbols if s["kind"] == "persistent_flag"}
        self.var_id = {s["name"]: s["id"] for s in self.symbols if s["kind"] == "save_work"}
        self.item_id = {s["name"]: s["id"] for s in self.symbols if s["kind"] == "item"}
        self.by_symbol = {m["map_symbol"]: m for m in self.warps}
        self.by_zone = {m["zone_event_file"]: m for m in self.warps}
        self.by_map_id = {m["map_id"]: m for m in self.warps}

    def fid(self, name: str) -> int:
        if name not in self.flag_id:
            raise SystemExit(f"unknown persistent flag {name}")
        return self.flag_id[name]

    def iid(self, name: str) -> int:
        if name not in self.item_id:
            raise SystemExit(f"unknown item {name}")
        return self.item_id[name]

    def vid(self, name: str) -> int:
        if name not in self.var_id:
            raise SystemExit(f"unknown save variable {name}")
        return self.var_id[name]

    def preset_for(self, johto: int, kanto: int) -> str | None:
        for p in self.presets:
            if p["game"] != GAME:
                continue
            if p["badges_johto"] == johto and p["badges_kanto"] == kanto:
                return p["name"]
        return None


def zone_objects(zone_file: str):
    return json.load(open(ZONE / zone_file, encoding="utf-8")).get("objects", [])


def warp_arrival(map_entry, index: int) -> tuple[int, int, int]:
    """The arrival tile of one specific warp event (some scenes need an interior arrival)."""
    for a in map_entry.get("warp_arrivals") or []:
        if a["warp_index"] == index:
            return a["warp_index"], a["x"], a["y"]
    raise SystemExit(f"{map_entry['map_symbol']} has no warp {index} arrival")


def warp_tile(map_entry) -> tuple[int, int, int]:
    arrivals = map_entry.get("warp_arrivals") or []
    if not arrivals:
        raise SystemExit(f"{map_entry['map_symbol']} has no warp arrivals")
    a = arrivals[0]
    return a["warp_index"], a["x"], a["y"]


def make_gym_scenes(reg: Registry) -> list[dict]:
    scenes = []
    for badge in reg.badges:
        n = badge["id"] + 1
        gym_sym = GYM_MAPS[badge["id"]]
        m = reg.by_symbol.get(gym_sym)
        if m is None:
            raise SystemExit(f"badge {badge['name']}: no map {gym_sym}")
        zone_stem = Path(m["zone_event_file"]).stem.split("_", 1)[-1]  # T22GYM0101
        objs = zone_objects(m["zone_event_file"])
        leaders = [o for o in objs if o.get("spriteId", "").startswith("SPRITE_GSLEADER")
                   and o.get("eventFlag") not in (None, "FLAG_NOTHING")]
        if len(leaders) > 1:
            # Viridian has two objects on the same hide flag; the leader's script names its room.
            pref = [o for o in leaders if zone_stem in (o.get("scriptId") or "")]
            leaders = pref or leaders
        if not leaders:
            raise SystemExit(f"badge {badge['name']}: no leader object in {m['zone_event_file']}")
        leader = leaders[0]
        warp, wx, wy = warp_tile(m)
        hide = leader.get("eventFlag")
        sources = [
            f"registry/hgss-us.badge-rules.json badge {badge['id']} {badge['name']} ({badge['script']})",
            f"{m['zone_event_file']} objects[] {leader['spriteId']} at ({leader['x']},{leader['z']}) flag {hide} script {leader.get('scriptId')}",
            f"registry/hgss-us.warp-spawns.json map {m['map_id']} {m['map_symbol']} warp {warp} tile ({wx},{wy})",
            "docs/archive/state-log.md F14 (gym scripts carry no story guard)",
        ]
        if badge["id"] < 8:
            johto_after = (1 << (badge["id"] + 1)) - 1
            johto_before = (1 << badge["id"]) - 1
            kanto_after = kanto_before = 0
            after_preset = reg.preset_for(johto_after, 0)
            before_preset = reg.preset_for(johto_before, 0)
        else:
            kanto_after = (1 << (badge["id"] - 8 + 1)) - 1
            kanto_before = (1 << (badge["id"] - 8)) - 1
            johto_after = johto_before = 255
            # Kanto has no per-badge played saves beyond 4 (census); the badge consequences are
            # composed instead, which F13 records as the supported path.
            after_preset = before_preset = "hg-champion"
        for phase in ("before", "after"):
            mask_j = johto_after if phase == "after" else johto_before
            mask_k = kanto_after if phase == "after" else kanto_before
            override = GYM_BEFORE_OVERRIDES.get(badge["id"]) if phase == "before" else None
            base = override["base"] if override else (after_preset if phase == "after" else before_preset)
            ops = list(override["ops"]) if override else []
            if phase == "before":
                ops.append({"op": "flag.set", "id": reg.fid(hide), "value": False})
            ops.append({"op": "location.warp", "map": m["map_id"], "warp": warp})
            scene_sources = sources + (override["sources"] if override else [])
            scenes.append({
                "id": f"gym-{n:02d}-{badge['name'].lower()}-{phase}",
                "title": f"{m['map_symbol']} ({LEADERS[badge['id']]}), {phase} the badge",
                "kind": "gym",
                "game": GAME,
                "base_preset": base,
                "badges": {"johto": mask_j, "kanto": mask_k},
                "ops": ops,
                "expect": {
                    "map": m["map_id"], "warp": warp, "x": wx, "y": wy,
                    "badges_johto": mask_j, "badges_kanto": mask_k,
                    "flags_on": [], "flags_off": [hide] if phase == "before" else [],
                },
                "actor": {"sprite": leader["spriteId"], "x": leader["x"], "z": leader["z"],
                          "script": leader.get("scriptId"), "hide_flag": hide},
                "sources": scene_sources,
                "note": (f"Base preset is the played milestone after this badge with the badge and "
                         f"its rewards taken back out, because the story gate between the previous "
                         f"badge and this one (Burned Tower) is not a badge; then clears {hide} and "
                         f"warps onto warp {warp} of the same map.")
                if override else
                        (f"Clears {hide} to make the leader present, which is what the gym's own "
                         f"init script does, then warps onto warp {warp} of the same map.")
                if phase == "before" else
                        "Base preset is the played milestone after this badge; the warp puts the player back in the gym.",
            })
    return scenes


LEGENDARY_NOTES = {
    "lugia-ss": ("Post-Kimono, post-summoning SoulSilver state composed forward from "
                 "ss-07-badges: the Dance Theater chain gives ITEM_TIDAL_BELL and "
                 "FLAG_UNK_104, and the Whirl Islands coord cutscene clears the Lugia hide "
                 "flag and sets VAR_UNK_40FA = 2. The battle itself has not happened yet."),
    "ho-oh-ss": ("SoulSilver Ho-Oh is a post-Hall-of-Fame encounter: the first HoF script "
                 "clears FLAG_HIDE_BELL_TOWER_HO_OH while FLAG_CAUGHT_HO_OH is unset, and "
                 "ss-champion already records that exact state (level 70 in SS)."),
    "rayquaza-ss": ("Oak gives ITEM_JADE_ORB in the postgame lab; ss-kanto-8 already holds "
                    "16 badges and has FLAG_CAUGHT_RAYQUAZA clear, so the tower actor is "
                    "staged without composing badge consequences or clearing capture flags."),
}


def make_legendary_scenes(reg: Registry) -> list[dict]:
    scenes = []
    for (sid, title, game, map_sym, sprite, hide, base, kanto, extra, sources) in LEGENDARIES:
        m = reg.by_symbol.get(map_sym)
        if m is None:
            raise SystemExit(f"legendary {sid}: no map {map_sym}")
        preset = next((p for p in reg.presets if p["name"] == base), None)
        if preset is None:
            raise SystemExit(f"legendary {sid}: no preset {base}")
        if preset["game"] != game:
            raise SystemExit(f"legendary {sid}: preset {base} is {preset['game']}, scene is {game}")
        objs = [o for o in zone_objects(m["zone_event_file"])
                if o.get("spriteId", "").startswith(sprite)]
        if not objs:
            raise SystemExit(f"legendary {sid}: no {sprite} object in {m['zone_event_file']}")
        actor = objs[0]
        warp, wx, wy = warp_tile(m)
        ops = [
            {"op": "flag.set", "id": reg.fid(hide), "value": False},
            {"op": "flag.set", "id": reg.fid("FLAG_ENGAGING_STATIC_POKEMON"), "value": False},
        ]
        on, off = [], [hide, "FLAG_ENGAGING_STATIC_POKEMON"]
        want_vars: list[dict] = []
        want_items: list[dict] = []
        for kind, name, value in extra:
            if kind == "flag":
                ops.append({"op": "flag.set", "id": reg.fid(name), "value": value})
                (on if value else off).append(name)
            elif kind == "var":
                ops.append({"op": "variable.set", "id": reg.vid(name), "value": value})
                want_vars.append({"name": name, "value": value})
            elif kind == "item":
                ops.append({"op": "inventory.quantity.set", "item": reg.iid(name), "quantity": value})
                want_items.append({"name": name, "quantity": value})
            else:
                raise SystemExit(f"legendary {sid}: unknown op kind {kind}")
        ops.append({"op": "location.warp", "map": m["map_id"], "warp": warp})
        johto = preset["badges_johto"]
        scenes.append({
            "id": f"legendary-{sid}",
            "title": title,
            "kind": "legendary",
            "game": game,
            "base_preset": base,
            "badges": {"johto": johto, "kanto": kanto},
            "ops": ops,
            "expect": {"map": m["map_id"], "warp": warp, "x": wx, "y": wy,
                       "badges_johto": johto, "badges_kanto": kanto,
                       "flags_on": on, "flags_off": off,
                       "vars": want_vars, "items": want_items},
            "actor": {"sprite": actor["spriteId"], "x": actor["x"], "z": actor["z"],
                      "script": actor.get("scriptId"), "hide_flag": hide},
            "sources": sources + [
                f"registry/hgss-us.warp-spawns.json map {m['map_id']} {map_sym} warp {warp} tile ({wx},{wy})",
                f"registry/presets/{base}.json ({preset['game']}, Johto {preset['badges_johto']}, Kanto {preset['badges_kanto']})"],
            "note": LEGENDARY_NOTES.get(
                sid,
                "The actor is placed by clearing its zone-event hide flag, and the map's own "
                "init script keeps it visible in this state (tools/scene_actor_check.py); the "
                "cutscene that normally clears the flag is not replayed."),
        })
    return scenes


def make_milestone_scenes(reg: Registry) -> list[dict]:
    scenes = []
    for (sid, title, base, map_sym, extra, sources) in MILESTONES:
        m = reg.by_symbol[map_sym]
        warp, wx, wy = warp_tile(m)
        ops: list[dict] = []
        on, off = [], []
        want_vars, want_items = [], []
        for kind, name, value in extra:
            if kind == "flag":
                ops.append({"op": "flag.set", "id": reg.fid(name), "value": value})
                (on if value else off).append(name)
            elif kind == "var":
                ops.append({"op": "variable.set", "id": reg.vid(name), "value": value})
                want_vars.append({"name": name, "value": value})
            elif kind == "item":
                ops.append({"op": "inventory.quantity.set", "item": reg.iid(name), "quantity": value})
                want_items.append({"name": name, "quantity": value})
            else:
                raise SystemExit(f"milestone {sid}: unknown op kind {kind}")
        if sid == "event-hall-of-fame":
            on.extend(["FLAG_GAME_CLEAR", "FLAG_DEFEATED_WILL", "FLAG_DEFEATED_KOGA",
                       "FLAG_DEFEATED_BRUNO", "FLAG_DEFEATED_KAREN"])
        ops.append({"op": "location.warp", "map": m["map_id"], "warp": warp})
        preset = next(p for p in reg.presets if p["name"] == base)
        johto, kanto = MILESTONE_BADGE_OVERRIDES.get(
            sid, (preset["badges_johto"], preset["badges_kanto"]))
        expect = {"map": m["map_id"], "warp": warp, "x": wx, "y": wy,
                  "badges_johto": johto, "badges_kanto": kanto,
                  "flags_on": on, "flags_off": off}
        if want_vars:
            expect["vars"] = want_vars
        if want_items:
            expect["items"] = want_items
        scenes.append({
            "id": sid,
            "title": title,
            "kind": "event",
            "game": GAME,
            "base_preset": base,
            "badges": {"johto": johto, "kanto": kanto},
            "ops": ops,
            "expect": expect,
            "sources": sources + [
                f"registry/hgss-us.warp-spawns.json map {m['map_id']} {map_sym} warp {warp} tile ({wx},{wy})"],
            "note": MILESTONE_NOTES.get(
                sid,
                "State + spawn. Cutscene triggers on the map are the game's own "
                "(docs/archive/state-log.md F11); this scene does not force a trigger variable."),
        })
    return scenes


# Some maps move the player with their own init scripts: the tile in the save is the entry point,
# not the tile the player stands on once the map has loaded. The boot check asserts the post-load
# tile for these scenes; the save audit still asserts the warp tile.
#   e4-lance: scr_seq_0597_T10R0601_hdr.s:10-14 runs scr_seq_T10R0601_001 from OnFrameTable while
#             VAR_UNK_40C8 == 0, and that script applies _0048 = WalkNormalNorth 6
#             (scr_seq_0824_T10R0601.s:31-33), which takes the player from (6,28) to (6,22).
POST_LOAD_MOVE = {
    "e4-lance": {"x": 6, "y": 22,
                 "sources": ["scr_seq_0597_T10R0601_hdr.s:10-14 (OnFrameTable entry, VAR_UNK_40C8 == 0)",
                             "scr_seq_0824_T10R0601.s:12-33 (entry script: WalkNormalNorth 6)"]},
}


def make_e4_scenes(reg: Registry) -> list[dict]:
    rooms = [
        ("e4-will", "Elite Four: Will", "MAP_POKEMON_LEAGUE_WILL_ROOM", "SPRITE_GSBIGFOUR1"),
        ("e4-koga", "Elite Four: Koga", "MAP_POKEMON_LEAGUE_KOGA_ROOM", "SPRITE_GSBIGFOUR2"),
        ("e4-bruno", "Elite Four: Bruno", "MAP_POKEMON_LEAGUE_BRUNO_ROOM", "SPRITE_GSBIGFOUR3"),
        ("e4-karen", "Elite Four: Karen", "MAP_POKEMON_LEAGUE_KAREN_ROOM", "SPRITE_GSBIGFOUR4"),
        ("e4-lance", "Champion: Lance", "MAP_POKEMON_LEAGUE_LANCE_ROOM", "SPRITE_WATARU"),
    ]
    scenes = []
    m = reg.by_symbol["MAP_POKEMON_LEAGUE_ENTRANCE"]
    warp, wx, wy = warp_tile(m)
    scenes.append({
        "id": "e4-before", "title": "Pokemon League entrance, before the Elite Four", "kind": "e4",
        "game": GAME, "base_preset": "hg-e4-gate", "badges": {"johto": 255, "kanto": 0},
        "ops": [{"op": "location.warp", "map": m["map_id"], "warp": warp}],
        "expect": {"map": m["map_id"], "warp": warp, "x": wx, "y": wy, "badges_johto": 255,
                   "badges_kanto": 0, "flags_on": [], "flags_off": []},
        "sources": ["registry/presets/index.json hg-e4-gate (real save at the League entrance)"],
        "note": "Real played milestone; the warp is the save's own spawn.",
    })
    e4_flag_order = [
        ("FLAG_DEFEATED_WILL", "scr_seq_0820_T10R0201.s:63"),
        ("FLAG_DEFEATED_KOGA", "scr_seq_0821_T10R0301.s:63"),
        ("FLAG_DEFEATED_BRUNO", "scr_seq_0822_T10R0401.s:64"),
        ("FLAG_DEFEATED_KAREN", "scr_seq_0823_T10R0501.s:64"),
    ]
    for room_index, (sid, title, map_sym, sprite) in enumerate(rooms):
        m = reg.by_symbol[map_sym]
        warp, wx, wy = warp_tile(m)
        objs = [o for o in zone_objects(m["zone_event_file"]) if o.get("spriteId") == sprite]
        actor = objs[0] if objs else None
        if actor is None:
            raise SystemExit(f"{sid}: no {sprite} object in {m['zone_event_file']}")
        prior_flags = e4_flag_order[:room_index]
        expect = {"map": m["map_id"], "warp": warp, "x": wx, "y": wy, "badges_johto": 255,
                  "badges_kanto": 0, "flags_on": [name for name, _ in prior_flags], "flags_off": []}
        sources = [f"{m['zone_event_file']} (room object)",
                   "docs/archive/state-log.md F14 (E4 rooms have no story guard for the battle)"]
        if prior_flags:
            sources += [f"{script} (the preceding battle win sets {name})" for name, script in prior_flags]
        note = "Warp into the room; the member is a room object, talked to from the entrance tile."
        move = POST_LOAD_MOVE.get(sid)
        if move:
            expect["spawn_after"] = {"x": move["x"], "y": move["y"]}
            sources += move["sources"]
            note = ("Warp into the room. The map's own frame script walks the player in from the "
                    "entry tile before any input, so the runtime position is the post-load tile; "
                    "the save keeps the entry warp tile.")
        scenes.append({
            "id": sid, "title": title, "kind": "e4", "game": GAME, "base_preset": "hg-e4-gate",
            "badges": {"johto": 255, "kanto": 0},
            "ops": ([{"op": "flag.set", "id": reg.fid(name), "value": True}
                     for name, _ in prior_flags]
                    + [{"op": "location.warp", "map": m["map_id"], "warp": warp}]),
            "expect": expect,
            "actor": None if actor is None else {"sprite": actor["spriteId"], "x": actor["x"],
                                                 "z": actor["z"], "script": actor.get("scriptId")},
            "sources": sources,
            "note": note,
        })
    m = reg.by_symbol["MAP_POKEMON_LEAGUE_HALL_OF_FAME"]
    warp, wx, wy = warp_tile(m)
    scenes.append({
        "id": "e4-after", "title": "Champion beaten (Hall of Fame)", "kind": "e4", "game": GAME,
        "base_preset": "hg-champion", "badges": {"johto": 255, "kanto": 0},
        "ops": [{"op": "location.warp", "map": m["map_id"], "warp": warp}],
        "expect": {"map": m["map_id"], "warp": warp, "x": wx, "y": wy, "badges_johto": 255,
                   "badges_kanto": 0,
                   "flags_on": ["FLAG_GAME_CLEAR", *[name for name, _ in e4_flag_order]],
                   "flags_off": []},
        "sources": ["registry/presets/index.json hg-champion (real save on the Hall of Fame map)"]
                   + [f"{script} (the battle win sets {name})" for name, script in e4_flag_order],
        "note": "Real played milestone.",
    })
    return scenes


def make_story_battle_scenes(
    reg: Registry,
    specs: list[dict] | None = None,
    game: str = GAME,
) -> list[dict]:
    """Rival/executive battles: base preset, the map's own gate, its warp, and the actor."""
    scenes = []
    for spec in STORY_BATTLES if specs is None else specs:
        sid = spec["id"]
        m = reg.by_symbol.get(spec["map"])
        if m is None:
            raise SystemExit(f"{sid}: no map {spec['map']}")
        warp, wx, wy = warp_arrival(m, spec["warp"])
        preset = next((p for p in reg.presets if p["name"] == spec["base"]), None)
        if preset is not None and preset["game"] != game:
            raise SystemExit(f"{sid}: preset {spec['base']} is {preset['game']}, scene is {game}")
        if preset is None:
            raise SystemExit(f"{sid}: no preset {spec['base']}")
        kanto = spec.get("kanto")
        johto = 255 if kanto is not None else preset["badges_johto"]
        kanto = preset["badges_kanto"] if kanto is None else kanto
        ops: list[dict] = []
        on, off = [], []
        want_vars, want_items = [], []
        for kind, name, value in spec["ops"]:
            if kind == "flag":
                ops.append({"op": "flag.set", "id": reg.fid(name), "value": value})
                (on if value else off).append(name)
            elif kind == "var":
                ops.append({"op": "variable.set", "id": reg.vid(name), "value": value})
                want_vars.append({"name": name, "value": value})
            elif kind == "item":
                ops.append({"op": "inventory.quantity.set", "item": reg.iid(name), "quantity": value})
                want_items.append({"name": name, "quantity": value})
            else:
                raise SystemExit(f"{sid}: unknown op kind {kind}")
        on += spec.get("expect_flags_on", [])
        ops.append({"op": "location.warp", "map": m["map_id"], "warp": warp})
        expect = {"map": m["map_id"], "warp": warp, "x": wx, "y": wy,
                  "badges_johto": johto, "badges_kanto": kanto,
                  "flags_on": on, "flags_off": off}
        if want_vars:
            expect["vars"] = want_vars
        if want_items:
            expect["items"] = want_items
        after = spec.get("spawn_after")
        if after:
            expect["spawn_after"] = {"x": after[0], "y": after[1]}
        actor = None
        if spec["actor"]:
            sprite, ax, az, hide = spec["actor"]
            objs = [o for o in zone_objects(m["zone_event_file"])
                    if o.get("spriteId") == sprite and o["x"] == ax and o["z"] == az]
            if not objs:
                raise SystemExit(f"{sid}: no {sprite} object at ({ax},{az}) in {m['zone_event_file']}")
            actor = {"sprite": sprite, "x": ax, "z": az, "script": objs[0].get("scriptId"),
                     "hide_flag": hide}
        scenes.append({
            "id": sid,
            "title": spec["title"],
            "kind": "event",
            "game": game,
            "base_preset": spec["base"],
            "badges": {"johto": johto, "kanto": kanto},
            "ops": ops,
            "expect": expect,
            "actor": actor,
            "sources": spec["sources"] + spec.get("spawn_after_sources", []) + [
                f"registry/hgss-us.warp-spawns.json map {m['map_id']} {spec['map']} warp {warp} tile ({wx},{wy})"],
            "note": spec["note"],
        })
    return scenes


def mt_silver_unlock_ops(reg: Registry):
    """Ops + expectations for the full Mt. Silver / Red unlock state (see MT_SILVER_UNLOCK_EXTRAS)."""
    ops: list[dict] = []
    on: list[str] = []
    off: list[str] = []
    want_vars: list[dict] = []
    want_items: list[dict] = []
    for kind, name, value in MT_SILVER_UNLOCK_EXTRAS:
        if kind == "flag":
            ops.append({"op": "flag.set", "id": reg.fid(name), "value": value})
            (on if value else off).append(name)
        elif kind == "var":
            ops.append({"op": "variable.set", "id": reg.vid(name), "value": value})
            want_vars.append({"name": name, "value": value})
        elif kind == "item":
            ops.append({"op": "inventory.quantity.set", "item": reg.iid(name), "quantity": value})
            want_items.append({"name": name, "quantity": value})
        else:
            raise SystemExit(f"unknown mt-silver op kind {kind}")
    return ops, on, off, want_vars, want_items


def make_red_scene(reg: Registry) -> list[dict]:
    m = reg.by_symbol["MAP_MOUNT_SILVER_CAVE_SUMMIT"]
    warp, wx, wy = warp_tile(m)
    actor = next(o for o in zone_objects(m["zone_event_file"]) if o["spriteId"] == "SPRITE_RED")
    ops, on, off, want_vars, want_items = mt_silver_unlock_ops(reg)
    ops.append({"op": "flag.set", "id": reg.fid("FLAG_ENGAGING_STATIC_POKEMON"), "value": False})
    off.extend(["FLAG_ENGAGING_STATIC_POKEMON", "FLAG_UNK_25F"])
    ops.append({"op": "location.warp", "map": m["map_id"], "warp": warp})
    return [{
        "id": "legendary-red",
        "title": "Red, Mt. Silver summit",
        "kind": "legendary",
        "game": GAME,
        "base_preset": "hg-kanto-4",
        "badges": {"johto": 255, "kanto": 255},
        "ops": ops,
        "expect": {"map": m["map_id"], "warp": warp, "x": wx, "y": wy, "badges_johto": 255,
                   "badges_kanto": 255, "flags_on": on, "flags_off": off,
                   "vars": want_vars, "items": want_items},
        "actor": {"sprite": actor["spriteId"], "x": actor["x"], "z": actor["z"],
                  "script": actor.get("scriptId"), "hide_flag": actor.get("eventFlag")},
        "sources": [
            "zone_event 419_D41R0108.json (SPRITE_RED at 30,11)",
            "scr_seq_0107_D41R0108.s:26 (Red's defeat sets FLAG_UNK_25F; it is clear before the encounter)",
            "fixtures/event-prereqs.json kanto-arc: FLAG_UNLOCKED_MT_SILVER=true at 16 badges",
            "census: Pokemon_SoulSilver16gyns.sav owns FLAG_UNLOCKED_MT_SILVER with Kanto 255",
        ] + MT_SILVER_UNLOCK_SOURCES,
        "note": "No HG save in the corpus holds 5-8 Kanto badges; the last four badges and the unlock come from the badge rules (F8/F13). The Mt. Silver state is the whole chain the game writes, not just the one flag.",
    }]


SS_BADGE_COMPOSITIONS = {
    "event-ss-mt-silver", "legendary-red-ss",
    *(f"gym-ss-{gym:02d}-{name}-{phase}"
      for gym in range(9, 17)
      for name in ["boulder", "cascade", "thunder", "rainbow", "soul",
                   "marsh", "volcano", "earth"]
      for phase in ("before", "after")),
}


def _ss_sources(sources: list[str], preset: str) -> list[str]:
    """Keep shared decomp citations; drop HG-only census/preset/runtime evidence."""
    kept = []
    for source in sources:
        if ("HeartGold" in source or "hg-" in source or "Pre-Dratini.sav" in source
                or source.startswith("runtime:") or
                (source.startswith("census:") and "SoulSilver" not in source)):
            continue
        if source not in kept:
            kept.append(source)
    citation = f"registry/presets/{preset}.json (played SoulSilver milestone)"
    if citation not in kept:
        kept.append(citation)
    return kept


# Notes for SS scenes where the generic "counterpart" note would hide the real gate or the
# version-specific consequence. Every entry here is tied to a decomp line below or in sources.
SS_SCENE_NOTES = {
    "event-ss-starter":
        "The played SS starter save itself: 0 badges, Totodile, Elm's lab position and "
        "VAR_SCENE_ELMS_LAB = 1.",
    "event-ss-lake-of-rage":
        "State + spawn from the played 4-badge SS base, which is before FLAG_GOT_RED_SCALE "
        "and before the red Gyarados capture; the zone-event hide flag is already clear.",
    "event-ss-radio-tower-proton":
        "Forward from ss-07-badges (VAR_SCENE_ROCKET_TAKEOVER = 2): the 1F entrance rival "
        "writes var 4 after removing the Rocket costume, and the 4F transition shows Proton.",
    "event-ss-radio-tower-ariana":
        "Forward from ss-07-badges (VAR_SCENE_ROCKET_TAKEOVER = 2): the 1F entrance rival "
        "writes var 4 after removing the Rocket costume, and the 5F transition shows Ariana.",
    "event-ss-petrel-radio-tower":
        "Forward from ss-07-badges (VAR_SCENE_ROCKET_TAKEOVER = 2): the 1F entrance rival "
        "writes var 4, which is the gate on the disguised director's talk script. The 5F "
        "transition clears FLAG_HIDE_ROCKET_TAKEOVER_1 at var 4.",
    "event-ss-archer-radio-tower":
        "Forward from ss-07-badges (VAR_SCENE_ROCKET_TAKEOVER = 2): the 1F entrance rival "
        "writes var 4, and the observation-deck transition clears both takeover hide flags "
        "at var 4, showing Archer. Winning gives ITEM_SILVER_WING in SS.",
    "event-ss-kimono-battles":
        "Forward from ss-07-badges (VAR_UNK_410C = 3): setting 410C = 4 runs the frame-table "
        "cutscene with the five Kimono Girl battles on load. In SS the end of that chain gives "
        "ITEM_TIDAL_BELL and sets FLAG_UNK_104, which is the Lugia bell (scr_seq_0928_T27R0501.s:807-816).",
    "event-ss-league-gate-rival":
        "Forward from ss-08-badges (VAR_UNK_40FC = 0, FLAG_UNK_AA9 clear): the Dragons Den "
        "departure writes VAR_UNK_40FC = 2, which arms the gate rival. Each League entrance "
        "re-derives VAR_UNK_4119 from the weekday and only arms the coord on weekdays 1 or 3 "
        "(scr_seq_0819_T10R0101.s:31-47), so a hand-written 4119 does not survive the load.",
}

SS_SCENE_EXTRA_SOURCES = {
    "e4-ss-before": [
        "registry/hgss-us.warp-spawns.json map 300 MAP_POKEMON_LEAGUE_ENTRANCE warp 0 tile (11,25)",
    ],
    "event-ss-petrel-radio-tower": [
        "scr_seq_0033_D23R0105.s:14-20 (the 5F transition clears FLAG_HIDE_ROCKET_TAKEOVER_1 at VAR_SCENE_ROCKET_TAKEOVER == 4)",
        "scr_seq_0029_D23R0101.s:371-373,458 (the 1F entrance rival removes the costume and sets var 4)",
    ],
    "event-ss-archer-radio-tower": [
        "scr_seq_0034_D23R0106.s:12-20 (the observation-deck transition clears both takeover hide flags at var 4)",
        "scr_seq_0034_D23R0106.s:75-87 (version 8/SS gives ITEM_SILVER_WING and sets FLAG_UNK_094 on the Archer win)",
        "scr_seq_0029_D23R0101.s:371-373,458 (the 1F entrance rival removes the costume and sets var 4)",
    ],
    "event-ss-kimono-battles": [
        "scr_seq_0928_T27R0501.s:807-816 (version 8/SS gives ITEM_TIDAL_BELL and sets FLAG_UNK_104 after the five battles)",
    ],
    "event-ss-league-gate-rival": [
        "registry/presets/ss-08-badges.json (VAR_UNK_40FC = 0, FLAG_UNK_AA9 clear, 8 Johto badges)",
    ],
    "event-ss-lake-of-rage": [
        "registry/presets/ss-04-badges.json (FLAG_GOT_RED_SCALE clear, FLAG_CAUGHT_RED_GYARADOS clear, FLAG_HIDE_LAKE_OF_RAGE_RED_GYARADOS clear)",
    ],
}


def add_soulsilver_scenes(reg: Registry, scenes: list[dict]) -> list[dict]:
    """Add scenes backed by the played SS milestone presets.

    Gym maps and badge effects are shared between versions; the source preset is
    still version-specific. Cloned scenes only use gates that are forward from
    their SS base, and HG-only census/preset/runtime citations are dropped.
    """
    additions = [
        ("gym-01-zephyr-before", "gym-ss-01-zephyr-before", "ss-00-starter"),
        ("gym-01-zephyr-after", "gym-ss-01-zephyr-after", "ss-01-badges"),
        ("gym-02-hive-before", "gym-ss-02-hive-before", "ss-01-badges"),
        ("gym-02-hive-after", "gym-ss-02-hive-after", "ss-02-badges"),
        ("gym-03-plain-before", "gym-ss-03-plain-before", "ss-02-badges"),
        ("gym-04-fog-after", "gym-ss-04-fog-after", "ss-04-badges"),
        ("gym-05-storm-before", "gym-ss-05-storm-before", "ss-04-badges"),
        ("gym-07-glacier-after", "gym-ss-07-glacier-after", "ss-07-badges"),
        ("gym-08-rising-before", "gym-ss-08-rising-before", "ss-07-badges"),
        ("gym-08-rising-after", "gym-ss-08-rising-after", "ss-08-badges"),
        ("e4-before", "e4-ss-before", "ss-08-badges"),
        ("e4-after", "e4-ss-after", "ss-champion"),
        ("event-hall-of-fame", "event-ss-hall-of-fame", "ss-champion"),
        ("event-mt-silver", "event-ss-mt-silver", "ss-champion"),
        ("legendary-red", "legendary-red-ss", "ss-champion"),
    ]
    for room in ("e4-will", "e4-koga", "e4-bruno", "e4-karen", "e4-lance"):
        additions.append((room, room.replace("e4-", "e4-ss-", 1), "ss-08-badges"))
    for sid, preset in [
        ("event-starter", "ss-00-starter"),
        ("event-sprout-tower", "ss-00-starter"),
        ("event-slowpoke-well", "ss-01-badges"),
        ("event-ilex-forest", "ss-02-badges"),
        ("event-rival-azalea", "ss-02-badges"),
        ("event-lake-of-rage", "ss-04-badges"),
        ("event-ice-path", "ss-07-badges"),
        ("event-petrel-radio-tower", "ss-07-badges"),
        ("event-archer-radio-tower", "ss-07-badges"),
        ("event-kimono-battles", "ss-07-badges"),
        ("event-dragons-den-shrine", "ss-08-badges"),
        ("event-dragons-den-test", "ss-08-badges"),
        ("event-rival-victory-road", "ss-08-badges"),
        ("event-league-gate-rival", "ss-08-badges"),
    ]:
        additions.append((sid, sid.replace("event-", "event-ss-", 1), preset))
    for gym in range(9, 17):
        for phase in ("before", "after"):
            source_id = next(s["id"] for s in scenes
                             if s["id"].startswith(f"gym-{gym:02d}-") and s["id"].endswith(f"-{phase}"))
            additions.append((source_id, source_id.replace("gym-", "gym-ss-", 1), "ss-champion"))
    presets = {p["name"]: p for p in reg.presets}
    by_id = {s["id"]: s for s in scenes}
    for source_id, scene_id, preset in additions:
        scene = copy.deepcopy(by_id[source_id])
        scene["id"] = scene_id
        scene["title"] += " (SoulSilver)"
        scene["game"] = "SS"
        scene["base_preset"] = preset
        if scene_id not in SS_BADGE_COMPOSITIONS:
            johto, kanto = presets[preset]["badges_johto"], presets[preset]["badges_kanto"]
            scene["badges"] = {"johto": johto, "kanto": kanto}
            scene["expect"]["badges_johto"] = johto
            scene["expect"]["badges_kanto"] = kanto
        if scene_id == "e4-ss-after":
            scene["expect"]["flags_on"] = ["FLAG_GAME_CLEAR", "FLAG_DEFEATED_WILL",
                                            "FLAG_DEFEATED_KOGA", "FLAG_DEFEATED_BRUNO",
                                            "FLAG_DEFEATED_KAREN"]
        elif scene_id == "e4-ss-before":
            scene["expect"]["flags_off"] = ["FLAG_GAME_CLEAR", "FLAG_DEFEATED_WILL",
                                             "FLAG_DEFEATED_KOGA", "FLAG_DEFEATED_BRUNO",
                                             "FLAG_DEFEATED_KAREN"]
        sources = _ss_sources(scene["sources"], preset)
        sources.extend(SS_SCENE_EXTRA_SOURCES.get(scene_id, []))
        scene["sources"] = sources
        scene["note"] = SS_SCENE_NOTES.get(
            scene_id,
            "SoulSilver counterpart staged from the cited played SoulSilver base; map and "
            "warp behavior are shared, and the scene's own gates are composed forward "
            "from that base.",
        )
        by_id[scene_id] = scene
    return scenes + [by_id[scene_id] for _, scene_id, _ in additions]

"""Forward-derived SoulSilver milestone presets.

Each preset starts from a real played SS preset and applies only writes the SS
decomp performs, with a file:line citation per write. They are canonical patch
documents (same schema as played presets), regenerated deterministically by
make_scenes.py; no raw save is added to the repo and registry/presets/index.json
is untouched. Each derived state is checked for forward-only progress against
its parent and against the next real SS milestone.
"""

# Actor visibility flags toggled by map transitions / badge reward scripts, not
# story-completion flags. Clearing them is the game's own OnTransition / reward
# behavior; every entry cites the line that clears it.
SS_ACTOR_HIDE_CLEARS = {
    "FLAG_HIDE_ROCKET_TAKEOVER_1": "scr_seq_0030_D23R0102.s:22,26 (Radio Tower 2F transition)",
    "FLAG_HIDE_ROUTE_43_GATE_GUARD": "scr_seq_0090_D35R0103.s:711 (Rocket HQ clear)",
    "FLAG_HIDE_ROUTE_19_WORKMEN_OPEN": "scr_seq_0015_D11R0106.s:95 (Blaine's badge reward)",
}


def _ss_badge_effects(reg: Registry, badge_ids: list[int]) -> list[tuple]:
    """Badge consequences from registry/hgss-us.badge-rules.json, cited at decomp lines."""
    out = []
    for i in badge_ids:
        badge = reg.badges[i]
        for effect in badge["effects"]:
            name = effect["name"]
            if effect["kind"] == "flag":
                out.append(("flag", name, bool(effect["value"]), effect["at"]))
            elif effect["kind"] == "var":
                out.append(("var", name, effect["value"], effect["at"]))
            elif effect["kind"] == "item":
                if not name.startswith("ITEM_"):
                    name = "ITEM_" + name
                out.append(("item", name, effect["quantity"], effect["at"]))
    return out


def _w(kind: str, name: str, value, source: str) -> tuple:
    return (kind, name, value, source)


def derived_preset_specs(reg: Registry) -> list[dict]:
    """The derived SS checkpoints, in topological order, with per-write citations."""
    return [
        {
            "name": "ss-derived-00-elms-chain",
            "parent": "ss-00-starter",
            "validate_against": "ss-01-badges",
            "badges_johto": 0, "badges_kanto": 0, "warp": (61, 0),
            "description": "Derived SS, 0 badges: rival named in Elm's lab, sent to Mr. Pokemon's house",
            "writes": [
                _w("flag", "FLAG_GAVE_RIVAL_NAME_TO_OFFICER", True, "scr_seq_0843_T20R0101.s:732"),
                _w("flag", "FLAG_HIDE_ROUTE_30_BATTLERS", True, "scr_seq_0843_T20R0101.s:758"),
                _w("flag", "FLAG_HIDE_CHERRYGROVE_GUIDE_GENT", True, "scr_seq_0850_T21.s:504"),
                _w("var", "VAR_SCENE_ELMS_LAB", 4, "scr_seq_0843_T20R0101.s:760"),
                _w("var", "VAR_SCENE_MR_POKEMONS_HOUSE", 2, "scr_seq_0843_T20R0101.s:764"),
                _w("var", "VAR_SCENE_NEW_BARK_TOWN_OW", 3, "scr_seq_0843_T20R0101.s:765"),
                _w("var", "VAR_SCENE_CHERRYGROVE_CITY_OW", 2, "scr_seq_0850_T21.s:507"),
            ],
        },
        {
            "name": "ss-derived-00-pokedex",
            "parent": "ss-derived-00-elms-chain",
            "validate_against": "ss-01-badges",
            "badges_johto": 0, "badges_kanto": 0, "warp": (143, 0),
            "description": "Derived SS, 0 badges: Pokedex from Mr. Pokemon, first Cherrygrove rival armed",
            "writes": [
                _w("flag", "FLAG_GOT_POKEDEX", True, "scr_seq_0229_R30R0201.s:240"),
                _w("flag", "FLAG_HIDE_MR_POKEMONS_HOUSE_OAK", True, "scr_seq_0229_R30R0201.s:263"),
                _w("flag", "FLAG_HIDE_COMM_CLUB_CLOSED_LADIES", True, "scr_seq_0229_R30R0201.s:264"),
                _w("flag", "FLAG_HIDE_NEW_BARK_RIVAL", True, "scr_seq_0229_R30R0201.s:266"),
                _w("var", "VAR_SCENE_CHERRYGROVE_CITY_OW", 3, "scr_seq_0229_R30R0201.s:267"),
                _w("var", "VAR_SCENE_ROUTE_30_OW", 2, "scr_seq_0229_R30R0201.s:271"),
            ],
        },
        {
            "name": "ss-derived-03-plain",
            "parent": "ss-02-badges",
            "validate_against": "ss-04-badges",
            "badges_johto": 7, "badges_kanto": 0, "warp": (76, 5),
            "description": "Derived SS, 3 Johto badges (Plain): post-Ilex, post-Azalea rival, pre-Burned Tower",
            "writes": _ss_badge_effects(reg, [2]) + [
                _w("var", "VAR_UNK_4075", 2, "scr_seq_0866_T23.s:126"),
                _w("flag", "FLAG_GOT_HM01", True, "scr_seq_0092_D36R0101.s:1294"),
                _w("item", "ITEM_HM01", 1, "scr_seq_0092_D36R0101.s:1293"),
                _w("flag", "FLAG_FOUND_FIRST_FARFETCHD", True, "scr_seq_0092_D36R0101.s:246"),
                _w("flag", "FLAG_FOUND_SECOND_FARFETCHD", True, "scr_seq_0092_D36R0101.s:634"),
                _w("flag", "FLAG_HIDE_FARFETCHD_1_LOST", True, "scr_seq_0092_D36R0101.s:1339"),
                _w("flag", "FLAG_HIDE_FARFETCHD_2_LOST", True, "scr_seq_0092_D36R0101.s:1340"),
                _w("flag", "FLAG_HIDE_ILEX_APPRENTICE", True, "scr_seq_0092_D36R0101.s:1338"),
                _w("flag", "FLAG_GOT_RADIO_CARD", True, "scr_seq_0029_D23R0101.s:140"),
                _w("var", "VAR_UNK_4079", 1, "scr_seq_0922_T27GYM0101.s:72"),
            ],
        },
        {
            "name": "ss-derived-05-storm",
            "parent": "ss-04-badges",
            "validate_against": "ss-07-badges",
            "badges_johto": 31, "badges_kanto": 0, "warp": (75, 1),
            "description": "Derived SS, 5 Johto badges (Storm): Cianwood Fly obtained, pre-Lighthouse",
            "writes": _ss_badge_effects(reg, [4]) + [
                _w("var", "VAR_UNK_4116", 1, "scr_seq_0877_T24GYM0101.s:46"),
                _w("flag", "FLAG_GOT_LOAN_SHUCKLE", True, "scr_seq_0880_T24R0201.s:53"),
                _w("flag", "FLAG_GOT_HM02", True, "scr_seq_0875_T24.s:40"),
                _w("item", "ITEM_HM02", 1, "scr_seq_0875_T24.s:39"),
                _w("var", "VAR_UNK_4116", 2, "scr_seq_0875_T24.s:41"),
                _w("var", "VAR_MIDGAME_BADGES", 2, "scr_seq_0877_T24GYM0101.s:44"),
                _w("var", "VAR_SCENE_ROCKET_TAKEOVER", 1, "scr_seq_0877_T24GYM0101.s:49"),
                _w("flag", "FLAG_TRAINER_BLACK_BELT_YOSHI", True, "scr_seq_0877_T24GYM0101.s:35"),
                _w("flag", "FLAG_TRAINER_BLACK_BELT_LAO", True, "scr_seq_0877_T24GYM0101.s:36"),
                _w("flag", "FLAG_TRAINER_BLACK_BELT_NOB", True, "scr_seq_0877_T24GYM0101.s:37"),
                _w("flag", "FLAG_TRAINER_BLACK_BELT_LUNG", True, "scr_seq_0877_T24GYM0101.s:38"),
            ],
        },
        {
            "name": "ss-derived-06-mineral",
            "parent": "ss-derived-05-storm",
            "validate_against": "ss-07-badges",
            "badges_johto": 63, "badges_kanto": 0, "warp": (76, 5),
            "description": "Derived SS, 6 Johto badges (Mineral): Lighthouse lit, Rocket takeover active, HQ pending",
            "writes": _ss_badge_effects(reg, [5]) + [
                _w("flag", "FLAG_GOT_SECRETPOTION", True, "scr_seq_0881_T24R0501.s:40"),
                _w("var", "VAR_SCENE_LIGHTHOUSE_JASMINE", 3, "scr_seq_0911_T26.s:40"),
                _w("flag", "FLAG_UNK_0F5", True, "scr_seq_0911_T26.s:36"),
                _w("var", "VAR_UNK_4057", 1, "scr_seq_0911_T26.s:37"),
                _w("flag", "FLAG_UNK_249", True, "scr_seq_0911_T26.s:39"),
                _w("flag", "FLAG_UNK_96A", True, "scr_seq_0066_D27R0107.s:104"),
                _w("var", "VAR_UNK_410E", 1, "scr_seq_0066_D27R0107.s:106"),
                _w("flag", "FLAG_UNK_1D7", True, "scr_seq_0066_D27R0107.s:107"),
                _w("flag", "FLAG_UNK_1DA", True, "scr_seq_0066_D27R0107.s:109"),
                _w("flag", "FLAG_UNK_1DB", True, "scr_seq_0066_D27R0107.s:110"),
                _w("flag", "FLAG_GOT_HM03", True, "scr_seq_0928_T27R0501.s:379"),
                _w("item", "ITEM_HM03", 1, "scr_seq_0928_T27R0501.s:379"),
                _w("flag", "FLAG_GOT_RED_SCALE", True, "scr_seq_0938_T29.s:303"),
                _w("item", "ITEM_RED_SCALE", 1, "scr_seq_0938_T29.s:302"),
                _w("flag", "FLAG_CAUGHT_RED_GYARADOS", True, "scr_seq_0938_T29.s:322"),
                _w("flag", "FLAG_HIDE_LAKE_OF_RAGE_RED_GYARADOS", True, "scr_seq_0938_T29.s:136"),
                _w("var", "VAR_SCENE_ROCKET_TAKEOVER", 2, "scr_seq_0911_T26.s:24"),
                _w("flag", "FLAG_UNK_0C5", True, "scr_seq_0911_T26.s:25"),
                _w("flag", "FLAG_ROCKET_TAKEOVER_ACTIVE", True, "scr_seq_0911_T26.s:26"),
                _w("var", "VAR_MIDGAME_BADGES", 3, "scr_seq_0913_T26GYM0101.s:136"),
                _w("flag", "FLAG_HIDE_ROCKET_TAKEOVER_1", False,
                   SS_ACTOR_HIDE_CLEARS["FLAG_HIDE_ROCKET_TAKEOVER_1"]),
            ],
        },
        {
            "name": "ss-derived-06-hq",
            "parent": "ss-derived-06-mineral",
            "validate_against": "ss-07-badges",
            "badges_johto": 63, "badges_kanto": 0, "warp": (87, 3),
            "description": "Derived SS, 6 Johto badges: Rocket HQ cleared, before Pryce (Glacier)",
            "writes": [
                _w("item", "ITEM_HM05", 1, "scr_seq_0090_D35R0103.s:694"),
                _w("flag", "FLAG_UNK_1E5", True, "scr_seq_0090_D35R0103.s:707"),
                _w("flag", "FLAG_ROCKET_HIDEOUT_CLEARED", True, "scr_seq_0090_D35R0103.s:710"),
                _w("flag", "FLAG_HIDE_ROUTE_43_GATE_GUARD", False,
                   SS_ACTOR_HIDE_CLEARS["FLAG_HIDE_ROUTE_43_GATE_GUARD"]),
                _w("flag", "FLAG_HIDE_ROUTE_43_GATE_ROCKETS", True, "scr_seq_0090_D35R0103.s:712"),
                _w("flag", "FLAG_UNK_1F9", True, "scr_seq_0090_D35R0103.s:713"),
                _w("var", "VAR_UNK_40AC", 10, "scr_seq_0090_D35R0103.s:714"),
                _w("var", "VAR_UNK_410F", 1, "scr_seq_0090_D35R0103.s:715"),
                _w("flag", "FLAG_HIDE_ROCKET_TAKEOVER_1", True, "scr_seq_0030_D23R0102.s:22"),
                _w("var", "VAR_UNK_410C", 3, "scr_seq_0920_T27.s:121"),
            ],
        },
        {
            "name": "ss-derived-kanto-4",
            "parent": "ss-champion",
            "validate_against": "ss-kanto-8",
            "badges_johto": 255, "badges_kanto": 15, "warp": (51, 4),
            "description": "Derived SS, 8 Johto + 4 Kanto badges from first champion, pre-capture",
            "writes": _ss_badge_effects(reg, [8, 9, 10, 11]) + [
                _w("flag", "FLAG_BOAT_ARRIVED", True, "scr_seq_0161_P01R0306.s:80"),
                _w("var", "VAR_SCENE_SS_AQUA", 6, "scr_seq_0161_P01R0306.s:76"),
            ],
        },
        {
            "name": "ss-derived-kanto-8",
            "parent": "ss-derived-kanto-4",
            "validate_against": "ss-kanto-8",
            "badges_johto": 255, "badges_kanto": 255, "warp": (60, 1),
            "description": "Derived SS, 16 badges, Mt. Silver unlocked, no legendary capture flags",
            "writes": _ss_badge_effects(reg, [12, 13, 14, 15]) + [
                _w("var", "VAR_UNK_4135", 8, "scr_seq_0743_T02GYM0101.s:55"),
                _w("flag", "FLAG_UNLOCKED_WEST_KANTO", True, "scr_seq_0741_T02.s:44"),
                _w("var", "VAR_UNK_4121", 1, "scr_seq_0741_T02.s:45"),
                _w("var", "VAR_UNK_4110", 2, "scr_seq_0740_T01R0301.s:205"),
                _w("flag", "FLAG_UNLOCKED_MT_SILVER", True, "scr_seq_0740_T01R0301.s:206"),
                _w("flag", "FLAG_GOT_HM08", True, "scr_seq_0740_T01R0301.s:209"),
                _w("item", "ITEM_HM08", 1, "scr_seq_0740_T01R0301.s:201"),
            ],
        },
    ]


def _preset_state(ops: list[dict]) -> dict:
    """Decode the flag/var/item/badge/warp state of a patch document."""
    state = {"flag": {}, "var": {}, "item": {}, "badges": (0, 0), "warp": None}
    for op in ops:
        kind = op["op"]
        if kind == "flag.set":
            state["flag"][op["id"]] = op["value"]
        elif kind == "variable.set":
            state["var"][op["id"]] = op["value"]
        elif kind == "inventory.quantity.set":
            state["item"][op["item"]] = op["quantity"]
        elif kind == "trainer.badges.set":
            state["badges"] = (op["johto"], op["kanto"])
        elif kind == "location.warp":
            state["warp"] = (op["map"], op["warp"])
    return state


def _derived_value(reg: Registry, state: dict, kind: str, name: str):
    if kind == "flag":
        return state["flag"].get(reg.fid(name))
    if kind == "var":
        return state["var"].get(reg.vid(name))
    if kind == "item":
        return state["item"].get(reg.iid(name))
    raise SystemExit(f"unknown derived write kind {kind}")


def _derived_set(reg: Registry, ops: list[dict], kind: str, name: str, value) -> bool:
    """Set one value in an operations list, before the location.warp op."""
    if kind == "flag":
        key, op_name, field, val_field = reg.fid(name), "flag.set", "id", "value"
    elif kind == "var":
        key, op_name, field, val_field = reg.vid(name), "variable.set", "id", "value"
    elif kind == "item":
        key, op_name, field, val_field = reg.iid(name), "inventory.quantity.set", "item", "quantity"
    else:
        raise SystemExit(f"unknown derived write kind {kind}")
    for op in ops:
        if op["op"] == op_name and op[field] == key:
            if op[val_field] == value:
                return False
            op[val_field] = value
            return True
    entry = {"op": op_name, field: key, val_field: value}
    for i, op in enumerate(ops):
        if op["op"] == "location.warp":
            ops.insert(i, entry)
            return True
    ops.append(entry)
    return True


def write_derived_presets(reg: Registry) -> list[dict]:
    """Generate and validate the synthetic SS milestone patch documents."""
    states: dict[str, dict] = {}
    entries: list[dict] = []
    for spec in derived_preset_specs(reg):
        name = spec["name"]
        parent_ops = load(ROOT / "registry" / "presets" / (spec["parent"] + ".json"))["operations"]
        parent_state = states.get(spec["parent"]) or _preset_state(parent_ops)
        next_state = states.get(spec["validate_against"]) or _preset_state(
            load(ROOT / "registry" / "presets" / (spec["validate_against"] + ".json"))["operations"])
        j, k = spec["badges_johto"], spec["badges_kanto"]
        if (j & parent_state["badges"][0]) != parent_state["badges"][0] or \
           (k & parent_state["badges"][1]) != parent_state["badges"][1]:
            raise SystemExit(f"derived {name}: badge rollback against {spec['parent']}")
        if (j & next_state["badges"][0]) != j or (k & next_state["badges"][1]) != k:
            raise SystemExit(f"derived {name}: badges exceed next real milestone {spec['validate_against']}")
        ops = copy.deepcopy(parent_ops)
        for op in ops:
            if op["op"] == "trainer.badges.set":
                op["johto"], op["kanto"] = j, k
                break
        else:
            ops.append({"op": "trainer.badges.set", "johto": j, "kanto": k})
        applied = 0
        for kind, sym_name, value, source in spec["writes"]:
            if not source.startswith("scr_seq_") and not source.startswith("include/"):
                raise SystemExit(f"derived {name}: uncited write {sym_name}")
            before = _derived_value(reg, parent_state, kind, sym_name)
            after = _derived_value(reg, next_state, kind, sym_name)
            if before == value:
                continue  # parent already holds this value; nothing to advance
            if kind == "flag":
                if value is False and sym_name not in SS_ACTOR_HIDE_CLEARS:
                    raise SystemExit(f"derived {name}: backward flag clear {sym_name}")
                if value is True and after is False and sym_name not in SS_ACTOR_HIDE_CLEARS:
                    raise SystemExit(f"derived {name}: {sym_name} overshoots {spec['validate_against']}")
                if value is False and after is True and sym_name not in SS_ACTOR_HIDE_CLEARS:
                    raise SystemExit(f"derived {name}: {sym_name} not actor hide flag")
            elif kind == "var":
                if isinstance(before, int) and value < before:
                    raise SystemExit(f"derived {name}: var {sym_name} decreases {before}->{value}")
                if isinstance(after, int) and value > after:
                    raise SystemExit(f"derived {name}: var {sym_name} overshoots {after}")
            elif kind == "item":
                if isinstance(after, int) and value > after:
                    raise SystemExit(f"derived {name}: item {sym_name} overshoots {after}")
            _derived_set(reg, ops, kind, sym_name, value)
            applied += 1
        map_id, warp_id = spec["warp"]
        for op in ops:
            if op["op"] == "location.warp":
                op["map"], op["warp"] = map_id, warp_id
                break
        else:
            ops.append({"op": "location.warp", "map": map_id, "warp": warp_id})
        doc = {"schema": "hgss-save.patch/v1", "game": "SS", "operations": ops}
        text = json.dumps(doc, separators=(",", ":")) + "\n"
        path = ROOT / "registry" / "presets" / (name + ".json")
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
        states[name] = _preset_state(ops)
        # Mirror src/HgssSave.Core/BadgeRules.cs:196-210 so the generator itself
        # rejects a counter value the badge-rules audit would flag.
        full_mask = states[name]["badges"][0] | (states[name]["badges"][1] << 8)
        for counter in load(ROOT / "registry" / "hgss-us.badge-rules.json")["counters"]:
            count = sum(1 for b in counter["badges"] if (full_mask >> b) & 1)
            value = states[name]["var"].get(counter["id"])
            if value is None:
                continue
            ok = value == count if count < counter["hold_from"] else value >= count
            if not ok:
                raise SystemExit(f"derived {name}: {counter['var']} = {value}, "
                                 f"expected {count} for badges {counter['badges']}")
        entries.append({
            "name": name, "game": "SS",
            "description": spec["description"]
            + f" (synthetic derived preset, not a played save; derived from {spec['parent']} "
            + f"and validated forward to {spec['validate_against']}; generated by tools/make_scenes.py)",
            "derived": True,
            "derived_from": spec["parent"],
            "validated_forward_to": spec["validate_against"],
            "source_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "badges_johto": j, "badges_kanto": k,
            "spawn": {"map": map_id, "warp": warp_id},
            "operations": len(ops),
            "flags_on": sum(1 for v in states[name]["flag"].values() if v),
            "derived_from": spec["parent"],
            "validated_forward_to": spec["validate_against"],
            "writes": applied,
        })
        print(f"derived {name}: {applied} forward writes from {spec['parent']} "
              f"(validated against {spec['validate_against']})", flush=True)
    # Register the derived entries in index.json so tests and consumers that read
    # PresetGames() see them. All existing played entries stay untouched.
    index_path = ROOT / "registry" / "presets" / "index.json"
    index_doc = load(index_path)
    index_doc["presets"] = [p for p in index_doc["presets"]
                            if not p["name"].startswith("ss-derived-")] + entries
    index_text = json.dumps(index_doc, indent=1) + "\n"
    if index_path.read_text(encoding="utf-8") != index_text:
        index_path.write_text(index_text, encoding="utf-8")
    reg.presets = [p for p in reg.presets if not p["name"].startswith("ss-derived-")] + entries
    return entries




# ---------------------------------------------------------------------------
# SoulSilver scenes staged from forward-derived SS checkpoints (no HG donor).
# ---------------------------------------------------------------------------

# (badge id, phase, derived base, extra decomp citations, note)
SS_DERIVED_GYM_PHASES = [
    (2, "after", "ss-derived-03-plain",
     ["scr_seq_0886_T25GYM0101.s:126-137 (Plain badge and TM45)",
      "scr_seq_0092_D36R0101.s:1293-1296 (Ilex Forest Cut)",
      "scr_seq_0866_T23.s:126 (Azalea rival win)"],
     "Derived SS 3-badge checkpoint after Whitney, composed forward from ss-02-badges."),
    (3, "before", "ss-derived-03-plain",
     ["scr_seq_0695_T27GYM0101_hdr.s:14 (VAR_UNK_4079 == 0 ejects the player)",
      "scr_seq_0922_T27GYM0101.s:72 (entering Burned Tower sets VAR_UNK_4079 = 1)",
      "scr_seq_0024_D18R0102.s:134 (the beasts fleeing sets VAR_UNK_4079 = 2)"],
     "The derived 3-badge base holds VAR_UNK_4079 = 1, past the gym's ejection "
     "gate and before the Burned Tower completion; clears Morty's hide flag."),
    (4, "after", "ss-derived-05-storm",
     ["scr_seq_0877_T24GYM0101.s:35-38,41-49 (Storm badge, Chuck's trainers, TM01)",
      "scr_seq_0875_T24.s:39-41 (Cianwood Fly HM02)"],
     "Derived SS 5-badge checkpoint after Chuck, composed forward from ss-04-badges."),
    (5, "before", "ss-derived-05-storm",
     ["scr_seq_0066_D27R0107.s:105-108 (lighting the Lighthouse clears FLAG_HIDE_JASMINE_IN_GYM)",
      "scr_seq_0913_T26GYM0101.s:23 (gym init also clears Jasmine's hide flag)"],
     "Clears Jasmine's hide flag to put her in the gym; the Lighthouse must be lit first."),
    (5, "after", "ss-derived-06-mineral",
     ["scr_seq_0913_T26GYM0101.s:135-150 (Mineral badge and TM23)",
      "scr_seq_0066_D27R0107.s:104-113 (Lighthouse completion)",
      "scr_seq_0911_T26.s:24-32 (Rocket takeover begins after the sixth badge)"],
     "Derived SS 6-badge checkpoint after Jasmine, composed forward from ss-derived-05-storm."),
    (6, "before", "ss-derived-06-hq",
     ["scr_seq_0090_D35R0103.s:694,710-715 (Rocket HQ clear and HM05)",
      "scr_seq_0932_T28GYM0101.s:87-93 (Glacier badge and takeover transition)"],
     "Derived SS 6-badge checkpoint after Rocket HQ clears, before Pryce (Glacier)."),
]


def make_ss_derived_gym_scenes(reg: Registry) -> list[dict]:
    scenes = []
    for badge_id, phase, base, extra_sources, note in SS_DERIVED_GYM_PHASES:
        badge = reg.badges[badge_id]
        gym_sym = GYM_MAPS[badge_id]
        m = reg.by_symbol[gym_sym]
        zone_stem = Path(m["zone_event_file"]).stem.split("_", 1)[-1]
        objs = zone_objects(m["zone_event_file"])
        leaders = [o for o in objs if o.get("spriteId", "").startswith("SPRITE_GSLEADER")
                   and o.get("eventFlag") not in (None, "FLAG_NOTHING")]
        if len(leaders) > 1:
            pref = [o for o in leaders if zone_stem in (o.get("scriptId") or "")]
            leaders = pref or leaders
        leader = leaders[0]
        warp, wx, wy = warp_tile(m)
        hide = leader["eventFlag"]
        mask_j = (1 << (badge_id + (1 if phase == "after" else 0))) - 1
        preset = next(p for p in reg.presets if p["name"] == base)
        if preset["game"] != "SS":
            raise SystemExit(f"gym-ss-{badge_id + 1:02d}-{badge['name'].lower()}-{phase}: {base} is not SS")
        ops = ([{"op": "flag.set", "id": reg.fid(hide), "value": False}]
               if phase == "before" else []) + [{"op": "location.warp", "map": m["map_id"], "warp": warp}]
        sources = [
            f"registry/hgss-us.badge-rules.json badge {badge_id} {badge['name']} ({badge['script']})",
            f"{m['zone_event_file']} objects[] {leader['spriteId']} at ({leader['x']},{leader['z']}) flag {hide} script {leader.get('scriptId')}",
            f"registry/hgss-us.warp-spawns.json map {m['map_id']} {gym_sym} warp {warp} tile ({wx},{wy})",
            f"registry/presets/{base}.json (forward-derived SoulSilver checkpoint from {preset['derived_from']})",
        ] + extra_sources
        scenes.append({
            "id": f"gym-ss-{badge_id + 1:02d}-{badge['name'].lower()}-{phase}",
            "title": f"{gym_sym} ({LEADERS[badge_id]}), {phase} the badge (SoulSilver)",
            "kind": "gym", "game": "SS", "base_preset": base,
            "badges": {"johto": mask_j, "kanto": 0},
            "ops": ops,
            "expect": {"map": m["map_id"], "warp": warp, "x": wx, "y": wy,
                       "badges_johto": mask_j, "badges_kanto": 0,
                       "flags_on": [], "flags_off": [hide] if phase == "before" else []},
            "actor": {"sprite": leader["spriteId"], "x": leader["x"], "z": leader["z"],
                      "script": leader.get("scriptId"), "hide_flag": hide},
            "sources": sources,
            "note": note,
        })
    return scenes


def _ss_derived_op(reg: Registry, kind: str, name: str, value):
    if kind == "flag":
        return {"op": "flag.set", "id": reg.fid(name), "value": value}
    if kind == "var":
        return {"op": "variable.set", "id": reg.vid(name), "value": value}
    if kind == "item":
        return {"op": "inventory.quantity.set", "item": reg.iid(name), "quantity": value}
    raise SystemExit(f"unknown SS derived op kind {kind}")


# Each spec is source-backed by its own decomp citations, a real warp arrival, and
# where a story actor exists, a verified zone-event object. No avatar bits, Roam,
# Rotom appliance forms, or HG-only donor states are modeled.
SS_DERIVED_SPEC_SCENES = [
    {
        "id": "event-ss-mr-pokemon", "title": "Route 30, Mr. Pokemon's house (SoulSilver)",
        "kind": "event", "base": "ss-derived-00-elms-chain", "map": "MAP_ROUTE_30_MR_POKEMON_HOUSE",
        "actor": ("SPRITE_OOKIDO", 8, 7, "FLAG_HIDE_MR_POKEMONS_HOUSE_OAK"),
        "sources": [
            "scr_seq_0843_T20R0101.s:726-767 (rival named, Elm sends the player to Mr. Pokemon, VAR_SCENE_MR_POKEMONS_HOUSE = 2)",
            "scr_seq_0850_T21.s:504,507 (Cherrygrove guide gent and VAR_SCENE_CHERRYGROVE_CITY_OW = 2)",
            "scr_seq_0229_R30R0201.s:239-271 (Oak gives the Pokedex and hides himself)",
            "139_R30R0201.json objects[] SPRITE_OOKIDO at (8,7) on FLAG_HIDE_MR_POKEMONS_HOUSE_OAK",
        ],
        "note": "Forward from the played 0-badge SS starter through the named-rival lab chain; Oak is still in the house and VAR_SCENE_MR_POKEMONS_HOUSE = 2.",
    },
    {
        "id": "event-ss-cherrygrove-rival", "title": "Cherrygrove City (first rival battle, SoulSilver)",
        "kind": "event", "base": "ss-derived-00-pokedex", "map": "MAP_CHERRYGROVE",
        "ops": [("flag", "FLAG_HIDE_CHERRYGROVE_RIVAL", False)],
        "actor": ("SPRITE_GSRIVEL", 575, 384, "FLAG_HIDE_CHERRYGROVE_RIVAL"),
        "sources": [
            "scr_seq_0229_R30R0201.s:240,266-268 (Pokedex, VAR_SCENE_CHERRYGROVE_CITY_OW = 3, rival shown)",
            "064_T21.json objects[] SPRITE_GSRIVEL at (575,384) on FLAG_HIDE_CHERRYGROVE_RIVAL; coord (575,398) 1x4 while VAR_SCENE_CHERRYGROVE_CITY_OW == 3",
            "scr_seq_0850_T21.s:535-613 (TRAINER_PASSERBY_BOY_2/3 and the win sets VAR_SCENE_CHERRYGROVE_CITY_OW = 4 and hides the rival)",
        ],
        "note": "State + spawn from the derived post-Mr. Pokemon checkpoint; the rival's own coord starts the battle on entry.",
    },
    {
        "id": "event-ss-sudowoodo", "title": "Route 36 (Sudowoodo, SoulSilver)",
        "kind": "event", "base": "ss-02-badges", "map": "MAP_ROUTE_36",
        "ops": [("flag", "FLAG_CAUGHT_SUDOWOODO", False),
                ("flag", "FLAG_HIDE_ROUTE_36_SUDOWOODO", False)],
        "actor": ("SPRITE_USOKKY", 415, 246, "FLAG_HIDE_ROUTE_36_SUDOWOODO"),
        "sources": [
            "037_R36.json objects[] SPRITE_USOKKY at (415,246) on FLAG_HIDE_ROUTE_36_SUDOWOODO, script _EV_scr_seq_R36_000 + 1",
            "scr_seq_0243_R36.s:39,155,442 (the win sets FLAG_HIDE_ROUTE_36_SUDOWOODO and FLAG_CAUGHT_SUDOWOODO)",
            "registry/presets/ss-02-badges.json (played 2-badge SS base, before both flags)",
        ],
        "note": "The played 2-badge SS base is before Sudowoodo; the encounter is a static object on Route 36.",
    },
    {
        "id": "event-ss-burned-tower", "title": "Burned Tower B1F (the beasts flee, SoulSilver)",
        "kind": "event", "base": "ss-derived-03-plain", "map": "MAP_BURNED_TOWER_B1F",
        "expect_flags_off": ["FLAG_HIDE_BURNED_TOWER_B1F_RAIKOU",
                             "FLAG_HIDE_BURNED_TOWER_B1F_ENTEI",
                             "FLAG_HIDE_BURNED_TOWER_B1F_SUICUNE"],
        "actor": ("SPRITE_FOLLOWER_MON_STATIC_RAIKOU", 14, 14, "FLAG_HIDE_BURNED_TOWER_B1F_RAIKOU"),
        "sources": [
            "204_D18R0102.json objects[] three beast sprites at (14,14),(16,14),(15,16); coord (20,16) 1x2 while VAR_UNK_40A1 == 0",
            "scr_seq_0024_D18R0102.s:23-73 (the beasts appear, then the cutscene hides them and creates the roamers)",
            "scr_seq_0024_D18R0102.s:125-136 (Eusine leaves, VAR_UNK_4076 = 1, VAR_UNK_4079 = 2)",
            "registry/presets/ss-derived-03-plain.json (3-badge SS base, VAR_UNK_40A1 = 0, beast hide flags clear)",
        ],
        "note": "Pre-cutscene state: Raikou, Entei, and Suicune are visible on their B1F tiles and VAR_UNK_40A1 is 0; this scene does not model their roaming state.",
    },
    {
        "id": "event-ss-rival-burned-tower", "title": "Burned Tower 1F (rival battle, SoulSilver)",
        "kind": "event", "base": "ss-derived-03-plain", "map": "MAP_BURNED_TOWER_1F", "warp": 1,
        "ops": [("flag", "FLAG_HIDE_BURNED_TOWER_1F_RIVAL", False),
                ("var", "VAR_UNK_40A6", 0)],
        "actor": ("SPRITE_GSRIVEL", 23, 14, "FLAG_HIDE_BURNED_TOWER_1F_RIVAL"),
        "sources": [
            "scr_seq_0023_D18R0101.s:13-35 (SILVER_8/11/4 by starter choice)",
            "scr_seq_0023_D18R0101.s:53-57 (the win sets FLAG_HIDE_BURNED_TOWER_1F_RIVAL and VAR_UNK_40A6 = 1)",
            "005_D18R0101.json objects SPRITE_GSRIVEL at (23,14); coord (22,19) while VAR_UNK_40A6 == 0",
            "registry/presets/ss-derived-03-plain.json (3-badge SS base before the tower events)",
        ],
        "note": "Warp 1 is the arrival from B1F, three tiles north of the rival's coord trigger.",
    },
    {
        "id": "event-ss-burned-tower-suicune", "title": "Burned Tower B1F (static Suicune, SoulSilver)",
        "kind": "event", "base": "ss-derived-03-plain", "map": "MAP_BURNED_TOWER_B1F",
        "ops": [("flag", "FLAG_HIDE_BURNED_TOWER_B1F_RAIKOU", True),
                ("flag", "FLAG_HIDE_BURNED_TOWER_B1F_ENTEI", True),
                ("flag", "FLAG_HIDE_BURNED_TOWER_B1F_SUICUNE", True),
                ("var", "VAR_UNK_4079", 2),
                ("var", "VAR_UNK_4076", 1),
                ("var", "VAR_UNK_40A1", 1),
                ("flag", "FLAG_UNK_247", True),
                ("flag", "FLAG_HIDE_BURNED_TOWER_STATIC_SUICUNE", False)],
        "actor": ("SPRITE_FOLLOWER_MON_STATIC_SUICUNE", 14, 6, "FLAG_HIDE_BURNED_TOWER_STATIC_SUICUNE"),
        "sources": [
            "scr_seq_0024_D18R0102.s:71-73,125-136 (the fleeing cutscene hides the three beasts and sets VAR_UNK_40A1 = 1, VAR_UNK_4076 = 1, VAR_UNK_4079 = 2)",
            "scr_seq_0024_D18R0102.s:240-247 (the static level 40 Suicune encounter on FLAG_ENGAGING_STATIC_POKEMON)",
            "scr_seq_0825_T10R0701.s:162-165 (the post-League script re-clears FLAG_HIDE_BURNED_TOWER_STATIC_SUICUNE when VAR_SCENE_ROUTE_25 == 3)",
            "204_D18R0102.json objects[] SPRITE_FOLLOWER_MON_STATIC_SUICUNE at (14,6) on FLAG_HIDE_BURNED_TOWER_STATIC_SUICUNE",
        ],
        "note": "Post-flee, pre-capture static Suicune in Burned Tower B1F. The three roaming beasts are left hidden; only the static encounter is staged.",
    },
    {
        "id": "event-ss-olivine-lighthouse", "title": "Olivine Lighthouse light room (Jasmine, SoulSilver)",
        "kind": "event", "base": "ss-derived-05-storm", "map": "MAP_OLIVINE_LIGHTHOUSE_LIGHT_ROOM",
        "ops": [("var", "VAR_SCENE_LIGHTHOUSE_JASMINE", 1),
                ("flag", "FLAG_UNK_1D8", True),
                ("flag", "FLAG_GOT_SECRETPOTION", True),
                ("item", "ITEM_SECRETPOTION", 1)],
        "actor": ("SPRITE_GSLEADER6", 7, 8, "FLAG_UNK_1D7"),
        "sources": [
            "scr_seq_0881_T24R0501.s:12,40 (Cianwood pharmacy sells ITEM_SECRETPOTION and sets FLAG_GOT_SECRETPOTION)",
            "scr_seq_0066_D27R0107.s:29-59 (VAR_SCENE_LIGHTHOUSE_JASMINE == 0 opens the light room and sets var 1 and FLAG_UNK_1D8)",
            "scr_seq_0066_D27R0107.s:86-113 (restoring the light sets VAR_SCENE_LIGHTHOUSE_JASMINE = 2 and clears FLAG_HIDE_JASMINE_IN_GYM)",
            "211_D27R0107.json objects[] SPRITE_GSLEADER6 at (7,8) on FLAG_UNK_1D7",
        ],
        "note": "State + spawn with the Secret Potion in the bag and Jasmine waiting in the light room; var 1 is forward from the 5-badge base's 0 and below the 6-badge base's 3.",
    },
    {
        "id": "event-ss-cianwood-pharmacy", "title": "Cianwood City (Secret Potion pharmacy, SoulSilver)",
        "kind": "event", "base": "ss-derived-05-storm", "map": "MAP_CIANWOOD_PHARMACY",
        "actor": ("SPRITE_SUNGLASSES", 5, 5, None),
        "sources": [
            "scr_seq_0881_T24R0501.s:11-40 (GoToIfUnset FLAG_GOT_SECRETPOTION / VAR_SCENE_LIGHTHOUSE_JASMINE == 1, then gives ITEM_SECRETPOTION and sets FLAG_GOT_SECRETPOTION)",
            "219_T24R0501.json objects[] SPRITE_SUNGLASSES at (5,5), script _EV_scr_seq_T24R0501_000 + 1",
            "registry/presets/ss-derived-05-storm.json (5-badge SS base, FLAG_GOT_SECRETPOTION clear)",
        ],
        "note": "State + spawn in the Cianwood pharmacy with the Lighthouse errand armed; the derived 5-badge base is before the Secret Potion.",
    },
    {
        "id": "event-ss-rocket-hq", "title": "Team Rocket HQ B1F (Mahogany, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_TEAM_ROCKET_HEADQUARTERS_B1F",
        "actor": ("SPRITE_ROCKETM", 34, 1, "FLAG_UNK_1E8"),
        "sources": [
            "scr_seq_0349_D35R0101_hdr.s:9-16 (OnResume and OnLoad scripts gate the B1F grunts)",
            "scr_seq_0088_D35R0101.s:20-67 (VAR_UNK_40AC 3 / 8 gates Giovanni, Petrel and Ariana hide flags)",
            "233_D35R0102.json objects[] SPRITE_ROCKETM at (34,1) on FLAG_UNK_1E8; coords gate VAR_UNK_40AD/40AE/40AF/40B0/40B1",
            "registry/presets/ss-derived-06-mineral.json (6-badge SS base, VAR_UNK_40AC = 0, FLAG_ROCKET_HIDEOUT_CLEARED clear)",
        ],
        "note": "Arrival at the Mahogany Rocket Hideout before the B3F clear; state + spawn from the derived 6-badge takeover checkpoint.",
    },
    {
        "id": "event-ss-rocket-hq-b2f-lance", "title": "Rocket HQ B2F (Lance before Ariana, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_TEAM_ROCKET_HEADQUARTERS_B2F",
        "ops": [("var", "VAR_UNK_40AC", 3),
                ("flag", "FLAG_UNK_1E5", False)],
        "actor": ("SPRITE_WATARU", 15, 24, "FLAG_UNK_1E5"),
        "sources": [
            "scr_seq_0090_D35R0103.s:321,393 (VAR_UNK_40AC == 3 shows Lance, 8 hides him and shows Ariana)",
            "scr_seq_0088_D35R0101.s:60-61 (at VAR_UNK_40AC == 8 FLAG_UNK_1E5 and Ariana's hide flag are set)",
            "234_D35R0103.json objects[] SPRITE_WATARU at (15,24) on FLAG_UNK_1E5",
        ],
        "note": "VAR_UNK_40AC = 3 is the checkpoint before the Ariana battle in B2F; Lance is still present and Ariana is hidden.",
    },
    {
        "id": "event-ss-rocket-hq-b2f-ariana", "title": "Rocket HQ B2F (Executive Ariana, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_TEAM_ROCKET_HEADQUARTERS_B2F",
        "ops": [("var", "VAR_UNK_40AC", 8),
                ("flag", "FLAG_UNK_1E5", True),
                ("flag", "FLAG_HIDE_ROCKET_HIDEOUT_B2F_ARIANA", False)],
        "actor": ("SPRITE_RKANBUW", 32, 30, "FLAG_HIDE_ROCKET_HIDEOUT_B2F_ARIANA"),
        "sources": [
            "scr_seq_0088_D35R0101.s:55-62 (VAR_UNK_40AC == 8 sets FLAG_UNK_1E5 and hides Lance/Ariana flags on load)",
            "scr_seq_0090_D35R0103.s:321,393,442 (the B2F transition shows Ariana at var 8, hides her at 9)",
            "234_D35R0103.json objects[] SPRITE_RKANBUW at (32,30) on FLAG_HIDE_ROCKET_HIDEOUT_B2F_ARIANA",
        ],
        "note": "Forward from the derived 6-badge base: the var-8 checkpoint shows Ariana after Lance has stepped aside.",
    },
    {
        "id": "event-ss-rocket-hq-b3f-lance", "title": "Rocket HQ B3F (Lance and Dragonite, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_TEAM_ROCKET_HEADQUARTERS_B3F", "warp": 0,
        "ops": [("flag", "FLAG_HIDE_ROCKET_HIDEOUT_B3F_LANCE", False)],
        "actor": ("SPRITE_WATARU", 46, 26, "FLAG_HIDE_ROCKET_HIDEOUT_B3F_LANCE"),
        "sources": [
            "scr_seq_0091_D35R0104.s:62-64 (the transition hides Lance and advances VAR_UNK_40AC to 1)",
            "scr_seq_0088_D35R0101.s:64-67 (the B1F load clears Lance's hide flag and sets Petrel's at VAR_UNK_40AC == 3)",
            "235_D35R0104.json objects[] SPRITE_WATARU at (46,26) on FLAG_HIDE_ROCKET_HIDEOUT_B3F_LANCE",
        ],
        "note": "Warp 0 is the B2F arrival; Lance's hide flag is cleared to stage the cutscene before Giovanni.",
    },
    {
        "id": "event-ss-rocket-hq-b3f-giovanni", "title": "Rocket HQ B3F (Giovanni, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_TEAM_ROCKET_HEADQUARTERS_B3F", "warp": 1,
        "ops": [("var", "VAR_UNK_40AC", 1),
                ("flag", "FLAG_HIDE_ROCKET_HIDEOUT_B3F_GIOVANNI", False)],
        "actor": ("SPRITE_SAKAKI", 21, 7, "FLAG_HIDE_ROCKET_HIDEOUT_B3F_GIOVANNI"),
        "sources": [
            "scr_seq_0091_D35R0104.s:62-64 (the Lance script sets VAR_UNK_40AC = 1)",
            "scr_seq_0091_D35R0104.s:121,199 (var 6 after Giovanni, 3 at the door checkpoint)",
            "235_D35R0104.json objects[] SPRITE_SAKAKI at (21,7) on FLAG_HIDE_ROCKET_HIDEOUT_B3F_GIOVANNI",
        ],
        "note": "The post-Lance checkpoint before Petrel's reveal; Giovanni's hide flag is cleared for the confrontation.",
    },
    {
        "id": "event-ss-petrel-rocket-hq", "title": "Rocket HQ B3F (Petrel and Giovanni, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_TEAM_ROCKET_HEADQUARTERS_B3F", "warp": 1,
        "ops": [("var", "VAR_UNK_40AC", 3),
                ("flag", "FLAG_TRAINER_TEAM_ROCKET_F_GRUNT_5", True),
                ("flag", "FLAG_TRAINER_TEAM_ROCKET_GRUNT_19", True)],
        "expect_flags_on": ["FLAG_HIDE_ROCKET_HIDEOUT_B3F_PETREL"],
        "sources": [
            "scr_seq_0091_D35R0104.s:18-25 (the transition steps 0/1 to 2 once the two corridor grunts are beaten)",
            "scr_seq_0091_D35R0104.s:198 (VAR_UNK_40AC = 3 at the door checkpoint)",
            "scr_seq_0091_D35R0104.s:246-285 (coord cutscene: Giovanni moves, Petrel is revealed, PETREL_2 battles at 285)",
            "scr_seq_0091_D35R0104.s:427-428 (_004's door object requires both trainer flags before it moves west)",
            "235_D35R0104.json coords (23,12) 2x1 while VAR_UNK_40AC == 3; SPRITE_RKANBUM2 at (21,7) FLAG_HIDE_ROCKET_HIDEOUT_B3F_PETREL",
        ],
        "note": "Petrel stays hidden until the cutscene shows him; the save carries the checkpoint variable and the two grunt flags that gate the door.",
    },
    {
        "id": "event-ss-radio-tower", "title": "Goldenrod Radio Tower 1F (takeover, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_GOLDENROD_RADIO_TOWER_1F",
        "actor": ("SPRITE_ROCKETM", 23, 5, "FLAG_HIDE_ROCKET_TAKEOVER_6"),
        "sources": [
            "scr_seq_0290_D23R0101_hdr.s:9 (OnTransition runs scr_seq_D23R0101_008)",
            "scr_seq_0029_D23R0101.s:21-49 (the transition sets hide flags 6 and 2 and clears hide flag 6 at VAR_SCENE_ROCKET_TAKEOVER == 2)",
            "109_D23R0101.json objects[] SPRITE_ROCKETM at (23,5) on FLAG_HIDE_ROCKET_TAKEOVER_6",
            "scr_seq_0911_T26.s:24-26 (the 6-badge takeover sets VAR_SCENE_ROCKET_TAKEOVER = 2 and FLAG_ROCKET_TAKEOVER_ACTIVE)",
        ],
        "note": "State + spawn at the start of the takeover (var 2, before the 1F rival removes the Rocket disguise); the map's own transition reveals the Rocket at the stairs.",
    },
    {
        "id": "event-ss-radio-tower-2f", "title": "Goldenrod Radio Tower 2F (Rocket grunts, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_GOLDENROD_RADIO_TOWER_2F",
        "actor": ("SPRITE_ROCKETM", 13, 5, "FLAG_HIDE_ROCKET_TAKEOVER_1"),
        "sources": [
            "scr_seq_0030_D23R0102.s:21-32 (the 2F transition sets FLAG_HIDE_ROCKET_TAKEOVER_1 and clears it at VAR_SCENE_ROCKET_TAKEOVER == 4)",
            "179_D23R0102.json objects[] SPRITE_ROCKETM at (13,5) on FLAG_HIDE_ROCKET_TAKEOVER_1",
            "registry/presets/ss-derived-06-mineral.json (var 2 and FLAG_HIDE_ROCKET_TAKEOVER_1 clear)",
        ],
        "note": "State + spawn with the takeover active and the 2F Rocket grunts visible from the transition's hide-flag clear.",
    },
    {
        "id": "event-ss-radio-tower-3f", "title": "Goldenrod Radio Tower 3F (Rocket grunts, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_GOLDENROD_RADIO_TOWER_3F",
        "actor": ("SPRITE_ROCKETM", 9, 5, "FLAG_HIDE_ROCKET_TAKEOVER_1"),
        "sources": [
            "scr_seq_0031_D23R0103.s:19-23 (the 3F transition sets FLAG_HIDE_ROCKET_TAKEOVER_1 and clears it at VAR_SCENE_ROCKET_TAKEOVER == 4)",
            "180_D23R0103.json objects[] SPRITE_ROCKETM at (9,5) on FLAG_HIDE_ROCKET_TAKEOVER_1",
            "scr_seq_0031_D23R0103.s:120,136 (the Card Key gates the elevator doors)",
        ],
        "note": "State + spawn with the 3F Rocket grunts visible; the Card Key is not held in this pre-4F checkpoint.",
    },
    {
        "id": "event-ss-kimono-dance", "title": "Ecruteak Dance Theater (before the Kimono Girls, SoulSilver)",
        "kind": "event", "base": "ss-07-badges", "map": "MAP_ECRUTEAK_DANCE_THEATER",
        "expect_flags_on": ["FLAG_HIDE_DANCE_STUDIO_KIMONO_GIRLS"],
        "sources": [
            "scr_seq_0701_T27R0501_hdr.s:12-14 (VAR_UNK_410C == 4 runs the frame-table cutscene)",
            "scr_seq_0920_T27.s:121-123 (Ecruteak's rival cutscene sets VAR_UNK_410C = 4 and shows the dancers)",
            "scr_seq_0928_T27R0501.s:807-816,863-867 (SS chain gives ITEM_TIDAL_BELL, sets FLAG_UNK_104 and ends at VAR_UNK_410C = 6)",
            "083_T27R0501.json five SPRITE_DANCER objects on FLAG_HIDE_DANCE_STUDIO_KIMONO_GIRLS",
        ],
        "note": "State + spawn from ss-07-badges (VAR_UNK_410C = 3, dancers hidden), before the Ecruteak rival arms the Kimono chain with var 4.",
    },
    {
        "id": "event-ss-rival-ecruteak", "title": "Ecruteak City (rival arms the Kimono chain, SoulSilver)",
        "kind": "event", "base": "ss-07-badges", "map": "MAP_ECRUTEAK",
        "ops": [("var", "VAR_UNK_4079", 4),
                ("var", "VAR_UNK_410C", 4),
                ("flag", "FLAG_HIDE_DANCE_STUDIO_KIMONO_GIRLS", False),
                ("flag", "FLAG_UNK_241", True)],
        "actor": ("SPRITE_GSRIVEL", 397, 173, "FLAG_HIDE_ECRUTEAK_RIVAL"),
        "sources": [
            "scr_seq_0920_T27.s:79-125 (the Ecruteak rival cutscene hides the rival, sets VAR_UNK_4079 = 4, VAR_UNK_410C = 4, clears FLAG_HIDE_DANCE_STUDIO_KIMONO_GIRLS and sets FLAG_UNK_241)",
            "075_T27.json objects[] SPRITE_GSRIVEL at (397,173) on FLAG_HIDE_ECRUTEAK_RIVAL",
            "scr_seq_0701_T27R0501_hdr.s:12-14 (VAR_UNK_410C == 4 runs the Dance Theater frame-table cutscene)",
        ],
        "note": "Forward from ss-07-badges (VAR_UNK_4079 = 2, VAR_UNK_410C = 3); this cutscene is what arms event-ss-kimono-battles.",
    },
    {
        "id": "event-ss-national-park-bug-contest", "title": "National Park (Bug Catching Contest, SoulSilver)",
        "kind": "event", "base": "ss-04-badges", "map": "MAP_NATIONAL_PARK_BUG_CATCHING_CONTEST",
        "ops": [("flag", "FLAG_WON_THIS_BUG_CONTEST", False)],
        "actor": ("SPRITE_GSBOY3", 51, 55, "FLAG_HIDE_BUG_CONTESTANT_BUG_CATCHER_DON"),
        "sources": [
            "scr_seq_0151.s:303-308 (the contest judges set or clear FLAG_WON_THIS_BUG_CONTEST)",
            "scr_seq_0151.s:411 (GoToIfSet FLAG_WON_THIS_BUG_CONTEST gates the prize branch)",
            "440_D22R0102.json objects[] SPRITE_GSBOY3 at (51,55) on FLAG_HIDE_BUG_CONTESTANT_BUG_CATCHER_DON, script std_bug_contest_don_during",
        ],
        "note": "State + spawn before winning the Bug Catching Contest; ss-04-badges holds FLAG_WON_THIS_BUG_CONTEST clear.",
    },
    {
        "id": "event-ss-lake-of-rage-lance", "title": "Lake of Rage (Lance gives HM05, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-mineral", "map": "MAP_LAKE_OF_RAGE",
        "ops": [("flag", "FLAG_HIDE_LAKE_OF_RAGE_LANCE", False),
                ("item", "ITEM_HM05", 1)],
        "actor": ("SPRITE_WATARU", 528, 83, "FLAG_HIDE_LAKE_OF_RAGE_LANCE"),
        "sources": [
            "scr_seq_0938_T29.s:138,326-357 (Lance is shown after the red Gyarados and hidden once he leaves with ITEM_HM05)",
            "085_T29.json objects[] SPRITE_WATARU at (528,83) on FLAG_HIDE_LAKE_OF_RAGE_LANCE",
            "registry/presets/ss-derived-06-mineral.json (post-Gyarados 6-badge SS base without HM05)",
        ],
        "note": "State + spawn with Lance still at the lake and HM05 not yet removed; HM05 is granted by the same cutscene.",
    },
    {
        "id": "event-ss-route-39-lt-surge", "title": "Route 39 (Lt. Surge after Rocket HQ, SoulSilver)",
        "kind": "event", "base": "ss-derived-06-hq", "map": "MAP_ROUTE_39",
        "ops": [("flag", "FLAG_HIDE_ROUTE_39_LT_SURGE", False)],
        "actor": ("SPRITE_GSLEADER9", 263, 188, "FLAG_HIDE_ROUTE_39_LT_SURGE"),
        "sources": [
            "scr_seq_0249_R39.s:53,59,69 (the Route 39 gate shows Lt. Surge after FLAG_ROCKET_HIDEOUT_CLEARED and hides him after the battle)",
            "040_R39.json objects[] SPRITE_GSLEADER9 at (263,188) on FLAG_HIDE_ROUTE_39_LT_SURGE",
            "registry/presets/ss-derived-06-hq.json (6-badge SS base with FLAG_ROCKET_HIDEOUT_CLEARED set)",
        ],
        "note": "Post-Rocket HQ Route 39 encounter; the derived HQ-clear base satisfies the gate.",
    },
    {
        "id": "event-ss-elm-ss-ticket", "title": "New Bark Town, Elm's lab (S.S. Ticket, SoulSilver)",
        "kind": "event", "base": "ss-08-badges", "map": "MAP_NEW_BARK_ELMS_LAB_1F",
        "actor": ("SPRITE_DOCTOR", 6, 5, "FLAG_HIDE_ELMS_LAB_ELM"),
        "sources": [
            "scr_seq_0843_T20R0101.s:289,355,396 (the 8-badge Elm branch sets FLAG_GOT_SS_TICKET_FROM_ELM)",
            "058_T20R0101.json objects[] SPRITE_DOCTOR at (6,5) on FLAG_HIDE_ELMS_LAB_ELM",
            "registry/presets/ss-08-badges.json (played 8-badge SS base)",
        ],
        "note": "State + spawn at Elm's lab after the eighth badge, distinct from the 0-badge starter visit.",
    },
    {
        "id": "event-ss-violet-elms-egg", "title": "Violet City Pokemart (Elm's egg, SoulSilver)",
        "kind": "event", "base": "ss-01-badges", "map": "MAP_VIOLET_POKEMART",
        "ops": [("flag", "FLAG_GOT_EGG_FROM_ELMS_ASSISTANT", True)],
        "actor": ("SPRITE_ASSISTANTM", 6, 8, "FLAG_HIDE_VIOLET_SHOP_LAB_AIDE"),
        "sources": [
            "scr_seq_0858_T22FS0101.s:54 (Elm's assistant gives the egg and sets FLAG_GOT_EGG_FROM_ELMS_ASSISTANT)",
            "152_T22FS0101.json objects[] SPRITE_ASSISTANTM at (6,8) on FLAG_HIDE_VIOLET_SHOP_LAB_AIDE",
            "registry/presets/ss-01-badges.json (played 1-badge SS base, egg flag clear)",
        ],
        "note": "Forward from the played 1-badge SS base; the Violet Mart delivery is the first post-Zephyr errand.",
    },
    {
        "id": "event-ss-ss-aqua-departure", "title": "Olivine Port (boarding the S.S. Aqua, SoulSilver)",
        "kind": "event", "base": "ss-champion", "map": "MAP_SS_AQUA_OLIVINE_PORT_EXTERIOR",
        "ops": [("var", "VAR_SCENE_SS_AQUA", 6)],
        "sources": [
            "scr_seq_0843_T20R0101.s:396 (Elm gives ITEM_S_S__TICKET and sets FLAG_GOT_SS_TICKET_FROM_ELM)",
            "scr_seq_0156_P01R0301.s:20,89,116 (the S.S. Aqua boarding scripts branch on FLAG_BOAT_ARRIVED)",
            "scr_seq_0161_P01R0306.s:76,80 (arrival sets VAR_SCENE_SS_AQUA = 6 / VAR_UNK_40CB and FLAG_BOAT_ARRIVED)",
            "301_P01R0102.json (Olivine port warps)",
        ],
        "note": "Forward from ss-champion (ticket held, FLAG_BOAT_ARRIVED clear); the arrival counterpart is event-ss-ss-aqua.",
    },
    {
        "id": "event-ss-ss-aqua", "title": "S.S. Aqua 1F (arrival in Kanto, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-4", "map": "MAP_SS_AQUA_1F",
        "actor": ("SPRITE_GSGENTLEMAN", 35, 14, "FLAG_UNK_215"),
        "sources": [
            "scr_seq_0161_P01R0306.s:76,80 (the voyage sets VAR_SCENE_SS_AQUA = 6 / VAR_UNK_40CB and FLAG_BOAT_ARRIVED)",
            "scr_seq_0158_P01R0303.s:202-205 (the arrival branch sets FLAG_BOAT_ARRIVED)",
            "278_P01R0301.json objects[] SPRITE_GSGENTLEMAN at (35,14) on FLAG_UNK_215",
        ],
        "note": "State + spawn on the S.S. Aqua after arrival; the derived 4-Kanto-badge base holds FLAG_BOAT_ARRIVED and VAR_SCENE_SS_AQUA = 6.",
    },
    {
        "id": "event-ss-rival-mount-moon", "title": "Mt. Moon (rival battle, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-4", "map": "MAP_MOUNT_MOON",
        "ops": [("flag", "FLAG_UNK_25C", False), ("var", "VAR_UNK_40F5", 0)],
        "actor": ("SPRITE_GSRIVEL", 10, 4, "FLAG_UNK_25C"),
        "spawn_after": (5, 4),
        "sources": [
            "scr_seq_0007_D02R0101.s:10-38 (SILVER_15/16/14)",
            "scr_seq_0007_D02R0101.s:50-56 (the win sets FLAG_UNK_25C and VAR_UNK_40F5 = 1)",
            "scr_seq_0268_D02R0101_hdr.s:10-12 (OnFrameTable runs scr_seq_D02R0101_000 while VAR_UNK_40F5 == 0)",
            "104_D02R0101.json objects SPRITE_GSRIVEL at (10,4) FLAG_UNK_25C",
            "scr_seq_0007_D02R0101.s:16,70-73 (the cutscene applies _00DC: Delay8 4, WalkNormalEast)",
        ],
        "note": "Staged from the derived 4-Kanto-badge SS checkpoint, which holds FLAG_UNK_25C clear and VAR_UNK_40F5 = 0.",
    },
    {
        "id": "event-ss-oak-lab-postgame", "title": "New Bark Town, Elm's lab (Mt. Silver unlock, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-4", "map": "MAP_NEW_BARK_ELMS_LAB_1F",
        "ops": [("flag", "FLAG_UNLOCKED_MT_SILVER", True),
                ("flag", "FLAG_UNLOCKED_WEST_KANTO", True),
                ("flag", "FLAG_GOT_HM08", True),
                ("var", "VAR_UNK_4110", 2),
                ("var", "VAR_UNK_4121", 1),
                ("item", "ITEM_HM08", 1)],
        "actor": ("SPRITE_DOCTOR", 6, 5, "FLAG_HIDE_ELMS_LAB_ELM"),
        "sources": [
            "scr_seq_0743_T02GYM0101.s:65 (Blue's defeat sets VAR_UNK_4096 = 1)",
            "scr_seq_0741_T02.s:42-51 (Viridian sets FLAG_UNLOCKED_WEST_KANTO, VAR_UNK_4121 = 1, VAR_UNK_4096 = 2)",
            "scr_seq_0740_T01R0301.s:95-96,198-209 (Oak gives ITEM_HM08, sets VAR_UNK_4110 = 2, FLAG_UNLOCKED_MT_SILVER and FLAG_GOT_HM08)",
            "058_T20R0101.json objects[] SPRITE_DOCTOR at (6,5) on FLAG_HIDE_ELMS_LAB_ELM",
        ],
        "note": "The post-Blue Oak lab branch staged forward from the 4-Kanto-badge SS checkpoint; no badge or legendary capture is rolled back.",
    },
    {
        "id": "event-ss-embedded-tower", "title": "Embedded Tower (Oak's orb quest, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-4", "map": "MAP_EMBEDDED_TOWER_GROUDON_ROOM",
        "ops": [("var", "VAR_SCENE_EMBEDDED_TOWER", 0),
                ("item", "ITEM_RED_ORB", 1)],
        "sources": [
            "scr_seq_0133_D52R0101.s:20-26 (version 7/HG sets the Groudon hide flag; SS runs the orb check)",
            "scr_seq_0133_D52R0101.s:35-38 (HasItem ITEM_RED_ORB gates ClearFlag)",
            "scr_seq_0740_T01R0301.s:346 (Oak gives ITEM_JADE_ORB in the postgame lab)",
            "476_D52R0101.json (static Groudon object at 16,11)",
        ],
        "note": "Pre-summon Embedded Tower state on the SS Groudon route with the Red Orb in the bag; the Groudon battle itself is legendary-groudon.",
    },
    {
        "id": "event-ss-power-plant-restored", "title": "Route 10 Power Plant (restored, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-8", "map": "MAP_ROUTE_10_POWER_PLANT_REPAIRED",
        "ops": [("flag", "FLAG_RESTORED_POWER", True)],
        "sources": [
            "scr_seq_0196_R10R0202.s:54 (the machine sets FLAG_RESTORED_POWER)",
            "scr_seq_0191_R10.s:135 (GoToIfSet FLAG_RESTORED_POWER)",
            "421_R10R0201.json (repaired Power Plant warps)",
        ],
        "note": "Forward from the derived 16-badge SS checkpoint; restoring power is the Kanto machine quest that gates Zapdos's route.",
    },
    {
        "id": "event-ss-route-11-snorlax", "title": "Route 11 (Snorlax, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-8", "map": "MAP_ROUTE_11",
        "ops": [("flag", "FLAG_HIDE_ROUTE_11_SNORLAX", False),
                ("flag", "FLAG_SNORLAX_MEET", True)],
        "actor": ("SPRITE_KABIGON", 1354, 304, "FLAG_HIDE_ROUTE_11_SNORLAX"),
        "sources": [
            "scr_seq_0197_R11.s:20 (sets FLAG_HIDE_ROUTE_11_SNORLAX)",
            "scr_seq_0825_T10R0701.s:154-160 (the first Hall of Fame clears FLAG_HIDE_ROUTE_12_SNORLAX and FLAG_SNORLAX_MEET gates Snorlax encounters)",
            "016_R11.json objects[] SPRITE_KABIGON at (1354,304) on FLAG_HIDE_ROUTE_11_SNORLAX",
        ],
        "note": "Post-Hall-of-Fame Snorlax on Route 11; the derived 16-badge base has FLAG_SNORLAX_MEET clear and the hide flag set.",
    },
    {
        "id": "event-ss-route-12-snorlax", "title": "Route 12 (Snorlax, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-8", "map": "MAP_ROUTE_12",
        "ops": [("flag", "FLAG_HIDE_ROUTE_12_SNORLAX", False),
                ("flag", "FLAG_SNORLAX_MEET", True)],
        "actor": ("SPRITE_KABIGON", 1411, 306, "FLAG_HIDE_ROUTE_12_SNORLAX"),
        "sources": [
            "scr_seq_0199_R12.s:40 (sets FLAG_HIDE_ROUTE_12_SNORLAX)",
            "scr_seq_0825_T10R0701.s:154-160 (the first Hall of Fame clears FLAG_HIDE_ROUTE_12_SNORLAX)",
            "017_R12.json objects[] SPRITE_KABIGON at (1411,306) on FLAG_HIDE_ROUTE_12_SNORLAX",
        ],
        "note": "Post-Hall-of-Fame Snorlax on Route 12, staged from the derived 16-badge SS checkpoint.",
    },
    {
        "id": "event-ss-route-25-eusine", "title": "Route 25 (Eusine and Suicune approach, SoulSilver)",
        "kind": "event", "base": "ss-derived-kanto-8", "map": "MAP_ROUTE_25",
        "ops": [("var", "VAR_SCENE_ROUTE_25", 2),
                ("flag", "FLAG_HIDE_ROUTE_25_EUSINE", False)],
        "actor": ("SPRITE_MINAKI", 1409, 42, "FLAG_HIDE_ROUTE_25_EUSINE"),
        "sources": [
            "scr_seq_0216_R25.s:26,34-36 (VAR_SCENE_ROUTE_25 1 and 2 gate the Route 25 Eusine scenes)",
            "scr_seq_0216_R25.s:474,592 (sets VAR_SCENE_ROUTE_25 = 2 and 3)",
            "026_R25.json objects[] SPRITE_MINAKI at (1409,42) on FLAG_HIDE_ROUTE_25_EUSINE; coord (1418,40) while VAR_SCENE_ROUTE_25 == 1",
        ],
        "note": "The approach before legendary-suicune-ss (VAR_SCENE_ROUTE_25 = 3); forward from the derived 16-badge base's 0 and below ss-kanto-8's 3.",
    },
]


def make_ss_derived_spec_scenes(reg: Registry, specs: list[dict]) -> list[dict]:
    """Build SS event/legendary scenes from derived checkpoints with verified actors and warps."""
    presets = {p["name"]: p for p in reg.presets}
    scenes = []
    for spec in specs:
        sid, base = spec["id"], spec["base"]
        preset = presets.get(base)
        if preset is None or preset["game"] != "SS":
            raise SystemExit(f"{sid}: base preset {base} is missing or not SS")
        m = reg.by_symbol.get(spec["map"])
        if m is None:
            raise SystemExit(f"{sid}: no map {spec['map']}")
        warp = spec.get("warp", 0)
        _, wx, wy = warp_arrival(m, warp)
        ops: list[dict] = []
        on = list(spec.get("expect_flags_on", []))
        off = []
        want_vars, want_items = [], []
        for kind, name, value in spec.get("ops", []):
            ops.append(_ss_derived_op(reg, kind, name, value))
            if kind == "flag":
                (on if value else off).append(name)
            elif kind == "var":
                want_vars.append({"name": name, "value": value})
            elif kind == "item":
                want_items.append({"name": name, "quantity": value})
        off += spec.get("expect_flags_off", [])
        ops.append({"op": "location.warp", "map": m["map_id"], "warp": warp})
        actor = None
        if "actor" in spec:
            sprite, ax, az, hide = spec["actor"]
            objs = [o for o in zone_objects(m["zone_event_file"])
                    if o.get("spriteId") == sprite and o["x"] == ax and o["z"] == az]
            if not objs:
                raise SystemExit(f"{sid}: no {sprite} at ({ax},{az}) in {m['zone_event_file']}")
            actor = {"sprite": sprite, "x": ax, "z": az, "script": objs[0].get("scriptId"),
                     "hide_flag": hide}
        j, k = preset["badges_johto"], preset["badges_kanto"]
        expect = {"map": m["map_id"], "warp": warp, "x": wx, "y": wy,
                  "badges_johto": j, "badges_kanto": k,
                  "flags_on": on, "flags_off": off}
        if want_vars:
            expect["vars"] = want_vars
        if want_items:
            expect["items"] = want_items
        if "spawn_after" in spec:
            expect["spawn_after"] = {"x": spec["spawn_after"][0], "y": spec["spawn_after"][1]}
        sources = list(spec["sources"]) + [
            f"registry/hgss-us.warp-spawns.json map {m['map_id']} {spec['map']} warp {warp} tile ({wx},{wy})",
            f"registry/presets/{base}.json (SS {preset['game']} base, Johto {j}, Kanto {k}"
            + (f", derived from {preset['derived_from']}" if "derived_from" in preset else "")
            + ")",
        ]
        scenes.append({
            "id": sid, "title": spec["title"], "kind": spec["kind"], "game": "SS",
            "base_preset": base, "badges": {"johto": j, "kanto": k},
            "ops": ops, "expect": expect, "actor": actor,
            "sources": sources, "note": spec["note"],
        })
    return scenes


# SS Kanto static legendaries staged from ss-derived-kanto-8 (16 badges, pre-capture).
SS_KANTO_LEGENDARIES = [
    ("articuno-ss", "Articuno, Seafoam Islands B4F (SoulSilver)", "MAP_SEAFOAM_ISLANDS_B4F",
     "SPRITE_FOLLOWER_MON_STATIC_ARTICUNO", "FLAG_HIDE_SEAFOAM_ISLAND_ARTICUNO",
     [("flag", "FLAG_CAUGHT_ARTICUNO", False)],
     ["zone_event 411_D11R0105.json (static Articuno object)",
      "scr_seq_0014_D11R0105.s:12 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "scr_seq_0825_T10R0701.s:57,138-140 (the first Hall of Fame clears this hide flag while FLAG_CAUGHT_ARTICUNO is unset)"]),
    ("zapdos-ss", "Zapdos, Route 10 (SoulSilver)", "MAP_ROUTE_10",
     "SPRITE_FOLLOWER_MON_STATIC_ZAPDOS", "FLAG_HIDE_ROUTE_10_ZAPDOS",
     [("flag", "FLAG_CAUGHT_ZAPDOS", False), ("flag", "FLAG_RESTORED_POWER", True)],
     ["zone_event 015_R10.json (static Zapdos object)",
      "scr_seq_0825_T10R0701.s:58,142-146 (the post-League script clears this hide flag only with BADGE_EARTH)",
      "scr_seq_0196_R10R0202.s:54 (FLAG_RESTORED_POWER)"]),
    ("moltres-ss", "Moltres, Mt. Silver cave (SoulSilver)",
     "MAP_MOUNT_SILVER_CAVE_MOLTRES_CHAMBER", "SPRITE_FOLLOWER_MON_STATIC_MOLTRES",
     "FLAG_HIDE_MT_SILVER_CAVE_MOLTRES",
     [("flag", "FLAG_CAUGHT_MOLTRES", False)],
     ["zone_event 416_D41R0105.json (static Moltres object)",
      "scr_seq_0106_D41R0105.s:12 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "scr_seq_0825_T10R0701.s:59,150-152 (the post-League script clears this hide flag)"]),
    ("mewtwo-ss", "Mewtwo, Cerulean Cave B1F (SoulSilver)", "MAP_CERULEAN_CAVE_B1F",
     "SPRITE_FOLLOWER_MON_STATIC_MEWTWO", "FLAG_HIDE_CERULEAN_CAVE_MEWTWO",
     [("flag", "FLAG_CAUGHT_MEWTWO", False)],
     ["zone_event 406_D03R0103.json (static Mewtwo object at 56,24)",
      "scr_seq_0011_D03R0103.s:12 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "scr_seq_0825_T10R0701.s:56,134-136 (the post-League script clears this hide flag)"]),
    ("suicune-ss", "Suicune, Route 25 (SoulSilver)", "MAP_ROUTE_25",
     "SPRITE_FOLLOWER_MON_STATIC_SUICUNE", "FLAG_HIDE_ROUTE_25_SUICUNE",
     [("flag", "FLAG_CAUGHT_SUICUNE", False), ("flag", "FLAG_SNORLAX_MEET", True),
      ("var", "VAR_SCENE_ROUTE_25", 3)],
     ["zone_event 026_R25.json (static Suicune object at 1421,37)",
      "scr_seq_0216_R25.s:88-92 (OnLoad hides only while FLAG_ENGAGING_STATIC_POKEMON)",
      "scr_seq_0825_T10R0701.s:60-62,154-165 (the post-League script clears the Snorlax and Suicune conditions)",
      "scr_seq_0216_R25.s:592 (VAR_SCENE_ROUTE_25 = 3)"]),
]


def make_ss_kanto_legendaries(reg: Registry) -> list[dict]:
    specs = []
    for sid, title, map_sym, sprite, hide, extra, sources in SS_KANTO_LEGENDARIES:
        specs.append({
            "id": f"legendary-{sid}", "title": title, "kind": "legendary",
            "base": "ss-derived-kanto-8", "map": map_sym,
            "ops": [("flag", hide, False), ("flag", "FLAG_ENGAGING_STATIC_POKEMON", False)] + extra,
            "expect_flags_off": [hide, "FLAG_ENGAGING_STATIC_POKEMON"],
            "actor": (sprite, *next((o["x"], o["z"]) for o in zone_objects(reg.by_symbol[map_sym]["zone_event_file"])
                                    if o.get("spriteId") == sprite), hide),
            "sources": sources + ["fixtures/event-prereqs.json kanto-arc"],
            "note": "SoulSilver post-League 16-badge state composed forward from ss-champion; "
                    "no legendary capture flags are set in the derived base.",
        })
    return make_ss_derived_spec_scenes(reg, specs)


# Rematch Elite Four: ss-kanto-8 has VAR_UNK_4135 = 8 (8 Kanto badges) and the
# four FLAG_DEFEATED_* cleared for rematches, so every room picks the _2 trainer
# team (scr_seq_0820_T10R0201.s:52-58, scr_seq_0821_T10R0301.s:52-58,
# scr_seq_0822_T10R0401.s:53-59, scr_seq_0823_T10R0501.s:53-59,71-78).
SS_REMATCH_E4_SOURCES = [
    "scr_seq_0820_T10R0201.s:52-58 (VAR_UNK_4135 == 8 selects TRAINER_ELITE_FOUR_WILL_WILL_2)",
    "scr_seq_0821_T10R0301.s:52-58 (VAR_UNK_4135 == 8 selects TRAINER_ELITE_FOUR_KOGA_KOGA_2)",
    "scr_seq_0822_T10R0401.s:53-59 (VAR_UNK_4135 == 8 selects TRAINER_ELITE_FOUR_BRUNO_BRUNO_2)",
    "scr_seq_0823_T10R0501.s:53-59,71-78 (VAR_UNK_4135 == 8 selects KAREN_2 and CHAMPION_LANCE_2)",
    "registry/presets/ss-kanto-8.json (played 16-badge SS base with VAR_UNK_4135 = 8 and FLAG_DEFEATED_* clear)",
]


def make_ss_rematch_e4_scenes(reg: Registry) -> list[dict]:
    e4_flag_order = [
        ("FLAG_DEFEATED_WILL", "scr_seq_0820_T10R0201.s:63"),
        ("FLAG_DEFEATED_KOGA", "scr_seq_0821_T10R0301.s:63"),
        ("FLAG_DEFEATED_BRUNO", "scr_seq_0822_T10R0401.s:64"),
        ("FLAG_DEFEATED_KAREN", "scr_seq_0823_T10R0501.s:64"),
    ]
    rooms = [
        ("e4-ss-rematch-will", "Elite Four rematch: Will", "MAP_POKEMON_LEAGUE_WILL_ROOM", "SPRITE_GSBIGFOUR1"),
        ("e4-ss-rematch-koga", "Elite Four rematch: Koga", "MAP_POKEMON_LEAGUE_KOGA_ROOM", "SPRITE_GSBIGFOUR2"),
        ("e4-ss-rematch-bruno", "Elite Four rematch: Bruno", "MAP_POKEMON_LEAGUE_BRUNO_ROOM", "SPRITE_GSBIGFOUR3"),
        ("e4-ss-rematch-karen", "Elite Four rematch: Karen", "MAP_POKEMON_LEAGUE_KAREN_ROOM", "SPRITE_GSBIGFOUR4"),
        ("e4-ss-rematch-lance", "Champion rematch: Lance", "MAP_POKEMON_LEAGUE_LANCE_ROOM", "SPRITE_WATARU"),
    ]
    specs = [{
        "id": "e4-ss-rematch-before", "title": "Pokemon League entrance (rematch, SoulSilver)",
        "kind": "e4", "base": "ss-kanto-8", "map": "MAP_POKEMON_LEAGUE_ENTRANCE",
        "sources": SS_REMATCH_E4_SOURCES,
        "note": "Played 16-badge SS base with VAR_UNK_4135 = 8 and the four rematch E4 flags clear.",
    }]
    for room_index, (sid, title, map_sym, sprite) in enumerate(rooms):
        objs = [o for o in zone_objects(reg.by_symbol[map_sym]["zone_event_file"])
                if o.get("spriteId") == sprite]
        if not objs:
            raise SystemExit(f"{sid}: no {sprite} object in {map_sym}")
        actor = objs[0]
        specs.append({
            "id": sid, "title": title, "kind": "e4", "base": "ss-kanto-8", "map": map_sym,
            "ops": [("flag", name, True) for name, _ in e4_flag_order[:room_index]],
            "expect_flags_on": [name for name, _ in e4_flag_order[:room_index]],
            "actor": (sprite, actor["x"], actor["z"], None),
            "sources": SS_REMATCH_E4_SOURCES + [
                f"{script} (the preceding battle win sets {name})"
                for name, script in e4_flag_order[:room_index]],
            "note": "Rematch team is selected by VAR_UNK_4135 == 8 from ss-kanto-8; preceding rematch winner flags open this room.",
        })
    specs.append({
        "id": "e4-ss-rematch-after", "title": "Hall of Fame (after the rematch, SoulSilver)",
        "kind": "e4", "base": "ss-kanto-8", "map": "MAP_POKEMON_LEAGUE_HALL_OF_FAME",
        "ops": [("flag", "FLAG_GAME_CLEAR", True)] + [("flag", name, True) for name, _ in e4_flag_order],
        "expect_flags_on": ["FLAG_GAME_CLEAR"] + [name for name, _ in e4_flag_order],
        "sources": SS_REMATCH_E4_SOURCES + [f"{script} (the rematch win sets {name})" for name, script in e4_flag_order],
        "note": "Forward from the 16-badge SS rematch base: all four rematch winners and FLAG_GAME_CLEAR are set.",
    })
    return make_ss_derived_spec_scenes(reg, specs)


def validate_scenes(reg: Registry, scenes: list[dict]) -> None:
    """Check the registry invariants the CLI audit relies on."""
    ids = [s["id"] for s in scenes]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate scene ids")
    presets = {p["name"]: p for p in reg.presets}
    for scene in scenes:
        sid = scene["id"]
        preset = presets.get(scene["base_preset"])
        if preset is None:
            raise SystemExit(f"{sid}: unknown base preset {scene['base_preset']}")
        if preset["game"] != scene["game"]:
            raise SystemExit(f"{sid}: preset {preset['game']} differs from scene {scene['game']}")
        if sid != "gym-04-fog-before":
            if (scene["badges"]["johto"] & preset["badges_johto"]) != preset["badges_johto"]:
                raise SystemExit(f"{sid}: Johto badges roll back the base preset")
            if (scene["badges"]["kanto"] & preset["badges_kanto"]) != preset["badges_kanto"]:
                raise SystemExit(f"{sid}: Kanto badges roll back the base preset")
        if not scene["sources"]:
            raise SystemExit(f"{sid}: no sources")
        warps = [o for o in scene["ops"] if o["op"] == "location.warp"]
        if len(warps) != 1:
            raise SystemExit(f"{sid}: expected one location.warp op")
        expect = scene["expect"]
        if "flags_on" not in expect or "flags_off" not in expect:
            raise SystemExit(f"{sid}: missing flags_on/flags_off in expect")
        if set(expect["flags_on"]) & set(expect["flags_off"]):
            raise SystemExit(f"{sid}: conflicting flags_on/flags_off")
        if (warps[0]["map"], warps[0]["warp"]) != (expect["map"], expect["warp"]):
            raise SystemExit(f"{sid}: warp op disagrees with expect")
        entry = reg.by_map_id.get(expect["map"])
        if entry is None:
            raise SystemExit(f"{sid}: unknown expect map {expect['map']}")
        arrivals = [a for a in entry["warp_arrivals"] if a["warp_index"] == expect["warp"]]
        if len(arrivals) != 1 or (arrivals[0]["x"], arrivals[0]["y"]) != (expect["x"], expect["y"]):
            raise SystemExit(f"{sid}: expect tile disagrees with warp {expect['warp']}")
        flag_writes = {}
        for op in scene["ops"]:
            if op["op"] == "flag.set":
                if op["id"] in flag_writes and flag_writes[op["id"]] != op["value"]:
                    raise SystemExit(f"{sid}: conflicting flag.set ops")
                flag_writes[op["id"]] = op["value"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "registry" / "hgss-us.scenes.json"))
    args = ap.parse_args()
    reg = Registry()
    write_derived_presets(reg)
    scenes = []
    scenes += make_gym_scenes(reg)
    scenes += make_e4_scenes(reg)
    scenes += make_legendary_scenes(reg)
    scenes += make_red_scene(reg)
    scenes += make_milestone_scenes(reg)
    scenes += make_story_battle_scenes(reg)
    scenes += make_story_battle_scenes(reg, SS_STORY_BATTLES, "SS")
    scenes = add_soulsilver_scenes(reg, scenes)
    scenes += make_ss_derived_gym_scenes(reg)
    scenes += make_ss_derived_spec_scenes(reg, SS_DERIVED_SPEC_SCENES)
    scenes += make_ss_kanto_legendaries(reg)
    scenes += make_ss_rematch_e4_scenes(reg)
    validate_scenes(reg, scenes)
    doc = {
        "schema": "hgss-save.scenes/v1",
        "source": {
            "badge_rules": "registry/hgss-us.badge-rules.json",
            "warps": "registry/hgss-us.warp-spawns.json",
            "symbols": "registry/hgss-us.symbols.json",
            "presets": "registry/presets/index.json",
            "zone_events": "pokeheartgold/files/fielddata/eventdata/zone_event",
        },
        "counts": {
            "total": len(scenes),
            "gym": sum(1 for s in scenes if s["kind"] == "gym"),
            "e4": sum(1 for s in scenes if s["kind"] == "e4"),
            "legendary": sum(1 for s in scenes if s["kind"] == "legendary"),
            "event": sum(1 for s in scenes if s["kind"] == "event"),
        },
        "scenes": scenes,
    }
    Path(args.out).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f'{len(scenes)} scenes -> {args.out}', flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



