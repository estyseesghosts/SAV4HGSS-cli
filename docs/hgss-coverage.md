# HG/SS story coverage

`registry/hgss-us.scenes.json` now holds 186 scenes: 78 HeartGold and 108
SoulSilver. By kind that is 64 gym (32 before, 32 after), 21 Elite Four, 22
legendary, and 79 event scenes. HeartGold has 32 gym, 7 Elite Four, 11 legendary
and 28 event scenes; SoulSilver has 32 gym, 14 Elite Four, 11 legendary and 51
event scenes, up from 57. `registry/presets/index.json` holds 28 presets: 20
played (12 HG, 8 SS) and 8 synthetic SS checkpoints derived forward from those
presets. Every scene is generated deterministically by `tools/make_scenes.py`
from `pret/pokeheartgold@4e95633` decomp scripts, zone-event objects, badge
rules, the 1,317 warp arrivals over 540 maps in
`registry/hgss-us.warp-spawns.json`, symbols, and played-save presets.

The SS ladder covers all 16 gyms before and after the badge: Johto 1-8 and
Kanto 9-16. Missing Johto milestones are filled by derived presets that sit
between the real played saves. `ss-derived-03-plain` (3 badges) comes from
`ss-02-badges` by applying the Plain badge consequences
(`scr_seq_0886_T25GYM0101.s:126-137`), the Ilex Forest Cut chain
(`scr_seq_0092_D36R0101.s:1293-1296`), the Azalea rival win
(`scr_seq_0866_T23.s:126`), and `VAR_UNK_4079 = 1`
(`scr_seq_0922_T27GYM0101.s:72`), which clears the Ecruteak gym's old-man
ejection gate (`scr_seq_0695_T27GYM0101_hdr.s:14`) without skipping the Burned
Tower. `ss-derived-05-storm` (5 badges) adds Chuck's badge and Cianwood's
HM02 forward from `ss-04-badges`
(`scr_seq_0877_T24GYM0101.s:35-49`, `scr_seq_0875_T24.s:39-41`).
`ss-derived-06-mineral` (6 badges) adds Jasmine's badge, the Lighthouse
completion, and the start of the Rocket takeover
(`scr_seq_0066_D27R0107.s:104-113`, `scr_seq_0911_T26.s:24-32`), and
`ss-derived-06-hq` applies the HQ clear chain from
`scr_seq_0090_D35R0103.s:694,710-715`. That puts
`gym-ss-04-fog-before`, `gym-ss-06-mineral-before/after`, and
`gym-ss-07-glacier-before` in place without taking any badge or story flag
back from a completed donor.

The same forward-only rule drives the two pre-Rocket checkpoints and the two
postgame Kanto checkpoints. `ss-derived-00-elms-chain` and
`ss-derived-00-pokedex` compose the named-rival lab chain and Mr. Pokemon's
Pokedex handout from `ss-00-starter`
(`scr_seq_0843_T20R0101.s:726-767`, `scr_seq_0229_R30R0201.s:239-271`), so
`event-ss-mr-pokemon` and `event-ss-cherrygrove-rival` sit ahead of the
played 1-badge save. `ss-derived-kanto-4` (8 Johto + 4 Kanto) composes the
first four Kanto badges and S.S. Aqua arrival forward from `ss-champion`, and
`ss-derived-kanto-8` adds the last four badges plus the Mt. Silver unlock
chain without setting any `FLAG_CAUGHT_*` legendary flag
(`scr_seq_0741_T02.s:44-51`, `scr_seq_0740_T01R0301.s:201-209`).

Each derived write carries a `file:line` SS decomp citation in
`tools/make_scenes.py`, and `write_derived_presets` checks every write for
forward-only progress against its parent and against the next real SS
milestone. Badge masks must be a superset of the parent and a subset of the
next real milestone, and the resulting state is checked against the
`VAR_MIDGAME_BADGES` counter rule
(`src/HgssSave.Core/BadgeRules.cs:196-210`). Flag sets cannot overshoot
a later `False`, var writes cannot decrease or exceed the next real milestone,
and flag clears are
restricted to a short actor-visibility whitelist where the decomp itself
toggles the flag on map transition or badge reward
(`FLAG_HIDE_ROCKET_TAKEOVER_1` at `scr_seq_0030_D23R0102.s:22,26`,
`FLAG_HIDE_ROUTE_43_GATE_GUARD` at `scr_seq_0090_D35R0103.s:711`,
`FLAG_HIDE_ROUTE_19_WORKMEN_OPEN` at `scr_seq_0015_D11R0106.s:95`). No raw
save backs these checkpoints; their `source_sha256` is the SHA-256 of their
canonical patch JSON, and their `index.json` entries carry `derived: true`,
`derived_from`, and `validated_forward_to`. All 20 pre-existing
`index.json` entries are unchanged.

