# Data files and research tools

What each data file under `registry/`, `research/` and `fixtures/` is, which tool produces it, and who consumes it; plus what each script in `tools/` does. Everything in `registry/` and `research/` is generated. Regenerate it with the tool named; do not hand-edit.

Pinned inputs: `pret/pokeheartgold` at `4e9563397ab4e5c407271472935f9e270ac6a804`, `pret/pokeplatinum` at `458f65910f3e7a7dc0b3aca3b28c2086ca1b5b96`, Aletheia BW1 archives `extract` (Black) and `extract_white` (White), PKHeX.Core 26.10.18, .NET 10. The decomps are unstable works in progress, and every registry records the commit it was built from. The `pokeheartgold` checkout is not present in this workspace, so `research/scene-actor-gates.json` was regenerated with empty gate arrays for 186 scene rows.

## `registry/`: shipped with the CLI

The CLI reads these at run time. The publish step copies them beside the exe.

| File | Schema | Contents | Built by |
|---|---|---|---|
| `hgss-us.symbols.json` | `hgss-save.symbols/v1` | 5,485 symbols (flags, vars, maps, items, species, moves) with id, kind, source file and line, writability; 438 skipped macros listed with reasons | `hgss-save symbols build-registry --headers DIR --commit SHA` |
| `source-manifest.json` | | commit, counts per kind | same |
| `hgss-us.script-refs.json` | `hgss-save.script-refs/v1` | 9,960 reads/writes/checks of 965 symbols in `scr_seq/*.s`, each with file, line, enclosing `ScrDef` label and access kind (`read`, `write`, `check`) | `hgss-save script index --scripts DIR --commit SHA` |
| `hgss-us.badge-rules.json` | `hgss-save.badge-rules/v1` | per badge (16): effects of the gym script, classified `confirmed`, `source-only` or `skipped`; the `VAR_MIDGAME_BADGES` counter; 4 HM grants; 8 field-move badge gates | `tools/make_badge_rules.py` (from `research/badge-effects.json` and the census) |
| `hgss-us.warp-spawns.json` | `hgss-save.warp-spawns/v1` | 540 maps with their zone-event warp and door arrival tiles (1,317 warp events) | `tools/zone_spawn_index.py --decomp DIR` |
| `hgss-us.scene-triggers.json` | `hgss-save.scene-triggers/v1` | 315 "VAR == value" cutscene triggers with script and reachable writes | `tools/scene_triggers.py` |
| `hgss-us.scenes.json` | `hgss-save.scenes/v1` | 186 scenes (78 HG, 108 SS; 64 gym, 21 E4, 22 legendary, 79 event): base preset, badges, ops, warp, expected state, citations | `tools/make_scenes.py` |
| `presets/index.json`, `presets/*.json` | `hgss-save.presets/v1`, patch recipes | 28 full-state presets: 20 played (12 HG, 8 SS) plus 8 SS forward-derived with `derived: true`, `derived_from`, `validated_forward_to` and `source_sha256` over the canonical patch JSON (`docs/hgss-coverage.md`) | `tools/make_presets.py`, `tools/make_scenes.py` |
| `platinum-scenes.json` | scene array | 55 Platinum gym, story, legendary and postgame scenes | `tools/platinum_scenes.py` |
| `league-scenes.json` | scene array | 16 Platinum League, Hall of Fame and postgame scenes | `tools/league_scenes.py` |
| `bw-league-scenes.json` | scene array | 57 Black/White scenes: 31 gym, 16 Plasma, 8 League, 2 legendary | `tools/unova_league.py` |
| `unova-scenes.json` | scene array | 59 Black/White scenes: 35 Plasma, 18 story, 6 special | `tools/unova_scenes.py` |
| `platinum-us.badge-rules.json` | `platinum.badge-rules/v1` | 8 gym victory rules with decomp file/line citations (`GymVictory.Win`) at `pokeplatinum@458f659` | curated from the decomp; consumed by `tools/compile_sinnoh.py` and `src/HgssSave.Core/Sinnoh.cs` |
| `sinnoh.json` | | 8 gym rules and 1,213 named warp points over 498 Platinum maps | `tools/compile_sinnoh.py` |
| `platinum-sources.json`, `unova-sources.json` | | hashes and provenance of the 23 recorded timeline donors (4 Pt, 9 B, 10 W) | `tools/build_timeline.py` |
| `timeline/*.json` | checkpoint records | 45 checkpoints: 23 recorded from raw saves and 22 derived (19 Pt, 3 B) with `derivedFrom`, `derivation` and `previousSha256` | `tools/build_timeline.py`, `tools/derive_checkpoints.py`, `tools/unova_league.py` |

