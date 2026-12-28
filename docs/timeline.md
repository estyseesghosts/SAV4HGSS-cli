# Platinum, Black and White story staging

Use `hgss-save timeline` for raw 512 KiB Platinum, Black and White saves. It is the only command family for those titles; `story`, `preset`, `inspect` and the patch commands still target HG/SS. Diamond, Pearl, Black 2 and White 2 are rejected. See [HG/SS coverage](hgss-coverage.md).

## Scene catalog

The bundled catalog holds 187 scenes from four `*-scenes.json` files: 71 Platinum (55 gym, story, legendary and postgame scenes in `platinum-scenes.json`, 16 League, Hall of Fame and postgame scenes in `league-scenes.json`), 57 Black/White scenes in `bw-league-scenes.json` (31 gym, 16 Plasma, 8 League, 2 legendary), and 59 Black/White scenes in `unova-scenes.json` (35 Plasma, 18 story, 6 special). Across both titles that is 116 scenes, 63 Black and 53 White.

```sh
hgss-save timeline scenes
hgss-save timeline build black.sav --scene black-shauntal --out shauntal.sav
hgss-save timeline check shauntal.sav --scene black-shauntal
```

`--scene` excludes `--id`, `--current`, `--next`, `--experimental`, `--win`, `--warp`, `--badges`, `--flag`, `--work`, and `--catalog`. A scene names its base checkpoint, placement, flag/work/key-item writes, optional prerequisites (`requireBadges`, `requireSet`, `requireClear`, `requireWork`, `requireNationalDex`, `requireItems`, `grantItems`, `removeItems`), and source citations. Base checkpoints may be recorded from raw saves or derived forward by `tools/derive_checkpoints.py`; `build --scene` checks that the input title matches the base prefix, stages and audits the scene, and rejects a scene that changes nothing; `check --scene` audits the save and requires an exact checkpoint match. `timeline scenes` validates every shipped scene file and rejects duplicate ids.

A scene stages one transition, not a replay. Scenes with an armed work gate run that map-entry or step script on Continue; post-beat scenes record the settled state and disarm the trigger instead. The `notes` field states which. Battles, dialogue progress, party species and moves, boxes, trainer identity, clock, running scripts, cutscene actors and active battles are outside the modeled state. Key-item edits use `requireItems`, `grantItems` and `removeItems` on the checkpoint's key-item pocket (Platinum `0x294`, 50 slots; BW `0x4D8..0x624`). `TimelineScene.ValidateItems` only requires unique ids in 1..65535; there is no 428..468 cap. Shipped scenes reference ids 431, 435, 437, 440, 454, 616 (Black stone) and 617 (White stone), and checkpoint key-item pockets span 428..621. The 428..468 range is the HG/SS key-item block in `include/items.h`, not a timeline scene limit.

## Choose a state

```sh
hgss-save timeline list --game B
hgss-save timeline inspect black.sav
hgss-save timeline build black.sav --id black-07 --out reshiram.sav
hgss-save timeline check reshiram.sav --id black-07
hgss-save timeline diff black.sav reshiram.sav
hgss-save timeline build reshiram.sav --next --out postgame.sav
```

Use a raw base from the same title. The base supplies trainer identity, party, boxes, Pokédex, journal, cash, clock and unmodeled systems. The checkpoint replaces the entire bag (including normal-pocket items), both set and cleared flags, all stored work values, badge mask, player location and saved actors. It also replaces the Platinum Pokétch header and app registry and `dexUnlocks`, or BW gym teams, boulders and gimmick state. A scene starts from its named checkpoint's modeled state, so its normal-pocket items come from that checkpoint, not from the raw input save. `--win` adds one TM to Platinum's TM pocket (`Sinnoh.cs:35 TryAwardTm`). A partyless opening checkpoint needs a partyless base. Other checkpoints require a party. The tool does not supply required field moves, reconcile starter choice with party species, or simulate encounters or the Hall of Fame.

| Game | IDs | Recorded points |
|---|---|---|
| Pt | pt-00, pt-starter | Twinleaf upstairs before the starter, then downstairs after starter selection |
| Pt | pt-01, pt-02 | Six badges in Mt. Coronet B1F before Snowpoint, eight badges with the game-clear flag in Solaceon |
| B | black-00 | Zero badges, one party member, map 390 |
| B | black-01 through black-04 | Clay, Skyla, Brycen and Drayden with four through seven badges |
| B | black-05 through black-08 | League, after the Elite Four, Reshiram, postgame |
| W | white-01 through white-08 | One through eight badges |
| W | white-09, white-10 | League and postgame |