The derived checkpoints unlock the missing story beats: Burned Tower and the
fleeing beasts, the Burned Tower rival and static Suicune, Sudowoodo, Olivine
Lighthouse, the Cianwood pharmacy, Rocket HQ B1F/B2F/B3F (Lance, Giovanni,
Ariana, Petrel), the Radio Tower takeover and 2F/3F grunts, the Ecruteak rival
and Kimono Girls' pre-battle state, the Lake of Rage Lance gift, Route 39 Lt.
Surge, National Park's Bug Catching Contest, Elm's egg and S.S. Ticket, the
S.S. Aqua, Mt. Moon rival, Oak's postgame lab, the Embedded Tower, Route 11
and 12 Snorlax, Route 25 Eusine, and the repaired Power Plant.

League coverage now includes first-time and rematch Elite Four. The first-time
rooms come from `ss-08-badges`. The rematch entrance, five rooms, and Hall of
Fame come from `ss-kanto-8`, which holds `VAR_UNK_4135 = 8` with the four
`FLAG_DEFEATED_*` cleared; each room selects the stronger `_2` trainer team
at `VAR_UNK_4135 == 8` (`scr_seq_0820_T10R0201.s:52-58`,
`scr_seq_0821_T10R0301.s:52-58`, `scr_seq_0822_T10R0401.s:53-59`,
`scr_seq_0823_T10R0501.s:53-59,71-78`).

Version-specific encounters keep the HG/SS split strict. SS has Groudon,
Latias, Lugia, Ho-Oh, Rayquaza, Red, and now Articuno, Zapdos, Moltres,
Mewtwo, and Suicune staged from `ss-derived-kanto-8`. HG keeps Kyogre,
Latios, Clear Bell, and the Rainbow Wing route. The five SS Kanto legendaries
use the post-League hide-flag clears in `scr_seq_0825_T10R0701.s:52-165`
without clearing a `FLAG_CAUGHT_*` from `ss-kanto-8`.

States that need runtime avatar bits, roaming AI, or appliance inventory are
still kept out rather than faked:

1. The Rocket-disguise avatar checkpoint
   (`VAR_SCENE_ROCKET_TAKEOVER = 3`) needs `SetAvatarBits
   PLAYER_TRANSITION_ROCKET` plus `UpdateAvatarState`
   (`scr_seq_0094_D37R0102.s:687-696`, `src/scrcmd_c.c:2374-2382`). That
   state lives outside flags, variables, and items, so SS still omits the
   Goldenrod Tunnel rival and the Radio Tower 1F takeover-entrance rival. The
   existing HG `event-rival-goldenrod-tunnel` sets var 3 without those avatar
   bits and carries that caveat.
2. Roaming beasts (Raikou, Entei, Latias, Latios) are runtime roamer state,
   not a static save actor. `event-ss-burned-tower` shows the three beasts
   before they flee, and `event-ss-burned-tower-suicune` shows the static
   level 40 Suicune after they leave, with the roamers hidden.
3. The Silph Co. Rotom room (`scr_seq_0838_T11R0702.s:17-34`) derives
   visibility from `GetOwnedRotomForms` on every transition, Cianwood's
   winch, Vermilion's gym cans, the Battle Frontier, and Randomizer state are
   outside flag/variable/item staging (`docs/story-state-model.md` §8).

Derived preset hashes (SHA-256 of the generated patch JSON):