Symbol kinds: `persistent_flag` 2,847, `save_work` 320, `temporary_flag` 127, `temporary_var` 48, `special_runtime_var` 14, `range_constant` 49, `unknown` 4, plus `map` 541, `item` 546, `species` 509, `move` 480. Writable kinds are `persistent_flag` and `save_work`. Names derived from a range (trainer flags) carry `confidence: "derived-range"`.

Symbols are annotations on numeric ids; the id is the identity. Names can change with the decomp.

## `research/`: evidence and analysis outputs

Not read by the CLI at run time (scene audits cite some by path). They record how conclusions were reached.

| File | Contents | Built by | Used by |
|---|---|---|---|
| `corpus-census.json` | per save: SHA-256, game, trainer, TID/SID, badges, map, play time, dex, bag, party, every set flag and nonzero variable. 29 saves, 12 skipped | `tools/corpus_census.py` | almost every research tool |
| `lineage-HG-Master.md`, `lineage-SS-Master.md` | flags on/off and variable changes between consecutive saves of one trainer | `tools/lineage_diff.py` | F1, F7, F8 |
| `badge-effects.json` | for each of 16 `GiveBadge` statements, the straight-line effects after it, with file and line | `tools/script_effects.py --anchor GiveBadge` | `make_badge_rules.py` |
| `script-graph.json` | which scripts write (879 symbols) and read (439) each flag/variable | `tools/script_graph.py` | `story_atoms.py`, `delta_by_script.py` |
| `script-guards.json` | the flag/variable conditions on the path to every state write: 497 scripts, 1,869 distinct writes, 6,650 guarded paths | `tools/script_guards.py` | F14 |
| `story-atoms-hg.json` | 200 step-sized units of change across the HG lineage, linked by script data flow. The edges are file-level reads, not guards (F14) | `tools/story_atoms.py` | exploration only |
| `save-selection.json` | per corpus save: the game's boot status, the partition it loads, both partitions' counters, and PKHeX's per-block pick. 29 unique saves, all `IS_GOOD`, zero disagreements | `tools/save_selection_scan.py` | FMT-02 |
| `fmt-04-roundtrip.json` | four stages of a PKHeX no-op round trip with counters, box masks, chunk CRCs and byte deltas between them | `tools/noop_roundtrip_report.py` | FMT-04 |
| `fmt-matrix.json` | per crafted fault: predicted status, message, loaded partition, written partition, and the play time carried into it | `tools/fmt_matrix_report.py` | FMT-01, FMT-08 |
| `aux-matrix.json` | per crafted auxiliary-chunk fault: predicted and observed recovery, which partition each copy came from, and the `SAVE_MISC` `prefer`/`extraChunksExist` state after the save | `tools/aux_matrix_report.py` | FMT-06, FMT-07 |
| `scene-actor-gates.json` | 186 scene rows for hide-flag writes in map init, player moves, and init writes to variables tested by coord triggers. The committed file has empty gate arrays and `header`/`script` null because the `pokeheartgold` checkout was absent on regeneration; the F17 numbers in `docs/story-state-model.md` §6 come from the earlier 80-scene decomp pass | `tools/scene_actor_check.py --decomp DIR` | historical F17 evidence; current file has no gate data |