The Black section names come from the [donor collection](https://projectpokemon.org/home/files/file/5978-pokemon-black-sections-save-files/). See [Unova sources](../registry/unova-sources.json) and [Platinum sources](../registry/platinum-sources.json) for hashes. Some donors have unknown histories. A checkpoint match means the modeled fields agree with an observed save. It cannot prove a glitchless route or legality of the entire file.

`--next` requires an exact modeled match to a unique predecessor and follows `previousSha256` links, including derived chains where unique. Recorded edges run from black-01 through black-08 and white-02 through white-10; derived edges extend `pt-starter` through `pt-gym-8`, the first-time League/E4/HoF chain and `black-00` through `black-bug`. One parent branches: `pt-gym-8` points to both `pt-league-first` and `pt-sandgem-guardians`, so `--next` exits 6 there and needs `--id`. Black's opening save and the Japanese White one-badge save belong to different trainers from the later saves. The Platinum samples also span different trainers. Direct selection by ID can jump between samples in the same title.

### Derived checkpoints

There are 45 checkpoints: 23 recorded (4 Pt, 9 B, 10 W) and 22 derived (19 Pt, 3 B, none for White). Recorded checkpoints are supplemented by synthetic checkpoints under `registry/timeline/`, generated by `tools/derive_checkpoints.py` (Platinum) and `tools/unova_league.py` (Black) from forward transitions with decomp citations. Each derived record carries `derivedFrom`, a `derivation` string, `previousSha256` chained to its parent's `sourceSha256`, and a `sourceSha256` computed from its canonical modeled state rather than from a raw save. `--scene` loads derived bases, including `black-trio`, `black-virginia` and `black-bug` for the Black 1-3 badge gym scenes.

Derived Platinum checkpoints span `pt-candice` (`pt-01` plus Candice's gym win), `pt-gym-1` through `pt-gym-8` (`pt-starter` plus the eight gym script consequences in order), `pt-league-first`, `pt-league-guards-cleared`, the first-time Elite Four sequence `pt-e4-bertha-first`, `pt-e4-flint-first`, `pt-e4-lucian-first`, `pt-e4-cynthia-first`, `pt-hall-of-fame-first`, `pt-postgame-hof`, `pt-postgame-national-dex` (Oak's National Dex upgrade and `dexUnlocks`) and `pt-sandgem-guardians`. Derived Black checkpoints `black-trio`, `black-virginia` and `black-bug` bridge the missing 1 to 3 badge donors forward from `black-00`, using the White 1-3 badge donors' forward flag/work deltas and bounded by `black-01`. `timeline list` prints `derivedFrom` and `derivation` so synthetic states are never mistaken for captured playthroughs. Any checkpoint replaces the entire modeled state, so a derived checkpoint inherits unmodeled bytes from the raw input save.

Two Black/White scenes are deliberately omitted. The postgame Nuvema Looker reveal (`work[133] = 2`, map 390) has no pre-reveal postgame checkpoint: the completed donors `black-08` and `white-10` already have `work[133] = 2`, and arming it on `black-00` would run a Seven Sages/Super Rod scene in a 0-badge save. The Opelucid eight-badge conversation (`work[184] = 1`, map 120, script 17) says the player has all eight badges, but `black-04` has seven badges and `black-05`/`white-10` already have `work[184] = 4`. White has no zero-badge donor, so `white-gym-trio-before` is absent; `white-gym-trio-after` comes from `white-01`. Distribution events, clock-gated encounters, roaming systems and active cutscenes are noted in scene notes where they are outside the modeled state.

## Filter and edit

```sh
hgss-save timeline list --game Pt --badges 63 --flag 158=0
hgss-save timeline build white.sav --badges 15 --out four.sav
hgss-save timeline build white.sav --current --experimental --flag 500=0 --work 42=2 --out probe.sav
```

Use decimal numbers and space-separated options. Badges are one byte, flags are numbered 0 through 2911. Work indices are zero-based, 0 through 287 for Platinum and 0 through 317 for BW. Subtract 16384 from a Platinum saved variable ID to get its index. Runtime script locals and a running cutscene cannot be captured in a battery save.

By default badge, flag and work constraints filter full checkpoints. An ambiguous or absent match exits 6. Repeat `--flag` and `--work` for distinct indices. With `--current` or an explicit `--id`, `--experimental` overwrites those fields directly. Arbitrary combinations can break progression. Use `--dry-run` with an output path to run serialization and readback without committing. Existing files require `--force`. Inputs are protected against in-place writes.

## Platinum gyms and placement

```sh
hgss-save timeline maps
hgss-save timeline gyms
hgss-save timeline build platinum.sav --id pt-01 --experimental --warp snowpoint_city_gym,0 --out before.sav
hgss-save timeline build before.sav --current --win Candice --out after.sav
```

`--win` applies the specified leader's script effects at that gym from `registry/platinum-us.badge-rules.json` (8 rules, `GymVictory.Win`). It rejects a different map, a repeated award or an already received TM. It sets trainer and event flags, clears visibility flags, updates script variables, and adds and sorts the TM if there is room. A full pocket or a stack of 99 leaves the received flag clear. It does not play the battle, award experience, update trainer score or the journal, solve the gym puzzle, or establish earlier quest prerequisites. Badge bit order differs from battle order in Platinum.

`--warp name,index` uses one of 1,213 event positions across 498 Platinum maps in `registry/sinnoh.json`. The index is zero-based in the map's event list. `--warp map,x,y,direction` accepts explicit Platinum tiles with direction 0 through 3. Both set the special location and flag `0x966`. Continue consumes that flag and recreates the map objects. The game's Union Room exit exception can override the destination. In BW, `--warp map,x,y,z` writes the special `Location` at field `0x38` (type 1, zone, exit -1, direction 1 north, fx32 x/height/y with zero fractions) and sets flag `0x966` (`StoryState.PositionUnova`; `event_mapchange.c:758` reads and clears `0x966` on Continue). `PositionUnova` refuses to stage when `work[0x4041]` is nonzero, because that work slot would dispatch script `0x83B` on Continue. Saved object, gym-team, boulder and gimmick bytes are not rewritten; Continue discards the old actors and runs zone init. Scene JSON uses `height` in whole tiles or `height16` in 1/4096 tile units; all 116 shipped BW scenes use `height16`, with direction 1 north except two scenes at direction 4. BW scene and derived-checkpoint generators assert every gate, script operation and badge check against both the `extract` (Black) and `extract_white` (White) Aletheia archives, and `scriptId N` maps to `entries[N-1]` in the zone's script table. Prefer a recorded BW position. All custom placement requires `--experimental`. Collision and reachability are unverified.

## Extend the catalog without replaying a route

```sh
hgss-save timeline capture earlier.sav --id earlier --out run/earlier.json
hgss-save timeline capture later.sav --id later --after earlier.sav --out run/later.json
hgss-save timeline build earlier.sav --catalog run --next --out staged.sav
```

Capture saves from existing playthroughs, speedrun practice sets or automated test runs. Each JSON contains the raw source hash and modeled state. Only put trusted checkpoint JSON in a catalog directory. `--after` checks the trainer name, ID, language, game, increasing play time and nondecreasing badge set. Those checks cannot detect every edit or divergent branch. An edge jumps over intervening events. No intermediate values are interpolated.

Rebuild and verify with the local raw files named in the source manifests. The optional Sinjoh run directory contains `pt-gym-*/end.sav` after each leader battle.

```sh
python tools/build_timeline.py /path/to/hgss-save /path/to/bases
python tools/compile_sinnoh.py /path/to/pokeplatinum
# Rebuild the CLI to refresh the data beside the executable.
python tools/verify_timeline.py /path/to/hgss-save /path/to/bases --sinjoh-run /path/to/run
```

`verify_timeline.py` checks 23 recorded and 22 derived checkpoints, including `--next` edges, CRC refusal and dry-run behavior. Structural checks cover all 187 scenes; live emulator boots were sampled (27 Unova, 12 BW gym, 1 Pt), not run for every scene. The portable publish at `dist/hgss-save-linux-x64` ships the registries beside the executable.

## Implementation evidence

- PKHeX.Core 26.10.18 handles recognition, active data and checksums through SaveUtil, SAV4Pt, SAV5BW, EventWork5BW and SaveBlockAccessor5BW. TimelineSave opens a copy and rejects checksum failures. Export reopens and compares the planned state, restores the original modeled fields on that copy, then checks the result against an unedited export. This audits changes outside the modeled fields. The HGSS partition preflight does not apply to these formats. TimelineScene validates definitions, requires prerequisites, stages flags/work/key items/location, and independently audits the staged state before export; the CLI also rejects any scene that leaves the base unchanged.
- The Platinum [save table](https://github.com/pret/pokeplatinum/blob/458f65910f3e7a7dc0b3aca3b28c2086ca1b5b96/src/savedata/save_table.c), SaveTableEntry_BodySize in src/savedata.c, include/bag.h, include/poketch.h, include/field_overworld_state.h and include/map_object.h define the copied regions. PlayerBag4Pt gives the bag offset. SAV4Pt.X2 at 0x287E minus MapObjectSave.x at 0x26 gives 0x2858 for the 64 saved objects.
- The [gym rules](../registry/platinum-us.badge-rules.json) cite victory branches at the pinned decomp revision. The compiler resolves generated enums, trainer flags per src/script_manager.c and event coordinates per res/field/maps. Reward handling follows src/bag.c. FieldTask_LoadSavedGameMap in src/field_map_change.c selects the special location on Continue.
- BW position and badge-team layouts follow PlayerPosition5 and Misc5BW. The named raw regions follow blocks 25, 28, 41, 48 and 51 in SaveBlockAccessor5BW. Black 2 and White 2 have different layouts and are rejected.
