# hgss-save

Documentation index: [docs/README.md](docs/README.md). File format: [docs/save-format.md](docs/save-format.md). How story state works: [docs/story-state-model.md](docs/story-state-model.md). Findings and open questions: [docs/findings.md](docs/findings.md), [docs/research-questions.md](docs/research-questions.md), [docs/open-questions.md](docs/open-questions.md).

Stage raw 512 KiB Pokémon saves for regression testing. Five titles are supported: HeartGold, SoulSilver, Platinum, Black and White. HG/SS use the original `story`, `preset`, `inspect` and `patch` commands (186 scenes, 28 presets). Platinum, Black and White use [timeline](docs/timeline.md) (187 scenes, 45 checkpoints). Black 2/White 2, Pearl/Diamond, wrong sizes and wrong identities are rejected with exit 3. Checkpoint staging uses a same-title base and preserves its party; arbitrary edits can produce unreachable states. See [HG/SS coverage](docs/hgss-coverage.md) and the [timeline catalog and limitations](docs/timeline.md#choose-a-state).

```sh
hgss-save story scene apply legendary-ho-oh input.sav --out ho-oh.sav
hgss-save timeline list --game W
hgss-save timeline build white.sav --badges 15 --out four.sav
hgss-save timeline build four.sav --next --out five.sav
hgss-save timeline check five.sav
```

## Build and test

On the Windows dev machine the .NET SDK lives outside `PATH`; prepend it per shell (CI uses `setup-dotnet` with the version pinned in `global.json`):

```powershell
$env:DOTNET_ROOT='C:\Users\julie\AppData\Local\Microsoft\dotnet'
$env:PATH='C:\Users\julie\AppData\Local\Microsoft\dotnet;'+$env:PATH
dotnet build HgssSave.slnx -c Release
dotnet test HgssSave.slnx
```

### Portable build

```powershell
dotnet publish src/HgssSave.Cli -c Release -r win-x64 -o dist/hgss-save-win-x64
dotnet publish src/HgssSave.Cli -c Release -r linux-x64 -o dist/hgss-save-linux-x64
```

Produces a self-contained single-file executable (no .NET install required; the Windows build was verified by running it from a copy with .NET removed from PATH) plus the data files it finds beside itself: `hgss-us.symbols.json`, `hgss-us.scenes.json`, `hgss-us.badge-rules.json`, `hgss-us.scene-triggers.json`, `hgss-us.warp-spawns.json`, `hgss-us.script-refs.json`, `safe-spawns.json`, `sinnoh.json`, `presets/`, `timeline/` and `*-scenes.json`. Copy the whole folder. `dist/` is gitignored; a Linux publish is already present at `dist/hgss-save-linux-x64`. Pinned dependencies: PKHeX.Core 26.10.18 (Central Package Management), .NET 10 (`global.json`). Compiling against the NuGet package is the API-drift check.

## Commands

Every command, argument, option, environment variable and exit code is documented in [docs/cli-reference.md](docs/cli-reference.md), and `hgss-save --help` prints the same reference. The list below is a quick overview.

Timeline results use `hgss-save.timeline/v1`. HGSS reports and errors use `hgss-save.report/v1`. Diagnostics go to stderr. Exit codes follow the design doc: 0 success, 2 bad arguments, 3 unsupported save, 4 structural failure, 5 symbol failure, 6 precondition failure, 7 output conflict / I/O error, 8 unsafe operation, 9 internal error. A patch that cannot fully apply never exits 0 and never writes output.

The symbol registry (`registry/hgss-us.symbols.json`) is found via `--symbols PATH`, `$HGSS_SYMBOLS`, the CLI directory, `./hgss-us.symbols.json`, or `./registry/hgss-us.symbols.json`. Without it, numeric ids still work and names degrade (`"named": false`, map symbols null).

```powershell
hgss-save version
hgss-save inspect INPUT.sav [--symbols R] [--flags-limit N]
hgss-save validate INPUT.sav [--level structural]
hgss-save diff BEFORE.sav AFTER.sav [--max-list N] [--max-ranges N]
hgss-save patch INPUT.sav --recipe patch.json --out OUT.sav [--dry-run] [--require-symbols]
hgss-save flag get INPUT.sav FLAG_CAUGHT_LUGIA
hgss-save flag set INPUT.sav FLAG_CAUGHT_LUGIA true --out OUT.sav [--expect false]
hgss-save var get INPUT.sav VAR_PLAYER_STARTER
hgss-save var set INPUT.sav VAR_PLAYER_STARTER 2 --out OUT.sav
hgss-save bag set INPUT.sav ITEM_POTION 10 --out OUT.sav
hgss-save trainer money set INPUT.sav 50000 --out OUT.sav
hgss-save trainer badges set INPUT.sav --johto 121 [--kanto 0] [--raw] --out OUT.sav
hgss-save preset list
hgss-save preset apply hg-04-fog INPUT.sav --out OUT.sav
hgss-save story check INPUT.sav [--strict]
hgss-save story build INPUT.sav --johto 255 --out OUT.sav [--strict]
hgss-save story triggers --var VAR_UNK_4079
hgss-save story scene list [--kind gym|e4|legendary|event]
hgss-save story scene apply legendary-ho-oh INPUT.sav --out OUT.sav
hgss-save timeline scenes
hgss-save timeline maps
hgss-save timeline gyms
hgss-save timeline list --game Pt --badges 63
hgss-save timeline inspect INPUT.sav
hgss-save timeline capture INPUT.sav --id earlier --out earlier.json
hgss-save timeline build INPUT.sav --scene pt-rotom-tv --out OUT.sav
hgss-save timeline check OUT.sav --scene pt-rotom-tv
hgss-save timeline diff BEFORE.sav AFTER.sav
hgss-save party export INPUT.sav 0 --out slot0.pk4
hgss-save party create --species 157 --level 100 --out lead.pk4 [--moves 53,247,89,7]
hgss-save dex set INPUT.sav 25 --seen true --caught true --out OUT.sav
hgss-save location set INPUT.sav 73 459 246 3 --out OUT.sav [--safe-spawns PATH]
hgss-save location warp INPUT.sav 73 2 --out OUT.sav [--direction 1] [--warp-spawns PATH]
hgss-save party import INPUT.sav 0 slot0.pk4 --out OUT.sav [--expect-species 25] [--no-dex]
hgss-save party clear INPUT.sav 0 --out OUT.sav
hgss-save box export INPUT.sav 0 0 --out box00.pk4
hgss-save box import INPUT.sav 0 0 box00.pk4 --out OUT.sav [--expect-species 25] [--no-dex]
hgss-save box clear INPUT.sav 0 0 --out OUT.sav
hgss-save flags list INPUT.sav [--limit N]
hgss-save vars list INPUT.sav [--limit N]
hgss-save symbols lookup FLAG_CAUGHT_LUGIA [--kind flag]
hgss-save symbols search lugia [--kind flag,var,map,item] [--limit N]
hgss-save symbols build-registry --headers 3DS/pokeheartgold --commit <sha> [--out PATH]
hgss-save script index --scripts 3DS/pokeheartgold --commit <sha> --out registry/hgss-us.script-refs.json
hgss-save script references FLAG_CAUGHT_LUGIA [--script-refs R] [--limit N]
hgss-save fixture build fixtures/recipes/ss-violet-safe-money.json --bases <checkpoint-dir> --outdir <out>
hgss-save fixture verify <out>/ss-violet-safe-money.manifest.json --outdir <out>
hgss-save fixture record-runtime <out>/ss-violet-safe-money.manifest.json --report leveld-out/<id>/report.json
hgss-save container probe FILE
hgss-save container unwrap FILE.dsv --out OUT.sav
hgss-save blank --game HG|SS --out OUT.sav [--kind fresh-structure|erased-flash] [--trainer-name N] [--tid N] [--sid N] [--gender 0|1] [--language 1..8]
```

`--force` overwrites an existing `--out`. `--dry-run`, `--require-symbols`, `--max-ranges`, `--safe-spawns` and `--warp-spawns` apply to the HG/SS writing commands; timeline has its own option set (`--dry-run`, `--force`, `--experimental`, `--id`, `--next`, `--current`, `--scene`, `--win`, `--warp`, `--catalog`). See the reference. There is no in-place editing; writing onto the input path is refused.

## Story state: presets, badge consequences, audit

Story progress is not one number. The badge bytes, the flags and variables the gym scripts set, a derived counter (`VAR_MIDGAME_BADGES`), scene variables that gate cutscenes, and NPC visibility flags all have to agree, and `docs/archive/state-log.md` F1 and F8 show which of them move together in played saves.

- `preset apply NAME INPUT --out OUT` overwrites the whole story domain with a story milestone (28 presets: 20 played HeartGold and SoulSilver milestones, plus 8 SoulSilver checkpoints derived forward from them to fill the missing 3, 5 and 6 badge gaps, pre-Rocket and postgame Kanto states; `derived: true` in `index.json`), spawning at a Pokemon Center door. `tools/preset_boot_check.py` applies presets and asserts the live spawn in melonDS; 17 of 17 played presets current at F9 passed, and `hg-00-cherrygrove` was added later. The 8 derived SS presets are forward-validated against decomp and played milestones, not backed by a raw donor.
- `trainer badges set` changes the badge bytes and applies what the game sets for each newly gained badge (`registry/hgss-us.badge-rules.json`, from the gym scripts, checked against the saves).
- `story build INPUT --johto M --kanto K --out OUT` builds a save with the requested badges: the played preset with the most badges inside the request is the base, the rest get their gym consequences, and the result is audited.
- `story triggers --var V --map M` lists the cutscene and scene-machine triggers in the decomp (map, tiles, `VAR == value`, script, what it writes).
- `story scene list` and `story scene apply ID INPUT --out OUT` name the story points instead of asking for badges: 186 scenes (78 HeartGold, 108 SoulSilver; 64 gym, 21 Elite Four/champion, 22 legendary and Red, 79 events including rival and executive battles). A scene composes its base preset, its badge set with consequences, its own flag/variable/item writes and its warp, then audits the badge bytes, the saved warp, every expected flag/variable/item and the badge rules; exit 6 if a check fails. Actor visibility comes from the map's own init scripts (`docs/archive/state-log.md` F17), and each scene lists the file:line sources it rests on. Remaining SoulSilver gaps are listed in `docs/hgss-coverage.md`.
- `story check` reports where a save contradicts those rules. It finds nothing on the 29 played saves in the corpus and on every applied preset.

Not covered: out-of-order badge sets do not model the world prerequisites (HM gates, scene machines such as `VAR_SCENE_ROCKET_TAKEOVER`); use a preset for a coherent state. Distribution events and key items, clock-gated encounters, roaming beasts, Rocket-disguise avatar bits, Rotom appliance state, Battle Frontier, Silph Rotom room, Cianwood winch, Vermilion gym cans, and active cutscenes or battles are outside this staging model. Details and the open list are in `docs/archive/state-log.md` and [HG/SS coverage](docs/hgss-coverage.md).

## Teleport by warp (`location warp`) and the warp table

`location set` accepts only tuples in `fixtures/safe-spawns.json` because per-tile walkability is not decoded (`docs/archive/coverage-gaps.md`). `location warp INPUT MAP WARP` teleports without needing it: it sets flag `0x966` and the saved dynamic warp, and on Continue the game spawns the player on warp event WARP of MAP with freshly built actors (`field_warp_tasks.c` `FieldTask_ContinueGame_Normal`; the game uses the same path after the Hall of Fame). Runtime-checked in headless melonDS on 7 of 7 sampled targets, with the live player location matching the zone-event warp tile (`docs/archive/state-log.md` F5, `tools/dynwarp_probe.py`).

`registry/hgss-us.warp-spawns.json` is the warp table the command validates against, built by `tools/zone_spawn_index.py --decomp DIR --out ...` from the pinned decomp zone-event files (it is bundled beside the exe). `tools/spawn_registry_check.py` compares the table against `safe-spawns.json`; that check explains 0 of 20 because safe spawns are free-roam tiles, not warp tiles, so it is the wrong test for this table and is kept only as a record.

## Timeline: Platinum, Black and White

`timeline` works on raw 512 KiB Platinum, Black and White saves and emits `hgss-save.timeline/v1`. The catalog holds 45 checkpoints: 23 recorded from real saves and 22 derived forward by `tools/derive_checkpoints.py`. Derived records carry `derivedFrom`, a `derivation` string with source citations, `previousSha256` chained to their parent's `sourceSha256`, and `sourceSha256` computed from the canonical modeled state rather than a raw save hash. `--scene` accepts recorded or derived bases; `--next` follows `previousSha256` and is intentionally ambiguous at derived branches (exit 6 when more than one child exists).

The 187 timeline scenes are 71 Platinum (55 in `platinum-scenes.json`, 16 in `league-scenes.json`) and 116 original Black/White (57 in `bw-league-scenes.json`, 59 in `unova-scenes.json`; 63 Black and 53 White across all four files). Platinum has 1,213 named warp points over 498 maps in `sinnoh.json` and 8 gym victory rules for `--win LEADER`; `--warp` takes `NAME,INDEX` or `MAP,X,Y,DIRECTION`. Black/White placement writes the special location at field `0x38..0x54` with direction 1 north, whole-tile `height` or `height16` in 1/4096 tile units, and refuses to run when `work[0x4041]` would dispatch a Continue script.

Modeled state is badges, persistent flags (0..2911), work variables (288 indices for Platinum, 318 for Black/White), the key-item pocket, location/warp and the named byte regions in `docs/timeline.md`. Party, boxes, trainer identity, clock, most normal-pocket items, running scripts, cutscene actors and active battles are inherited from the input base. The exception is Platinum `GymVictory.Win`, which awards a TM, and HG/SS badge consequences and presets, which model the TM/HM pockets. Gaps and deliberately excluded scenes are listed in [docs/timeline.md](docs/timeline.md#scene-catalog).

## Patch recipes

```json
{
  "schema": "hgss-save.patch/v1",
  "game": "HG",
  "base_sha256": "<input-sha256>",
  "symbol_registry": "hgss-us@<commit>",
  "operations": [
    {"op": "flag.set", "id": "FLAG_CAUGHT_LUGIA", "value": true, "expect": false},
    {"op": "variable.set", "id": "VAR_PLAYER_STARTER", "value": 2},
    {"op": "trainer.money.set", "value": 50000},
    {"op": "inventory.quantity.set", "item": "ITEM_POTION", "quantity": 10},
    {"op": "party.slot.import", "slot": 0, "file": "lugia.pk4", "expect_species": 249},
    {"op": "box.slot.clear", "box": 0, "slot": 0}
  ],
  "assert": [{"field": "trainer.money", "equals": 50000}, {"field": "party.0.species", "equals": 249}]
}
```

Ids accept names or numbers (`279`, `0x117`). Operations are idempotent `set` semantics with expected-original-state checks; conflicting writes to one field are rejected. Every operation re-reads from the exported save before the report is accepted. Party/box imports take known-good `.pk4` templates (136-byte stored or 236-byte party, PK4 checksum verified, species 1..493); they are never synthesized from a bare species id. File paths resolve relative to the recipe directory.

## Safety model

1. Strict open: exact size, HG/SS identity for the original commands and Platinum/Black/White identity for `timeline`, valid checksums, and (HG/SS) intact active general/storage copies with independent partitions and revision-counter selection. Anything else is refused, never repaired.
2. Plan against the pristine save (game/base-sha/registry checks, preconditions, conflict detection). `--dry-run` stops here.
3. Apply to one in-memory save, serialize via PKHeX, re-parse, re-check postconditions and assertions.
4. Byte audit: every changed byte must be a requested write, a measured no-export-bookkeeping byte, or a recomputed checksum footer. Anything else fails the run. Output commits atomically (temp file + rename into a new path).

`validate` reports structural validity only (`"semantic": "not-evaluated"`). A CRC-valid save is not a story-valid save: flags, variables and items are audited, but actors, positions and script context need the warp table and the map's init scripts, which is what the scene layer composes. Start fixtures from legitimately played saves near the event, not teleported early saves.

## Symbol registry

`registry/hgss-us.symbols.json` maps `FLAG_*`, `VAR_*`, `MAP_*`, `ITEM_*`, `SPECIES_*`, `MOVE_*` names to ids, compiled from `pret/pokeheartgold` at commit `4e9563397ab4e5c407271472935f9e270ac6a804` (local checkout at `3DS/pokeheartgold`). Writable kinds are `persistent_flag` and `save_work` only; map-temp flags (`FLAG_MAPTEMP_*`), `FLAG_TEMP_x*`, temp/object-gfx vars (`0x4000-0x402F`), and special vars (`0x8000+`) are classified and rejected as writes. Rebuild offline with:

```powershell
hgss-save symbols build-registry --headers 3DS/pokeheartgold --commit <sha> --out registry/hgss-us.symbols.json
```

The builder evaluates `#define` integer expressions with a restricted evaluator (no C toolchain, no eval). Non-integer or unresolvable macros are listed under `skipped`, never guessed. `source-manifest.json` records the commit and per-kind counts.

## Script references

`registry/hgss-us.script-refs.json` indexes every `FLAG_*`/`VAR_*`/`ITEM_*` read or write in `files/fielddata/script/scr_seq/*.s` at the pinned commit, with file:line evidence and the enclosing `ScrDef` label. Access is `read` (`GoToIfSet`, `Compare`, ...), `write` (`SetFlag`, `SetVar`, `GiveItem`, ...), or `check` (`HasItem`, ...). Rebuild offline with:

```powershell
hgss-save symbols build-registry --headers 3DS/pokeheartgold --commit <sha> [--out PATH]
hgss-save script index --scripts 3DS/pokeheartgold --commit <sha> --out registry/hgss-us.script-refs.json
```

Example evidence used by the Lugia fixture: `SetFlag FLAG_CAUGHT_LUGIA` in `scr_seq_0104_D40R0107.s:112`, `GoToIfSet FLAG_CAUGHT_LUGIA` in `scr_seq_0103_D40R0104.s:34`, `HasItem ITEM_SILVER_WING` in `scr_seq_0884_T24R0801.s:46`.

## Fixtures

`fixtures/recipes/*.json` stage curated story states from legitimately played base saves (never committed; resolve via `--bases DIR`). `fixtures/safe-spawns.json` records verified map/x/y spawns taken from real saves (Violet, Azalea, Mahogany, Blackthorn, New Bark, Route 38 gatehouse, Dragons Den Shrine, Cherrygrove). Build and verify with:

```powershell
hgss-save fixture build fixtures/recipes/ss-violet-safe-money.json --bases <checkpoint-dir> --outdir <out> [--force]
hgss-save fixture verify <out>/ss-violet-safe-money.manifest.json --outdir <out>
hgss-save fixture record-runtime <out>/ss-violet-safe-money.manifest.json --report leveld-out/<id>/report.json
```

Level D runs headless via `tools/leveld_run.py` on the melonDS-MCP native core (boot matrix + continue-to-overworld for Violet, Lugia, Kanto in `docs/archive/runtime-results.md`); the manual checklist in `docs/archive/runtime-validation.md` remains for event-movie observation. Field knowledge — how story state is stored, how scripts read it, containers, and the full issue log — lives in `docs/archive/story-state-field-knowledge.md`.

## Format notes (HG/SS)

- Active general and storage blocks can live in opposite partitions; selection uses major/minor revision counters (`SAV4.cs:180-184`, `SAV4BlockDetection.cs:19-33`), not checksums.
- `SetWork` takes a zero-based slot (`varId - 0x4000`, `SAV4.cs:552-553`); `SetEventFlag` takes the flag number directly (`SAV4.cs:545-550`).
- `sav.Inventory` builds a detached bag; writes require `CopyTo` (`PlayerBag4HGSS.cs:26-31`). HMs cap at 1 and over-full writes are errors, never clamps (`PlayerBag4HGSS.cs:33-38`).
- PKHeX pouch array lengths differ from physical pocket sizes (192 general ids for 165 slots, 13 battle ids for 30 slots); the CLI clamps to physical slots and ignores phantom general indices.
- `Write()` normalizes exports (box-changed bits `0x3FFFF`, backup CRCs, extra-block footers), so no-edit exports are not byte-identical; the audit derives this baseline from PKHeX itself.
- Containers: raw `0x80000` is the only editable input. DeSmuME `.dsv` (raw + `0x7A` footer ending `|-DESMUME SAVE-|`) can be probed/unwrapped explicitly, never stripped implicitly.

## Verification

`dotnet test` runs 128/128 portable tests covering strict open/reject paths, flag/var/money/bag/party/box/location/dex round-trips, aliasing, transaction policy, byte audit, containers, fixture parsing, manifest runtime round-trips, safe-spawn gating, registry spot checks, presets, scenes and timeline stages. `python3 tools/registry_checks.py` runs 1129 checks with 0 failures. All 187 timeline scenes pass `build`/`check`, all 186 HG/SS scenes pass strict `story scene apply`, and `tools/verify_timeline.py` verifies 23 recorded and 22 derived checkpoints. Emulator boots were sampled on 27 Unova scenes, 12 BW gym scenes and 1 Platinum scene; the headless boot matrix in `docs/scene-boot-matrix.md` still reflects the earlier 80-scene HeartGold registry, so the 106 new or changed HG/SS scenes do not have per-scene live boot proof.

Real saves in `3DS/hgss-saves` verify inspect/patch/diff and all thirty committed fixtures on the same-trainer M@ster/Master lineage plus early/post-game, HG and event-distribution files (Falkner, Bugsy, Whitney, Morty, Chuck, Jasmine, Olivine pre-Jasmine, Violet, Azalea, Goldenrod, Burned Tower pre-state, Ecruteak, Cianwood, Mahogany, Pryce, Radio Tower, E4 pre-challenge, Kyogre pre-state, Blackthorn/Clair, Kimono dance, Lugia pre-event, Ho-Oh rebattle, E4 Champion, Kanto gyms, Kanto events, Kanto complete, legendary cluster, Dragons Den shrine, Celebi time-travel pre-state, Arceus event pre-state, Spiky-Pichu event pre-state, Enigma Stone pre-state, Rotom appliance-room pre-state); Pearl/Platinum/White saves are correctly rejected with exit 3 by the HG/SS commands (Platinum, Black and White are accepted by `timeline`). Every HG/SS fixture boots headless via `tools/leveld_run.py` (Violet, Lugia, Kanto continue to overworld with live-spawn asserts against the RAM Location struct; all others boot under their ROMs with live-spawn asserts; menu/overworld `.mcpr` savestates capture and restore); `fixture record-runtime` writes the headless result back into each manifest's `runtime_result`. The script index (9960 refs, 965 symbols) cross-checks Lugia/Ho-Oh/bell/wing/Kimono/Celebi/Arceus/Pichu/Enigma/Rotom/Burned Tower/Kyogre story paths, and `fixtures/event-prereqs.json` records per-beat reads/writes with file:line evidence plus observed values (13 beats). Runtime in-game behavior (boot, event trigger, re-save round-trip in melonDS) is covered for the scene layer by the recorded fight proofs in `docs/archive/runtime-results.md` (frame numbers and on-screen enemy strings); the remaining fixtures follow the manual checklist in `docs/archive/runtime-validation.md`.

## Research log

`docs/archive/state-log.md` records what diffing the real saves against the decomp and PKHeX has shown (flag families, non-monotonic progress, the save's position and actor state, the flag-0x966 spawn path). Tools: `tools/corpus_census.py`, `tools/lineage_diff.py`, `tools/residual_diff.py`, `tools/field_locations.py`, `tools/state_delta.py` (census delta to recipe, verified by replay); outputs in `research/`. Original saves are never modified.

## License

Links PKHeX.Core (GPL-3.0-or-later); treat distributed builds as GPL-covered. The registry stores extracted identifiers plus provenance, not decompilation sources. Do not redistribute ROMs or user saves.