`research/script-graph.json` and `script-guards.json` are large (0.4 MB and 1.4 MB). Open them with a JSON-aware tool or use the query flags (`script_graph.py --query T22GYM0101`).

## `fixtures/`

| File | Contents |
|---|---|
| `recipes/*.json` | 30 fixture recipes (`hgss-save.fixture/v1`): a played base save by SHA-256, a patch, expected state, runtime checkpoints. Bases are not committed; pass `--bases DIR` |
| `safe-spawns.json` | 20 map/x/y tiles seen in real saves; the only tiles `location set` accepts |
| `event-prereqs.json` | 13 story beats with script reads and writes (file and line) and observed values |

## `tools/`: research scripts

Python 3, standard library plus the melonDS-MCP bindings for runtime tools. All read-only on saves and ROMs; outputs go to explicit paths.

### Save analysis

| Script | Purpose |
|---|---|
| `corpus_census.py` | Catalogue every HG/SS save in a tree through the CLI; collapse duplicates by SHA-256; record non-HGSS files as skipped |
| `lineage_diff.py` | Flag and variable deltas between consecutive saves of one trainer |
| `residual_diff.py` | Byte-diff the general block with modelled regions masked out, to find state nobody understands (F6) |
| `field_locations.py` | Print the five `Location`s, music, weather and spawn of every census save (F4) |
| `state_delta.py` | Turn two census saves into a patch recipe with flags on and off; `--verify` replays it (F7) |
| `unk_flags.py` | Which unnamed flags change between HG milestones |
| `save_edit.py` | Raw byte editor on a copy with CRC repair, for experiments the CLI does not model (dynamic warp, flag `0x966`, single flags, raw pokes) |
| `save_selection_scan.py` | Port the game's partition-selection tree (`save.c:429-526`) over a save tree: status, loaded partition, and where PKHeX's per-block pick differs |
| `fault_matrix.py` | Craft one boot-time save fault per image, predict the status, boot it, save once in-game and record which partition loaded and which was rewritten |
| `fmt_matrix_report.py` | Summarise a `fault_matrix.py` run into `research/fmt-matrix.json` |
| `noop_roundtrip_report.py` | Stage a PKHeX no-op export, the save after one in-game save and the save after two, and record counters, masks, play times and byte deltas |
| `aux_fault_matrix.py` | Craft one auxiliary-chunk fault per image (dead copy, both dead, key mismatch, gate off, `saveno` disagreement, both `prefer` values), predict the recovery from `sub_020284A4`, and boot each |
| `aux_matrix_report.py` | Summarise an `aux_fault_matrix.py` run into `research/aux-matrix.json` |
`block_selection_scan.py` was superseded by `save_selection_scan.py` and removed; its per-block question is not the game's.

### Decomp and ROM analysis

| Script | Purpose |
|---|---|
| `script_effects.py` | Follow a script's straight-line path from an anchor and list the flag/variable/badge/item effects |
| `script_graph.py` | Writer/reader graph for every flag and variable |
| `script_guards.py` | Path conditions for every state write (F14) |
| `story_atoms.py`, `delta_by_script.py` | Group a lineage step by writer script |
| `badge_effect_check.py`, `make_badge_rules.py` | Check badge effects against the census and build `badge-rules.json` |
| `scene_triggers.py` | Extract coordinate and frame triggers (F11) |
| `scene_actor_check.py` | Walk map-init scripts for hide-flag writes and player moves (F17) |
| `zone_spawn_index.py` | Build the warp table from zone-event JSON |
| `spawn_registry_check.py` | Compare the warp table with safe spawns. Explains 0 of 20 because safe spawns are free-roam tiles; it is the wrong test and is kept as a record |
| `nds_files.py`, `map_data.py`, `map_reach.py` | ROM filesystem and NARC reader, overworld tiles and collision, reachability flood fill (F15, unresolved) |

### Generators

