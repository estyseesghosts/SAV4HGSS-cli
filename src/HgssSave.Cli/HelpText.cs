namespace HgssSave.Cli;

/// <summary>
/// Full command reference printed by <c>hgss-save --help</c>. Kept in step with docs/cli-reference.md;
/// every option here corresponds to an <c>Args.Option</c>/<c>Args.Flag</c> read in Commands.cs.
/// </summary>
internal static class HelpText
{
    internal const string Full = """
hgss-save: raw-save inspector, patcher and story-state staging tool for HeartGold, SoulSilver, Platinum, Black and White (PKHeX.Core engine).

USAGE
  hgss-save COMMAND [ARGS] [OPTIONS]
  hgss-save --help | -h | help       print this reference (any command followed by --help does too)

Stdout is one JSON document: hgss-save.timeline/v1 for timeline commands, hgss-save.report/v1 otherwise; diagnostics go to stderr.
Exit codes: 0 ok, 2 bad arguments, 3 unsupported save, 4 structural failure, 5 symbol failure,
            6 precondition failure, 7 output conflict / I/O error, 8 unsafe operation, 9 internal error.
Writing commands never edit in place: --out must be a new path (or pass --force to overwrite it),
and a patch that cannot fully apply exits non-zero without writing anything.
Flag/var/item IDs accept a symbol name, decimal, or 0x-hex. All other numbers are decimal. Booleans are true|false|1|0.

TIMELINE COMMANDS (Platinum, Black, White; raw 512 KiB saves; Black 2/White 2, Pearl/Diamond rejected)
  timeline scenes                                        list 187 bundled scene definitions (71 Pt, 63 B, 53 W; validated, unique ids)
  timeline maps                                          list 498 Platinum maps and 1213 warp points for --warp NAME,INDEX
  timeline gyms                                          list the 8 Platinum gym victory rules for --win LEADER
  timeline list [--game Pt|B|W] [--id ID] [--catalog DIR] [--badges MASK] [--flag N=0|1 ...] [--work N=VALUE ...]
  timeline inspect INPUT                                 print checkpoint summary, flags and work
  timeline capture INPUT --id ID --out OUT [--after PRIOR] [--force]
                                                         write a checkpoint record; --after checks same trainer, later clock, nondecreasing badges
  timeline build INPUT --out OUT [--id ID|--next|--current] [--scene ID] [--catalog DIR]
                 [--badges MASK] [--flag N=0|1 ...] [--work N=VALUE ...] [--experimental] [--win LEADER]
                 [--warp NAME,INDEX|MAP,X,Y,DIRECTION_OR_HEIGHT] [--dry-run] [--force]
                                                         export one checkpoint or scene (45 checkpoints: 23 recorded, 22 derived);
                                                         --scene accepts recorded or derived bases and limits options to --out/--force/--dry-run;
                                                         --next follows previousSha256 and is intentionally ambiguous at derived branches;
                                                         --warp requires --experimental (BW uses direction 1 north and height/height16)
  timeline diff BEFORE AFTER                             badges, flags, work and region differences
  timeline check INPUT [--scene ID] [--id ID] [--catalog DIR]
                                                         exact checkpoint match; --scene also audits the staged scene

READ-ONLY COMMANDS
  version [--symbols PATH]
  inspect INPUT [--symbols PATH] [--flags-limit N]       identity, trainer, party, boxes, bag, set flags (default 200)
  validate INPUT [--level structural] [--symbols PATH]   checksums and block integrity only
  diff BEFORE AFTER [--max-list N] [--max-ranges N] [--symbols PATH]
                                                         semantic and byte-range diff (defaults 200 and 40)
  flag get INPUT ID [--symbols PATH]                     ID: FLAG_* name or number
  var get INPUT ID [--symbols PATH]                      ID: VAR_* name or number
  story check INPUT [--badge-rules PATH] [--strict] [--symbols PATH]
                                                         audit badges against what the game sets for them (flags, vars, counters)
  story build INPUT --johto MASK [--kanto MASK] --out OUT [--presets DIR] [--badge-rules PATH]
                 [--warp-spawns PATH] [--safe-spawns PATH] [--force] [--strict] [--use-input-as-base]
                                                       Base = the played-save preset with the most badges inside the request, then the
                                                       remaining badges with their consequences; audits and lists locked field moves
  story scene list [--kind gym|e4|legendary|event] [--scenes PATH]
                                                       186 scenes (78 HG, 108 SS): base preset, badges, map and warp
  story scene apply ID INPUT --out OUT [--scenes PATH] [--presets DIR] [--badge-rules PATH]
                                                       compose one scene (base preset, badge consequences, its flag/item ops and warp),
                                                       then audit badges, warp tile, expected flags and story check; exits 6 if a check fails
  story triggers [--var NAME] [--map NAME|ID] [--scene-triggers PATH]
                                                         cutscene/scene triggers from the decomp: map, tiles, VAR == value, script, what it writes
  preset list [--presets DIR]                            28 story presets (20 played, 8 forward-derived; JSON index)
  flags list INPUT [--limit N] [--symbols PATH]          all set persistent flags (default 5000)
  vars list INPUT [--limit N] [--symbols PATH]           all non-zero save variables (default 500)
  party export INPUT SLOT --out FILE.pk4 [--force]       SLOT 0..5
  party create --species N --level N --out FILE.pk4 [--moves a,b,c,d] [--ot NAME] [--tid N] [--sid N]
                 [--language N] [--nickname NAME]
                                                         build a staging .pk4 (no input save; level-up moves by default)
                                                         OT max 7 UTF-16 units, nickname max 10
  box export INPUT BOX SLOT --out FILE.pk4 [--force]     BOX 0..17, SLOT 0..29

WRITING COMMANDS (all require --out OUT.sav; all accept the common patch options below)
  patch INPUT --recipe PATCH.json --out OUT.sav          apply a hgss-save.patch/v1 recipe
  flag set INPUT ID true|false --out OUT [--expect true|false]
  var set INPUT ID VALUE --out OUT [--expect N]          VALUE 0..65535
  bag set INPUT ITEM QUANTITY --out OUT [--expect N]     ITEM: ITEM_* name or number; QUANTITY 0..999
  trainer money set INPUT VALUE --out OUT [--expect N]
  trainer badges set INPUT [--johto MASK] [--kanto MASK] [--raw] [--badge-rules PATH] --out OUT
                                                       MASK 0..255, bit n = badge n (Johto: Zephyr..Rising; Kanto: Boulder..Earth).
                                                       Also applies what the game does when each new badge is won (gym-script
                                                       flags, TM item, VAR_MIDGAME_BADGES); --raw writes only the badge bytes
  preset apply NAME INPUT --out OUT [--presets DIR]    overwrite the whole story state with a named milestone (see preset list)
  dex set INPUT SPECIES --seen BOOL --caught BOOL --out OUT   SPECIES 1..493
  location set INPUT MAP X Y Z --out OUT [--safe-spawns PATH] refuses tiles not in safe-spawns.json
  location warp INPUT MAP WARP --out OUT [--direction 0..3] [--warp-spawns PATH]
                                                       teleport to warp event WARP of MAP (sets flag 0x966 and the
                                                       saved dynamic warp; Continue then spawns on that warp tile)
  location warp INPUT MAP -1 --x X --y Y --out OUT     free spawn on an arbitrary tile (walkability not checked):
                                                       warp id -1 makes the game keep the stored coordinates (field_warp_tasks.c:206)
  party import INPUT SLOT FILE.pk4 --out OUT [--expect-species N] [--no-dex]
  party clear INPUT SLOT --out OUT
  box import INPUT BOX SLOT FILE.pk4 --out OUT [--expect-species N] [--no-dex]
  box clear INPUT BOX SLOT --out OUT

  Common patch options:
    --out PATH            output save (always required; with --dry-run nothing is written)
    --force               overwrite an existing --out
    --dry-run             plan and report only; write nothing
    --require-symbols     reject numeric ids that have no matching registry symbol
    --max-ranges N        cap on byte ranges listed in the audit report (default 40)
    --safe-spawns PATH    safe-spawn list for location.set (or env HGSS_SAFE_SPAWNS)
    --warp-spawns PATH    warp table for location.warp (or env HGSS_WARP_SPAWNS)
    --badge-rules PATH    badge consequence rules for trainer badges.set and recipes (or env HGSS_BADGE_RULES)
    --symbols PATH        symbol registry (or env HGSS_SYMBOLS)
    --expect VALUE        refuse unless the field currently holds VALUE (flag/var/bag/money)

SYMBOL AND SCRIPT-INDEX COMMANDS
  symbols lookup NAME [--kind flag|var|map|item|species|move] [--symbols PATH]
  symbols search QUERY [--kind K1,K2] [--limit N] [--symbols PATH]       default limit 50
  symbols build-registry --headers DIR --commit SHA [--out PATH] [--registry-id ID] [--project NAME]
                                                         defaults: hgss-us.symbols.json, hgss-us, pokeheartgold
  script index --scripts DIR --commit SHA [--out PATH] [--project NAME]
                                                         DIR: decomp checkout or its scr_seq directory
  script references SYMBOL [--script-refs PATH] [--limit N]              default limit 100; env HGSS_SCRIPT_REFS

FIXTURES
  fixture build RECIPE.json --outdir DIR [--bases DIR] [--force] [--max-ranges N] [--safe-spawns PATH] [--symbols PATH]
  fixture verify MANIFEST.json [--outdir DIR]
  fixture record-runtime MANIFEST.json --report REPORT.json              report from tools/leveld_run.py

CONTAINERS AND BLANK SAVES
  container probe FILE                                   classify raw / DeSmuME .dsv / other
  container unwrap FILE --out OUT [--force] [--symbols PATH]
  blank --game HG|SS --out OUT [--kind fresh-structure|erased-flash] [--trainer-name N] [--tid N] [--sid N]
        [--gender 0|1] [--language 1..8, default 2] [--force] [--symbols PATH]

DATA FILES AND LOOKUP ORDER
  --symbols PATH, $HGSS_SYMBOLS, hgss-us.symbols.json beside the executable, ./hgss-us.symbols.json,
  ./registry/hgss-us.symbols.json. Without a registry numeric ids still work; names are unavailable.
  HGSS data beside the exe: hgss-us.scenes.json (186), presets/ (28, index.json),
  hgss-us.badge-rules.json, hgss-us.warp-spawns.json, safe-spawns.json,
  hgss-us.scene-triggers.json, hgss-us.script-refs.json.
  Timeline data beside the exe: <name>-scenes.json (187, excluding hgss-us.scenes.json),
  timeline/*.json (45 checkpoints), sinnoh.json (Platinum warps and gym rules).
  Env overrides: $HGSS_SCENES, $HGSS_PRESETS, $HGSS_BADGE_RULES, $HGSS_WARP_SPAWNS,
  $HGSS_SAFE_SPAWNS, $HGSS_SCENE_TRIGGERS, $HGSS_SCRIPT_REFS. --catalog DIR replaces timeline/.

See docs/cli-reference.md for details and examples.
""";
}