| Preset | Derived from | Validated to | SHA-256 |
| --- | --- | --- | --- |
| `ss-derived-00-elms-chain` | `ss-00-starter` | `ss-01-badges` | `3481f4b37d9f145bac316e332d93f4adba323980048837311ec00f0ed80602b2` |
| `ss-derived-00-pokedex` | `ss-derived-00-elms-chain` | `ss-01-badges` | `8f6d84ceaaaaa2b0ac0548b580bb20c5360ba3fbb3d2cf362ec8d2ab4b576d2e` |
| `ss-derived-03-plain` | `ss-02-badges` | `ss-04-badges` | `9a7b5942144364f7cfd8b53252b69c712f0ffb4ea0e045c5ba781a65d5c8ece8` |
| `ss-derived-05-storm` | `ss-04-badges` | `ss-07-badges` | `05d7e7983f36627f9e8d066123245b71911b225bea576f4e6b3f3271deb30d9b` |
| `ss-derived-06-mineral` | `ss-derived-05-storm` | `ss-07-badges` | `4056d2e0adab1cf33024098b522415e40b88469678b9826f660479bd81063f35` |
| `ss-derived-06-hq` | `ss-derived-06-mineral` | `ss-07-badges` | `f9fbb3635e8d719fd7c54ef5237174c0149ac4a8780e4c5245cee10212067c31` |
| `ss-derived-kanto-4` | `ss-champion` | `ss-kanto-8` | `9755040a68a302eb68e268f4c0c0c4f48bc7d4305e9d48c2817eb33a3ed058c3` |
| `ss-derived-kanto-8` | `ss-derived-kanto-4` | `ss-kanto-8` | `1f92290a11ba77e6a81bc144a4a2ac5d18b53c89826a70273976ebddeb8668b4` |

Generated registry hashes: `registry/hgss-us.scenes.json` SHA-256
`79ceb9d98da2a982aef675958e66134e804673413d2e4a74b70db7d201ec5bb1`,
`registry/presets/index.json` SHA-256
`2236bbad84345b2c7f7ddeede2d28ca970f8786050aea5f248759ba26dbcc098`.
`tools/make_scenes.py` run twice produces byte-identical outputs for both.
All 135 pre-existing scene entries are unchanged. `SceneTests` passes in full.
`story scene apply` composes a scene from its base preset, badge consequences
and ops, then audits the badge bytes, saved warp, expected flags, variables and
items, and badge rules, refusing to write when a check fails. Applying all 186
scenes from a blank save of their own game with `--presets registry/presets` and
`--badge-rules registry/hgss-us.badge-rules.json`, followed by
`story check --strict`, reports 0 failures. The suite is 128/128 tests and
`tools/registry_checks.py` reports 1129 checks with 0 failures.

## Modeled state and cost of the gaps

HG/SS presets and scenes write persistent flags (0..2911), save variables (320
writable slots `0x4030..0x416F`), badges, bag quantities including HMs, TMs
and key items (428..468 in `include/items.h`), and the dynamic warp in
`LocalFieldData`. Party, boxes, trainer identity, clock, running scripts,
cutscene actors and active battles are inherited from the input save or out of
scope. Actor visibility comes from `FLAG_HIDE_*` and the map's init scripts
(`docs/story-state-model.md` §6); `location.warp` uses the decomp warp spawns
table, and free placements through `location.set` stay allowlisted to the 20
tiles in `fixtures/safe-spawns.json`. `--strict` is on `story check` and
`story build`: it turns badge-rule errors into exit 6, while `story scene apply`
runs its own audit and refuses to write on failure.

The gaps stay honest. Distribution events, the clock, roaming beasts,
Rocket-disguise avatar bits, Rotom appliance state, Battle Frontier, Cianwood's
winch, Vermilion's cans, the Silph Co. Rotom room, active cutscenes and active
battles are not staged (`docs/story-state-model.md` §6,
`docs/open-questions.md`). Platinum, Black and White use the separate
`timeline` layer described in `docs/timeline.md`; Diamond, Pearl, B2 and W2 are
not supported.

The headless boot matrix in `docs/scene-boot-matrix.md` was generated from an
earlier 80-scene HeartGold registry (78 HG, 2 SS) and has not been regenerated
for the 186-scene registry. `research/scene-actor-gates.json` now carries 186
scene rows, but its gate arrays are empty because it was regenerated without
the decomp checkout; the gate findings in `docs/story-state-model.md` §6 and
`docs/findings.md` F17 are from the earlier 80-scene pass. Generator,
structural, `SceneTests`, and strict `story scene apply` coverage do not prove
the live in-game boot state for every new scene.