| Script | Purpose |
|---|---|
| `make_presets.py` | Build played presets from census milestones |
| `make_scenes.py` | Build the 186-scene HG/SS registry and the 8 forward-derived SS presets. Its tuples are the contract; edit with a citation and a boot check |
| `derive_checkpoints.py` | Derive the 19 synthetic Platinum checkpoints forward from recorded states, with `derivedFrom`, `derivation` and `previousSha256` chained to the parent's canonical state hash |
| `compile_sinnoh.py` | Build `registry/sinnoh.json` (8 gym rules, 1,213 named warp points over 498 maps) from `pokeplatinum@458f659` |
| `platinum_scenes.py` | Build `registry/platinum-scenes.json` (55 scenes) from the pokeplatinum decomp |
| `league_scenes.py` | Build `registry/league-scenes.json` (16 League, Hall of Fame and postgame scenes) |
| `unova_league.py` | Build `registry/bw-league-scenes.json` (57 gym, Plasma, League and legendary scenes) and the 3 derived Black checkpoints, asserting both BW1 archives |
| `unova_scenes.py` | Build `registry/unova-scenes.json` (59 Plasma, story and special scenes), asserting every gate and script op against both `extract` and `extract_white` |

### Timeline checkpoints and verification

| Script | Purpose |
|---|---|
| `build_timeline.py` | Capture hash-pinned recorded checkpoints from local raw saves named in `platinum-sources.json` and `unova-sources.json` |
| `verify_timeline.py` | Exercise all 45 checkpoints against local raw donors: selection, `--next` edges, derived chains, CRC refusal, dry-run and optional Sinjoh gym traces |
| `registry_checks.py` | Portable check over committed registries and tool compilation (1129 checks, 0 failures) |

### Runtime (melonDS)

| Script | Purpose |
|---|---|
| `save_once.py` | One no-op in-game save, exported as a battery file: polls the field panel instead of counting frames, navigates the save menu, exports |
| `boot_probe.py`, `boot_timeline.py`, `save_probe.py`, `save_timing.py` | Boot and save-menu instrumentation: step-by-step screenshots, message text, and the frame at which the write finishes |
| `contact_sheet.py` | Tile several screenshots into one labelled image for reading message text |
| `leveld_run.py` | Headless boot of a staged save: copies ROM and save, advances frames, captures screenshots and savestates, scans RAM for the live `Location` (`--assert-spawn`, `--spawn-primary`), injects inputs and touches, exports the in-game save (`--extract-save`) |
| `dynwarp_probe.py` | Runtime test of flag `0x966` plus dynamic warp (F5) |
| `preset_boot_check.py` | Apply every preset to a clean base and boot it (F9) |
| `scene_boot_check.py` | Compose and boot every scene in a registry; the committed matrix reflects the earlier 80-scene HG registry |
| `scene_boot_matrix.py` | Render run summaries as `docs/scene-boot-matrix.md` (stale for the current 186-scene registry) |

Runtime tools need the melonDS-MCP native core (`MELONDS_MCP_LIB`, `PYTHONPATH` or `--mcp-python`), the retail ROMs and a base save. An SS save loads only in the SS ROM, so SS scenes need `--base-ss` and `--rom-ss`.

## Source layout

`src/HgssSave.Core` holds format-independent logic (patch planning, byte audit, registries, `BadgeRules`, `TimelineScene`, `StoryState`, `Sinnoh`). `src/HgssSave.PKHeX` is the only layer that touches PKHeX.Core: `HgssSession`/`HgssFactory` handle HG/SS and `HgssLayout.cs` copies PKHeX's private constants with line citations, while `TimelineSave` handles Platinum, Black and White. `src/HgssSave.Cli` is the command surface (`Commands.cs`, `Timeline.cs`, `HelpText.cs`, `docs/cli-reference.md`). `tests/HgssSave.Tests` holds the portable suite (128 tests passing); CI is the authority (`.github/workflows/ci.yml`).
