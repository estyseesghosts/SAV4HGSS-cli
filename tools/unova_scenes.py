"""Compile non-gym Black and White story scenes from both local BW1 archives.

Run with the local Aletheia checkout path as the sole argument.
Every hardcoded script, event and frame-table offset is asserted against both
``extract`` (Black) and ``extract_white`` (White) before writing.
The five data/a members that differ between the titles (a/0/2/6, a/0/8/6,
a/1/2/6, a/1/7/8, a/2/3/1) are not used by these scenes.
"""
from __future__ import annotations

import json
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TREE = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1] / 'aletheia')
REGISTRY = Path(__file__).resolve().parents[1] / 'registry'
TIMELINE = REGISTRY / 'timeline'
OUTPUT = REGISTRY / 'unova-scenes.json'

# SCRIPT_SYS_FindSceneScript (ov010/script_sys.c:536) selects the map-entry
# script by matching a saved work index (0x4000..0x7FFF) in the zone's trailing
# scene table. EVENTDATA_SYSTEM_SearchPosEvent (ov010/eventdata_system.c:660)
# applies the same work gate to a step-on EventRec.
GATE_SRC = 'aletheia/src/game/ov010/script_sys.c:536'
POS_SRC = 'aletheia/src/game/ov010/eventdata_system.c:660'
HIT_SRC = 'aletheia/src/game/ov010/eventdata_system.c:1163'
SET_SRC = 'aletheia/src/game/ov010/script_work_cmd.c:423'
CLR_SRC = 'aletheia/src/game/ov010/script_work_cmd.c:432'
WORK_SRC = 'aletheia/src/game/ov010/script_work_cmd.c:520'
LOC_SRC = 'aletheia/src/game/ov020/event_mapchange.c:758'
DIR_SRC = 'aletheia/src/game/ov020/event_mapchange.c:2040'
NPC_SRC = 'aletheia/src/game/ov010/fldmmdl.c:470'
CHECK_SRC = 'aletheia/src/game/ov021/field_event_check.c:1217'
LIMITATIONS = (
    'Party, boxes, clock and trainer identity come from the base checkpoint. '
    'An active script, battle or cutscene cannot be represented in a save; '
    'Continue recreates the map actors and runs the armed gate.'
)


@dataclass(frozen=True)
class Spec:
    id: str
    title: str
    kind: str
    base: str
    next_base: str | None
    map: int
    zone: int
    x: int
    y: int
    height16: int
    direction: int
    trigger: str  # 'frame' or 'pos'
    gate_off: int
    gate_words: tuple[int, ...]
    script_off: int
    script_at: int
    script_words: tuple[int, ...]
    arming: str
    forward: str
    set: tuple[int, ...] = ()
    clear: tuple[int, ...] = ()
    work: dict[int, int] = field(default_factory=dict)
    require_set: tuple[int, ...] = ()
    require_clear: tuple[int, ...] = ()
    require_work: dict[int, int] = field(default_factory=dict)
    extra_sources: tuple[str, ...] = ()


class Archives:
    """Load both Black and White zone tables and assert member equality."""

    def __init__(self, tree: Path) -> None:
        sys.path.insert(0, str(tree / 'tools/assets'))
        import narc
        import scripts
        import zones

        self._scripts = scripts
        self._narc = narc
        self._versions: list[tuple[Any, Any, Any]] = []
        for name in ('extract', 'extract_white'):
            def load(part: str) -> Any:
                return narc.parse_file(tree / name / 'data/a' / part)

            self._versions.append(
                (zones.parse_table(load('0/1/2').read(0)), load('1/2/5'),
                 load('0/5/7'))
            )

    def member(self, zone: int, script: bool = True) -> bytes:
        values = [
            s.read(2 * zone) if script else e.read(t[zone]['zone_perm'])
            for t, e, s in self._versions
        ]
        if values[0] != values[1]:
            raise ValueError(f'Black/White archive mismatch for zone {zone}')
        return values[0]

    def zone_perm(self, zone: int) -> int:
        perms = {t[zone]['zone_perm'] for t, _, _ in self._versions}
        if len(perms) != 1:
            raise ValueError(f'Black/White zone_perm mismatch for zone {zone}')
        return perms.pop()

    def script_id(self, zone: int) -> int:
        ids = {t[zone]['script_id'] for t, _, _ in self._versions}
        if len(ids) != 1:
            raise ValueError(f'Black/White script_id mismatch for zone {zone}')
        return ids.pop()

    def check_event(self, zone: int, offset: int,
                    expected: tuple[int, ...]) -> None:
        data = self.member(zone, script=False)
        got = struct.unpack_from('<' + 'H' * len(expected), data, offset)
        if got != expected:
            raise ValueError(f'a/1/2/5 #{self.zone_perm(zone)}+{offset:#x}: '
                             f'{got} != {expected}')

    def check_script(self, zone: int, entry_off: int, word_off: int,
                     expected: tuple[int, ...], script_id: int) -> None:
        data = self.member(zone, script=True)
        parsed = self._scripts.parse_subfile(data)
        if parsed['kind'] != 'script' or entry_off not in parsed['entries']:
            raise ValueError(f'a/0/5/7 #{2 * zone}+{entry_off:#x}: '
                             'not a script entry')
        if (script_id < 1 or script_id > len(parsed['entries'])
                or parsed['entries'][script_id - 1] != entry_off):
            raise ValueError(f'a/0/5/7 #{2 * zone}: script {script_id} is not '
                             f'entry {entry_off:#x}')
        got = struct.unpack_from('<' + 'H' * len(expected), data, word_off)
        if got != expected:
            raise ValueError(f'a/0/5/7 #{2 * zone}+{word_off:#x}: '
                             f'{got} != {expected}')


def checkpoint(name: str) -> dict[str, Any]:
    path = TIMELINE / f'{name}.json'
    if not path.is_file():
        raise ValueError(f'Unknown checkpoint {name}')
    return json.loads(path.read_text())['state']


def verify_forward(spec: Spec, base: dict[str, Any],
                   following: dict[str, Any] | None) -> None:
    """Require every staged change to move forward from the base."""
    flags = set(base['flags'])
    work = base['work']
    for flag in spec.require_set:
        if flag not in flags:
            raise ValueError(f'{spec.id}: requireSet {flag} fails on '
                             f'{spec.base}')
    for flag in spec.require_clear:
        if flag in flags:
            raise ValueError(f'{spec.id}: requireClear {flag} fails '
                             f'on {spec.base}')
    for index, value in spec.require_work.items():
        if work[index] != value:
            raise ValueError(f'{spec.id}: requireWork {index}={value} fails '
                             f'on {spec.base}')
    for flag in spec.set:
        if flag in flags or flag == 0x966:
            raise ValueError(f'{spec.id}: invalid set flag {flag}')
    for flag in spec.clear:
        if flag not in flags or flag == 0x966:
            raise ValueError(f'{spec.id}: invalid clear flag {flag}')
    if set(spec.set) & set(spec.clear):
        raise ValueError(f'{spec.id}: conflicting flag transition')
    for index, value in spec.work.items():
        if not 0 <= index < len(work) or work[index] == value:
            raise ValueError(f'{spec.id}: invalid work write {index}={value}')
    if following is None:
        return
    # Later checkpoints can re-set a clear flag or clear a transient one
    # (for example trainer/event flags in the 24xx range), so only the
    # immediate transition from the base is required for flags. Work writes
    # still have to move toward the next recorded state.
    next_work = following['work']
    for index, value in spec.work.items():
        if not work[index] < value <= next_work[index]:
            raise ValueError(f'{spec.id}: work[{index}]={value} is not '
                             f'between {spec.base} and {spec.next_base}')


def compile_scene(archives: Archives, spec: Spec) -> dict[str, Any]:
    if spec.base.startswith('black-'):
        game = 'B'
    elif spec.base.startswith('white-'):
        game = 'W'
    else:
        raise ValueError(f'{spec.id}: bad base {spec.base}')
    if not (1 <= spec.map <= 426 and 0 <= spec.x <= 65535 and
            0 <= spec.y <= 65535 and 1 <= spec.direction <= 4 and
            0 <= spec.height16 <= 524287):
        raise ValueError(f'{spec.id}: invalid placement')
    if spec.trigger == 'pos' and len(spec.gate_words) != 11:
        raise ValueError(f'{spec.id}: EventRec needs 11 words')
    if spec.trigger == 'frame' and len(spec.gate_words) != 3:
        raise ValueError(f'{spec.id}: frame entry needs 3 words')
    archives.check_event(spec.zone, spec.gate_off, spec.gate_words)
    script_id = spec.gate_words[2] if spec.trigger == 'frame' else spec.gate_words[0]
    archives.check_script(spec.zone, spec.script_off, spec.script_at,
                          spec.script_words, script_id)
    base = checkpoint(spec.base)
    if base['game'] != game:
        raise ValueError(f'{spec.id}: title mismatch with {spec.base}')
    following = checkpoint(spec.next_base) if spec.next_base else None
    verify_forward(spec, base, following)

    perm = archives.zone_perm(spec.zone)
    script_id = archives.script_id(spec.zone)
    gate_hex = ''.join(f'{w:04x}' for w in spec.gate_words)
    if spec.trigger == 'frame':
        gate_ref = (f'a/1/2/5 #{perm}+{spec.gate_off:#x}: {gate_hex} = '
                    f'work[{spec.gate_words[0] - 0x4000}]'
                    f'={spec.gate_words[1]} selects script '
                    f'{spec.gate_words[2]}')
        gate_src = GATE_SRC
    else:
        gate_ref = (f'a/1/2/5 #{perm}+{spec.gate_off:#x}: '
                    f'EventRec({spec.gate_words[0]}, val'
                    f'{spec.gate_words[1]}, 0x{spec.gate_words[2]:x}, '
                    f'chk{spec.gate_words[3]}, area='
                    f'({spec.gate_words[5]},{spec.gate_words[6]},'
                    f'{spec.gate_words[7]},{spec.gate_words[8]},'
                    f'h{spec.gate_words[9]}))')
        gate_src = POS_SRC
    op_hex = ' '.join(f'{w:04x}' for w in spec.script_words)
    sources = [
        gate_ref,
        gate_src,
        (f'a/0/5/7 #{2 * spec.zone}+{spec.script_off:#x} entry, '
         f'+{spec.script_at:#x}: {op_hex}'),
        f'a/0/0/3 #{script_id}',
        SET_SRC, CLR_SRC, WORK_SRC, LOC_SRC, DIR_SRC,
    ]
    if spec.trigger == 'pos':
        sources.extend([HIT_SRC, CHECK_SRC])
    if spec.require_set or spec.require_clear:
        sources.append(NPC_SRC)
    if spec.next_base:
        sources.append(f'{spec.base} -> {spec.next_base} forward state')
    sources.extend(spec.extra_sources)

    notes = (f'Arming: {spec.arming} Forward transition: {spec.forward} '
             f'{LIMITATIONS}')
    scene: dict[str, Any] = dict(
        id=spec.id, title=spec.title, kind=spec.kind, base=spec.base,
        map=spec.map, x=spec.x, y=spec.y, direction=spec.direction,
        set=sorted(spec.set), clear=sorted(spec.clear),
        work={str(k): v for k, v in sorted(spec.work.items())},
        sources=sources, notes=notes, height16=spec.height16,
    )
    if spec.require_set:
        scene['requireSet'] = sorted(spec.require_set)
    if spec.require_clear:
        scene['requireClear'] = sorted(spec.require_clear)
    if spec.require_work:
        scene['requireWork'] = {
            str(k): v for k, v in sorted(spec.require_work.items())
        }
    return scene
SCENES: tuple[Spec, ...] = (
    # ------------------------------------------------------------------ Black
    Spec(
        id='black-bianca-house', title='Bianca argues with her father',
        kind='story', base='black-00', next_base='black-01',
        map=392, zone=392, x=5, y=10, height16=0, direction=1,
        trigger='frame', gate_off=0xAA, gate_words=(16504, 0, 3),
        script_off=0x43, script_at=0x105,
        script_words=(35, 0x200, 36, 0x202, 40, 0x4078, 1),
        arming=('This scene stages the post-beat state, not a live gate: '
                'work[120]=0 selects script 3 on map load, and staging '
                'work[120]=1 disarms that gate so Continue shows the settled '
                'house state matching black-01.'),
        forward=('Script 3 sets flag 512, clears flag 514 and stores '
                 'work[120]=1, then Bianca tells her father she is old enough '
                 'to travel; black-01 records work[120]=1 and flag 512 set.'),
        set=(512,), work={120: 1}, require_clear=(514,),
    ),
    Spec(
        id='black-center-pc-tour',
        title='Juniper demonstrates the Pokemon Center PC',
        kind='story', base='black-00', next_base='black-01',
        map=398, zone=398, x=6, y=19, height16=0, direction=1,
        trigger='frame', gate_off=0x1F0, gate_words=(16507, 2, 7),
        script_off=0x194, script_at=0x2be,
        script_words=(40, 0x407B, 3, 40, 0x407A, 1),
        arming=('work[123]=2 selects the PC tutorial scene script on map '
                'load from the opening 0-badge state; base work[123] is 0.'),
        forward=('Script 7 sets flags 511, 520, 521, 522 and 638, clears '
                 'flags 523, 524, 525, 637, 675 and 505, stores work[123]=3 '
                 'and work[122]=1; black-01 records work[123]=3.'),
        work={123: 2}, require_clear=(511,), require_set=(675,),
    ),
    Spec(
        id='black-cheren-plasma-power',
        title='Cheren challenges Team Plasma over liberation',
        kind='plasma', base='black-02', next_base='black-03',
        map=202, zone=202, x=52, y=14, height16=0, direction=1,
        trigger='pos', gate_off=0x26C,
        gate_words=(1, 0, 16571, 0, 0, 52, 13, 1, 3, 0, 0),
        script_off=0x3F, script_at=0x14a,
        script_words=(40, 0x40BB, 1, 35, 0x2A5,
                                       40, 0x4097, 1, 35, 0x97D),
        arming=('This scene stages the post-beat state, not a live gate: '
                'work[187]=0 arms the step-on EventRec at (52,13)..(52,15), '
                'and staging work[187]=1 disarms it after applying its '
                'flag and work effects.'),
        forward=('Script 1 plays Cheren and Team Plasma debating freedom, '
                 'stores work[187]=1 and work[151]=1, and sets flags 677 '
                 'and 2429; black-03 records work[187]=1 and flag 677 set '
                 '(flag 2429 is absent from the later donor but is set by '
                 'the script and staged here).'),
        set=(677, 2429), work={187: 1, 151: 1},
    ),
    Spec(
        id='black-relic-castle-cheren',
        title='Cheren reaches the Relic Castle entrance',
        kind='plasma', base='black-03', next_base='black-04',
        map=158, zone=158, x=61, y=30, height16=32, direction=1,
        trigger='pos', gate_off=0x484,
        gate_words=(3, 1, 16541, 0, 0, 61, 30, 1, 1, 32, 0),
        script_off=0x11E, script_at=0x12a, script_words=(36, 0x24B),
        extra_sources=(
            'a/0/5/7 #316+0x18f: 40 409e 0001 36 02b0 40 409d 0002',),
        arming=('work[157]=1 arms the step-on EventRec at tile (61,30) '
                'height16 32; black-03 has work[157]=0 and flags 587 and '
                '688 set.'),
        forward=('Script 3 has Cheren point out the Relic Castle and say '
                 'Alder went ahead, clears flags 587 and 688, and advances '
                 'work[157]=2 and work[158]=1; black-04 records '
                 'work[157]=2 and work[158]=1.'),
        work={157: 1}, require_set=(587, 688),
    ),
    Spec(
        id='black-dragonspiral-cedric',
        title='Cedric introduces Dragonspiral Tower',
        kind='story', base='black-03', next_base='black-04',
        map=205, zone=205, x=179, y=146, height16=48, direction=1,
        trigger='pos', gate_off=0xF4,
        gate_words=(1, 1, 16551, 0, 0, 177, 146, 6, 1, 48, 0),
        script_off=0x368, script_at=0x36a, script_words=(36, 0x25C),
        arming=('work[167]=1 arms the step-on trigger covering x=177..182 '
                'at z=146, height16 48, from the 63-badge black-03 state.'),
        forward=('Script 1 clears flag 604 and runs Cedric and Bianca\'s '
                 'Dragonspiral Tower explanation before the work[167] '
                 'sequence continues to 9 in black-04.'),
        work={167: 1}, require_set=(604,),
    ),
    Spec(
        id='black-dragonspiral-rumble',
        title='Something stirs atop Dragonspiral Tower',
        kind='plasma', base='black-03', next_base='black-04',
        map=207, zone=207, x=25, y=2, height16=0, direction=1,
        trigger='pos', gate_off=0x78,
        gate_words=(1, 2, 16551, 0, 0, 24, 2, 3, 1, 0, 0),
        script_off=0xE, script_at=0x64, script_words=(40, 0x40A7, 3),
        arming=('work[167]=2 arms the trigger covering x=24..26 at z=2; '
                'work[167] moves monotonically from 0 on black-03 to 9 on '
                'black-04.'),
        forward=('Script 1 plays the tower rumble line and advances '
                 'work[167]=3 for the next Cheren encounter.'),
        work={167: 2},
    ),
    Spec(
        id='black-dragonspiral-columns',
        title='Cheren crosses the fallen columns',
        kind='plasma', base='black-03', next_base='black-04',
        map=208, zone=208, x=15, y=24, height16=0, direction=1,
        trigger='pos', gate_off=0x9C,
        gate_words=(1, 3, 16551, 0, 0, 14, 24, 3, 1, 0, 0),
        script_off=0x6, script_at=0x6a, script_words=(40, 0x40A7, 4),
        arming=('work[167]=3 arms the trigger covering x=14..16 at z=24 '
                'inside Dragonspiral Tower.'),
        forward=('Script 1 has Cheren say he is going after Team Plasma '
                 'across the fallen columns and sets work[167]=4.'),
        work={167: 3},
    ),
    Spec(
        id='black-dragonspiral-brycen',
        title='Brycen holds off Team Plasma in the tower',
        kind='plasma', base='black-03', next_base='black-04',
        map=210, zone=210, x=22, y=15, height16=160, direction=1,
        trigger='pos', gate_off=0x262,
        gate_words=(1, 4, 16551, 0, 0, 22, 14, 1, 3, 160, 0),
        script_off=0x2E, script_at=0x73, script_words=(40, 0x40A7, 5),
        arming=('work[167]=4 arms the trigger at x=22, z=14..16, '
                'height16 160; base flags hiding the Plasma NPCs are clear.'),
        forward=('Script 1 advances work[167]=5, leading into Brycen and '
                 'Cheren holding the line against Plasma.'),
        work={167: 4},
    ),
    Spec(
        id='black-dragonspiral-cheren',
        title='Cheren fights off the Plasma pursuit',
        kind='plasma', base='black-03', next_base='black-04',
        map=210, zone=210, x=21, y=15, height16=160, direction=1,
        trigger='pos', gate_off=0x24C,
        gate_words=(2, 5, 16551, 0, 0, 21, 14, 1, 3, 160, 0),
        script_off=0x7F, script_at=0xc4, script_words=(40, 0x40A7, 6),
        arming=('work[167]=5 arms the adjacent trigger at x=21, '
                'z=14..16, height16 160.'),
        forward=('Script 2 plays Cheren fighting the Plasma grunts and '
                 'advances work[167]=6 toward the tower summit.'),
        work={167: 5},
    ),
    Spec(
        id='black-desert-plasma-sighting',
        title='Team Plasma sighting near the desert ruins',
        kind='plasma', base='black-03', next_base=None,
        map=166, zone=166, x=26, y=11, height16=112, direction=1,
        trigger='pos', gate_off=0x54,
        gate_words=(1, 0, 16608, 0, 0, 25, 11, 3, 1, 112, 0),
        script_off=0x6, script_at=0x44, script_words=(35, 0x328, 40, 0x40E0, 1),
        arming=('This scene stages the post-beat state, not a live gate: '
                'work[224]=0 arms the step-on trigger at x=25..27, z=11, '
                'height16 112, and staging work[224]=1 disarms it after '
                'applying flag 808.'),
        forward=('Script 1 sets flag 808 and stores work[224]=1 during the '
                 'desert Team Plasma encounter; no recorded intermediate '
                 'checkpoint captures this stage.'),
        set=(808,), work={224: 1},
    ),
    Spec(
        id='black-giallo-tower',
        title='Giallo rallies Team Plasma at the tower summit',
        kind='plasma', base='black-03', next_base='black-04',
        map=212, zone=212, x=13, y=12, height16=0, direction=1,
        trigger='pos', gate_off=0x11E,
        gate_words=(1, 7, 16551, 0, 0, 13, 10, 1, 5, 0, 0),
        script_off=0x124, script_at=0x172, script_words=(9, 0x8022, 8, 10),
        arming=('work[167]=7 arms the trigger covering x=13, z=10..14 '
                'at the top of Dragonspiral Tower.'),
        forward=('Script 1 plays Giallo declaring that N will become the '
                 'hero and starts the summit battles; work[167] reaches 9 '
                 'by black-04.'),
        work={167: 7},
    ),
    Spec(
        id='black-victini-plasma',
        title='Team Plasma reveals the Victini chamber',
        kind='special', base='black-05', next_base=None,
        map=237, zone=237, x=4, y=10, height16=0, direction=1,
        trigger='frame', gate_off=0x78, gate_words=(16529, 1, 5),
        script_off=0xC1, script_at=0x117, script_words=(9, 0x8010, 8, 1),
        arming=('work[145]=1 selects the Victini chamber scene script on '
                'map load from the post-League black-05 state.'),
        forward=('Script 5 has Team Plasma explain the secret room built to '
                 'hide Victini and leads into the Victini encounter; '
                 'work[145] advances through 2..5 in this quest.'),
        work={145: 1},
    ),
    Spec(
        id='black-keldeo-secret-sword',
        title='The swords of justice teach Keldeo Secret Sword',
        kind='special', base='black-08', next_base=None,
        map=346, zone=346, x=33, y=20, height16=0, direction=1,
        trigger='frame', gate_off=0x296, gate_words=(16569, 1, 2),
        script_off=0x32, script_at=0x3a, script_words=(40, 0x40B9, 2),
        arming=('work[185]=1 selects the Keldeo scene script on map load '
                'from the postgame black-08 state (work[185]=0).'),
        forward=('Script 2 teaches Secret Sword and stores work[185]=2; '
                 'no later donor checkpoint records this event.'),
        work={185: 1},
    ),
    Spec(
        id='black-victini-juniper',
        title='Juniper explains Victini after the rescue',
        kind='special', base='black-08', next_base=None,
        map=235, zone=235, x=304, y=755, height16=2, direction=1,
        trigger='frame', gate_off=0x3FE, gate_words=(16529, 4, 15),
        script_off=0x14E, script_at=0x2cd,
        script_words=(35, 0x31B, 40, 0x4091, 5),
        arming=('work[145]=4 selects the post-rescue Victini explanation '
                'on map load; black-08 starts at work[145]=0.'),
        forward=('Script 15 sets flag 795, stores work[145]=5 and has '
                 'Juniper explain Victini and its number-zero Pokedex entry; '
                 'flag 795 is left clear so the script owns the transition.'),
        work={145: 4},
    ),
    Spec(
        id='black-genesect-lab',
        title='The Plasma scientist explains Genesect',
        kind='special', base='black-08', next_base=None,
        map=239, zone=239, x=6, y=9, height16=0, direction=1,
        trigger='frame', gate_off=0x8C, gate_words=(16586, 1, 4),
        script_off=0x89, script_at=0x8b, script_words=(40, 0x40CA, 2),
        arming=('work[202]=1 selects the Genesect lab scene script on map '
                'load from the postgame black-08 state (work[202]=0).'),
        forward=('Script 4 plays the scientist\'s Genesect disclosure and '
                 'advances work[202]=2; no later donor captures this stage.'),
        work={202: 1},
    ),
    # ------------------------------------------------------------------ White
    Spec(
        id='white-nacrene-burgh-intro',
        title='Burgh is introduced at the Nacrene Museum',
        kind='story', base='white-01', next_base='white-02',
        map=16, zone=16, x=644, y=581, height16=0, direction=1,
        trigger='frame', gate_off=0x3CE, gate_words=(16530, 3, 7),
        script_off=0x484, script_at=0x70d,
        script_words=(40, 0x4092, 4, 35, 0x233,
                                        36, 0x223),
        arming=('work[146]=3 selects the Nacrene Museum scene script on '
                'map load; white-01 has work[146]=0, flag 547 set and '
                'flag 563 clear.'),
        forward=('Script 7 introduces Burgh to Lenora, sets flag 563, '
                 'clears flag 547 and stores work[146]=4; white-02 records '
                 'work[146]=4, flag 547 clear and flag 563 set.'),
        work={146: 3}, require_set=(547,), require_clear=(563,),
    ),
    Spec(
        id='white-burgh-pinwheel-chase',
        title='Burgh sends the player into Pinwheel Forest',
        kind='plasma', base='white-02', next_base='white-03',
        map=154, zone=154, x=592, y=584, height16=0, direction=1,
        trigger='pos', gate_off=0x2EC,
        gate_words=(2, 1, 16524, 0, 0, 592, 583, 1, 3, 0, 0),
        script_off=0x32, script_at=0x5a, script_words=(35, 0x224, 40, 0x408C, 2,
                                        40, 0x408D, 1),
        arming=('This scene stages the post-beat state, not a live gate: '
                'work[140]=1 arms the step-on EventRec at x=592, '
                'z=583..585, and staging work[140]=2 disarms it after '
                'applying flag 548 and work[141]=1.'),
        forward=('Script 2 has Burgh point to Pinwheel Forest, sets flag '
                 '548 and stores work[140]=2 and work[141]=1; white-03 '
                 'records flag 548 set and work[140]=2.'),
        set=(548,), work={140: 2, 141: 1}, require_work={140: 1},
    ),
    Spec(
        id='white-pinwheel-plasma-ambush',
        title='A Plasma grunt blocks the Pinwheel Forest path',
        kind='plasma', base='white-02', next_base='white-03',
        map=155, zone=155, x=22, y=53, height16=48, direction=1,
        trigger='pos', gate_off=0x84E,
        gate_words=(19, 2, 16554, 0, 0, 22, 53, 1, 1, 48, 0),
        script_off=0x978, script_at=0x9a2, script_words=(9, 0x8010, 8, 1),
        arming=('work[170]=2 arms the step-on EventRec at tile (22,53), '
                'height16 48; work[170] advances from 0 on white-02 to 4 '
                'on white-03.'),
        forward=('Script 19 has the Plasma grunt say he will hold the '
                 'player back so his friends can escape into the forest.'),
        work={170: 2},
    ),
    Spec(
        id='white-burgh-gym-plasma',
        title='Team Plasma interrupts Burgh before the gym battle',
        kind='plasma', base='white-02', next_base='white-03',
        map=31, zone=31, x=24, y=48, height16=0, direction=1,
        trigger='pos', gate_off=0x20C,
        gate_words=(4, 0, 16559, 0, 0, 24, 48, 1, 1, 0, 0),
        script_off=0xAF, script_at=0x1bb,
        script_words=(40, 0x40AF, 1, 36, 0x31E, 36, 0x320,
                      40, 0x40D3, 1, 36, 0x280),
        arming=('This scene stages the post-beat state, not a live gate: '
                'work[175]=0 arms the step-on EventRec at tile (24,48), '
                'and staging work[175]=1 disarms it after applying the '
                'script work and flag writes.'),
        forward=('Script 4 plays Cheren and Burgh reacting to Team Plasma '
                 'arriving at the gym, stores work[175]=1 and work[211]=1, '
                 'and clears flags 798, 800 and 640; white-03 records '
                 'work[175]=5 and work[211]=2 and keeps flags 798/800 set '
                 'after a later re-set.'),
        clear=(640, 798, 800), work={175: 1, 211: 1}, require_work={175: 0},
        require_set=(798, 800, 640),
    ),
    Spec(
        id='white-castelia-burgh-response',
        title='Burgh reports the theft of Bianca\'s Pokemon',
        kind='plasma', base='white-02', next_base='white-03',
        map=38, zone=38, x=13, y=1, height16=0, direction=1,
        trigger='frame', gate_off=0xFE, gate_words=(16595, 1, 8),
        script_off=0x1FB, script_at=0x253, script_words=(9, 0x4030, 8, 0),
        arming=('work[211]=1 selects the Castelia street response scene '
                'on map load; white-02 has work[211]=0 and white-03 has 2.'),
        forward=('Script 8 has Burgh tell the player and Iris that Team '
                 'Plasma stole Bianca\'s Munna in Castelia City.'),
        work={211: 1},
    ),
    Spec(
        id='white-ghetsis-clay-driftveil',
        title='Ghetsis and Zinzolin confront Clay in Driftveil',
        kind='plasma', base='white-04', next_base='white-05',
        map=96, zone=96, x=206, y=405, height16=0, direction=1,
        trigger='pos', gate_off=0x598,
        gate_words=(9, 2, 16527, 0, 0, 206, 404, 1, 4, 0, 0),
        script_off=0x280, script_at=0x43c, script_words=(35, 0x22B, 35, 0x22D,
                                        40, 0x408F, 3),
        arming=('work[143]=2 arms the step-on EventRec covering '
                'x=206, z=404..407; white-04 has work[143]=0 and '
                'white-05 has 4.'),
        forward=('Script 9 plays Ghetsis meeting Clay and Zinzolin, sets '
                 'flags 555 and 557 and stores work[143]=3; white-05 '
                 'records work[143]=4.'),
        work={143: 2}, require_set=(555, 557),
    ),
    Spec(
        id='white-cold-storage-zinzolin',
        title='Cheren corners Zinzolin in the Cold Storage',
        kind='plasma', base='white-04', next_base='white-05',
        map=193, zone=193, x=4, y=17, height16=0, direction=1,
        trigger='frame', gate_off=0x26A, gate_words=(16523, 2, 1),
        script_off=0xC3, script_at=0x1da,
        script_words=(40, 0x408B, 3, 35, 0x221),
        arming=('work[139]=2 selects the Zinzolin confrontation scene '
                'script on map load; white-04 has work[139]=0 and '
                'white-05 has 8.'),
        forward=('Script 1 plays Cheren and Zinzolin arguing over the '
                 'stolen Pokemon, stores work[139]=3, sets flag 545 and '
                 'clears flag 805; white-05 records flag 805 clear.'),
        work={139: 2}, require_set=(805, 545),
    ),
    Spec(
        id='white-celestial-tower-bell',
        title='Skyla asks the player to ring the Celestial Tower bell',
        kind='story', base='white-05', next_base='white-06',
        map=342, zone=342, x=16, y=17, height16=112, direction=1,
        trigger='pos', gate_off=0x78,
        gate_words=(1, 0, 16570, 0, 0, 15, 17, 3, 1, 112, 0),
        script_off=0x12, script_at=0x87, script_words=(40, 0x40BA, 1),
        arming=('This scene stages the post-beat state, not a live gate: '
                'work[186]=0 arms the step-on EventRec covering x=15..17 at '
                'z=17, height16 112, and staging work[186]=1 disarms it '
                'after the bell-ringing beat.'),
        forward=('Script 1 has Skyla invite the player to ring the '
                 'Celestial Tower bell and stores work[186]=1; white-06 '
                 'records work[186]=2.'),
        work={186: 1},
    ),
    Spec(
        id='white-bianca-travel-reflection',
        title='Bianca reflects on her stolen Pokemon',
        kind='story', base='white-05', next_base='white-08',
        map=345, zone=345, x=243, y=180, height16=0, direction=1,
        trigger='pos', gate_off=0x268,
        gate_words=(8, 0, 16587, 0, 0, 243, 180, 1, 1, 0, 0),
        script_off=0x22, script_at=0x119, script_words=(40, 0x40CB, 1),
        arming=('This scene stages the post-beat state, not a live gate: '
                'work[203]=0 arms the step-on EventRec at tile (243,180), '
                'and staging work[203]=1 disarms it; NPC9 at +0x1B0 uses '
                'hide flag 739, which stays clear as in white-05.'),
        forward=('Script 8 has Bianca recall how Team Plasma took her '
                 'Pokemon in Castelia City and stores work[203]=1; '
                 'white-08 records work[203]=1.'),
        work={203: 1},
    ),
    Spec(
        id='white-iris-dragon-legend',
        title='Iris and Drayden tell the dragon legend',
        kind='story', base='white-07', next_base='white-08',
        map=123, zone=123, x=9, y=14, height16=0, direction=1,
        trigger='frame', gate_off=0x80, gate_words=(16552, 3, 1),
        script_off=0xE, script_at=0xce, script_words=(40, 0x8020, 0),
        arming=('work[168]=3 selects the Opelucid dragon legend scene '
                'script on map load; white-07 has work[168]=0 and '
                'white-08 has 4.'),
        forward=('Script 1 has Iris and Drayden recount the twin heroes '
                 'and Reshiram/Zekrom before the Opelucid Gym pledge.'),
        work={168: 3},
    ),
    Spec(
        id='white-victini-plasma',
        title='Team Plasma reveals the Victini chamber',
        kind='special', base='white-08', next_base=None,
        map=237, zone=237, x=4, y=10, height16=0, direction=1,
        trigger='frame', gate_off=0x78, gate_words=(16529, 1, 5),
        script_off=0xC1, script_at=0x117, script_words=(9, 0x8010, 8, 1),
        arming=('work[145]=1 selects the Victini chamber scene script on '
                'map load from the 8-badge white-08 state.'),
        forward=('Script 5 has Team Plasma explain the secret room built '
                 'to hide Victini and starts the Victini event.'),
        work={145: 1},
    ),
    Spec(
        id='white-victini-juniper',
        title='Juniper explains Victini after the rescue',
        kind='special', base='white-10', next_base=None,
        map=235, zone=235, x=304, y=755, height16=2, direction=1,
        trigger='frame', gate_off=0x3FE, gate_words=(16529, 4, 15),
        script_off=0x14E, script_at=0x2cd,
        script_words=(35, 0x31B, 40, 0x4091, 5),
        arming=('work[145]=4 selects the post-rescue Victini explanation '
                'on map load from the white-10 postgame state.'),
        forward=('Script 15 sets flag 795, stores work[145]=5 and has '
                 'Juniper explain Victini and its number-zero Pokedex entry; '
                 'flag 795 is left clear so the script owns the transition.'),
        work={145: 4},
    ),
    # ------------------------------------------------- Black story extensions
    Spec(
        id='black-nuvema-center-initialize', title='Juniper opens the PC tutorial',
        kind='story', base='black-00', next_base='black-trio',
        map=398, zone=398, x=6, y=19, height16=0, direction=1,
        trigger='frame', gate_off=0x1EA, gate_words=(16507, 0, 1),
        script_off=0x68, script_at=0xD1, script_words=(40, 0x407B, 1),
        arming=('work[123]=0 selects the Pokemon Center initialization script '
                'on map load; staging work[123]=1 arms it for Continue.'),
        forward=('Script 1 stores work[123]=1 (0x407B) before the PC tour; '
                 'black-trio records work[123]=3 after the tour completes.'),
        work={123: 1}, require_work={123: 0},
    ),
    Spec(
        id='black-nuvema-bianca-gift', title='Bianca gives the Running Shoes',
        kind='story', base='black-00', next_base='black-trio',
        map=389, zone=389, x=774, y=757, height16=0, direction=1,
        trigger='frame', gate_off=0x1D4, gate_words=(16511, 1, 16),
        script_off=0x187, script_at=0x19F,
        script_words=(40, 0x407F, 2, 35, 0x202),
        arming=('work[127]=1 selects script 16 on map load; staging '
                'work[127]=2 and flag 514 records the settled gift branch.'),
        forward=('Script 16 stores work[127]=2 and sets flag 514 (0x202); '
                 'black-trio records work[127]=2 and flag 514 set.'),
        set=(514,), work={127: 2}, require_work={127: 1}, require_clear=(514,),
    ),
    Spec(
        id='black-nuvema-cheren-gift', title='Cheren explains the Pokedex',
        kind='story', base='black-00', next_base='black-trio',
        map=389, zone=389, x=774, y=757, height16=0, direction=1,
        trigger='frame', gate_off=0x1DA, gate_words=(16512, 1, 12),
        script_off=0x2d8, script_at=0x4E9,
        script_words=(40, 0x4080, 2, 35, 0x2A7, 35, 0x201, 35, 0x202),
        arming=('work[128]=1 selects script 12 on map load from the 0-badge '
                'Nuvema state.'),
        forward=('Script 12 stores work[128]=2 and sets flags 513 and 514; '
                 'black-trio records work[128]=3 and both flags set.'),
        set=(513, 514), work={128: 2}, require_clear=(514,),
    ),
    Spec(
        id='black-nuvema-lab-departure', title='Juniper sends the player toward Striaton',
        kind='story', base='black-00', next_base='black-trio',
        map=397, zone=397, x=796, y=664, height16=0, direction=1,
        trigger='frame', gate_off=0x582, gate_words=(16506, 1, 13),
        script_off=0x38f, script_at=0x3E9, script_words=(40, 0x407A, 2),
        arming=('work[122]=1 selects the lab departure script on map load.'),
        forward=('Script 13 stores work[122]=2 (0x407A); black-trio records '
                 'work[122]=3 after the opening Trio sequence.'),
        work={122: 2},
    ),
    Spec(
        id='black-accumula-plasma-warning', title='Team Plasma rallies on Route 2',
        kind='plasma', base='black-trio', next_base='black-virginia',
        map=152, zone=152, x=23, y=26, height16=0, direction=1,
        trigger='pos', gate_off=0x3BC,
        gate_words=(2, 1, 16532, 0, 0, 23, 26, 1, 1, 0, 0),
        script_off=0x349, script_at=0x396, script_words=(40, 0x4094, 2),
        arming=('work[148]=1 arms the step-on EventRec at tile (23,26); '
                'black-trio has work[148]=1 and black-virginia has 5.'),
        forward=('Script 2 stores work[148]=2 (0x4094) during the Route 2 '
                 'Team Plasma encounter on the way to Nacrene.'),
        work={148: 2}, require_work={148: 1},
    ),
    Spec(
        id='black-castelia-plasma-at-canal', title='Plasma confronts the player at the Castelia canal',
        kind='plasma', base='black-virginia', next_base='black-bug',
        map=28, zone=28, x=4, y=24, height16=8, direction=1,
        trigger='pos', gate_off=0x43C,
        gate_words=(19, 1, 16557, 0, 1, 4, 24, 65531, 1, 8, 0),
        script_off=0x20a, script_at=0x24C,
        script_words=(40, 0x40AD, 2, 35, 0x281, 40, 0x40AF, 2, 36, 0x31C),
        arming=('work[173]=1 arms the step-on EventRec at tile (4,24), '
                'height16 8; black-virginia has work[173]=0.'),
        forward=('Script 19 stores work[173]=2 and work[175]=2, clearing the '
                 'Castelia canal Plasma standoff before the gym; black-bug '
                 'records work[173]=2 and work[175]=5.'),
        work={173: 2},
    ),
    Spec(
        id='black-castelia-canal-standoff', title='Plasma blocks the Castelia Canal',
        kind='plasma', base='black-virginia', next_base='black-bug',
        map=30, zone=30, x=1, y=6, height16=6, direction=1,
        trigger='pos', gate_off=0x15C,
        gate_words=(7, 1, 16557, 0, 1, 0, 0, 65532, 1, 6, 0),
        script_off=0x1e, script_at=0x46,
        script_words=(40, 0x40AD, 2, 35, 0x281, 40, 0x40AF, 2, 36, 0x31C),
        arming=('work[173]=1 arms the canal EventRec spanning x=-4..-1 '
                'at height16 6; black-virginia has work[173]=0.'),
        forward=('Script 7 stores work[173]=2 and work[175]=2 and clears flag '
                 '796; black-bug records work[173]=2 and work[175]=5.'),
        work={175: 2},
    ),
    Spec(
        id='black-castelia-gym-plasma-arrival', title='Team Plasma enters the Castelia Gym',
        kind='plasma', base='black-virginia', next_base='black-bug',
        map=31, zone=31, x=24, y=48, height16=0, direction=1,
        trigger='pos', gate_off=0x20C,
        gate_words=(4, 0, 16559, 0, 0, 24, 48, 1, 1, 0, 0),
        script_off=0xAF, script_at=0x1BB,
        script_words=(40, 0x40AF, 1, 36, 0x31E, 36, 0x320,
                      40, 0x40D3, 1, 36, 0x280),
        arming=('work[175]=0 arms the gym entrance EventRec at tile (24,48); '
                'black-virginia has work[175]=0 and black-bug has 5.'),
        forward=('Script 4 stages Cheren and Burgh reacting to Plasma, stores '
                 'work[175]=1 and work[211]=1 and clears flags 798, 800 and '
                 '640; this scene records the work advance without clearing '
                 'flags that black-bug still holds.'),
        work={175: 1, 211: 1}, require_work={175: 0},
    ),
    Spec(
        id='black-pinwheel-burgh-chase', title='Burgh sends the player into Pinwheel Forest',
        kind='plasma', base='black-virginia', next_base='black-bug',
        map=154, zone=154, x=592, y=583, height16=0, direction=1,
        trigger='pos', gate_off=0x2EC,
        gate_words=(2, 1, 16524, 0, 0, 592, 583, 1, 3, 0, 0),
        script_off=0x32, script_at=0x5E,
        script_words=(40, 0x408C, 2, 40, 0x408D, 1),
        arming=('work[140]=1 arms the step-on EventRec at x=592, '
                'z=583..585; black-virginia has work[140]=1.'),
        forward=('Script 2 has Burgh point out Pinwheel Forest, stores '
                 'work[140]=2 and work[141]=1; black-bug records '
                 'work[140]=2 and work[141]=3.'),
        work={140: 2, 141: 1}, require_work={140: 1},
    ),
    Spec(
        id='black-cold-storage-entry', title='Cheren enters the Cold Storage',
        kind='plasma', base='black-bug', next_base='black-01',
        map=192, zone=192, x=6, y=8, height16=0, direction=1,
        trigger='frame', gate_off=0x204, gate_words=(16523, 0, 1),
        script_off=0x60, script_at=0xA6, script_words=(40, 0x408B, 1),
        arming=('work[139]=0 selects the Cold Storage entry script on map '
                'load; black-bug has work[139]=0 and black-01 has 8.'),
        forward=('Script 1 stores work[139]=1 on entering the Cold Storage '
                 'before the Zinzolin confrontation.'),
        work={139: 1}, require_work={139: 0},
    ),
    Spec(
        id='black-cold-storage-zinzolin', title='Cheren corners Zinzolin in the Cold Storage',
        kind='plasma', base='black-bug', next_base='black-01',
        map=193, zone=193, x=6, y=8, height16=0, direction=1,
        trigger='frame', gate_off=0x26A, gate_words=(16523, 2, 1),
        script_off=0xC3, script_at=0x1DA,
        script_words=(40, 0x408B, 3, 35, 0x221),
        arming=('work[139]=2 selects the Zinzolin confrontation script on map '
                'load; black-bug has work[139]=0 and black-01 has 8.'),
        forward=('Script 1 stores work[139]=3 and sets flag 545 during '
                 'Cheren and Zinzolin’s argument over stolen Pokemon; '
                 'black-01 records work[139]=8 and flag 545 set.'),
        work={139: 3}, require_work={139: 0},
    ),
    Spec(
        id='black-celestial-tower-bell', title='Skyla asks the player to ring the bell',
        kind='story', base='black-01', next_base='black-02',
        map=342, zone=342, x=15, y=17, height16=112, direction=1,
        trigger='pos', gate_off=0x78,
        gate_words=(1, 0, 16570, 0, 0, 15, 17, 3, 1, 112, 0),
        script_off=0x12, script_at=0x87, script_words=(40, 0x40BA, 1),
        arming=('work[186]=0 arms the step-on EventRec covering x=15..17 '
                'at z=17, height16 112; black-01 has work[186]=0.'),
        forward=('Script 1 has Skyla invite the player to ring the Celestial '
                 'Tower bell and stores work[186]=1; black-02 records 2.'),
        work={186: 1}, require_work={186: 0},
    ),
    Spec(
        id='black-nimbasa-medal-west', title='A Castelia fan discusses the Battle Subway',
        kind='story', base='black-02', next_base='black-03',
        map=29, zone=29, x=20, y=21, height16=0, direction=1,
        trigger='pos', gate_off=0x270,
        gate_words=(9, 0, 16386, 0, 0, 20, 21, 1, 1, 0, 0),
        script_off=0x384, script_at=0x39E, script_words=(40, 0x4002, 1),
        arming=('work[2]=0 arms the step-on EventRec at tile (20,21) in '
                'Castelia City; black-01 has work[2]=0.'),
        forward=('Script 9 stores work[2]=1 (0x4002) when the player talks '
                 'to the Battle Subway fan.'),
        work={2: 1}, require_work={2: 0},
    ),
    Spec(
        id='black-nimbasa-medal-center', title='A Castelia fan compares the subway lines',
        kind='story', base='black-02', next_base='black-03',
        map=29, zone=29, x=32, y=21, height16=0, direction=1,
        trigger='pos', gate_off=0x244,
        gate_words=(10, 0, 16387, 0, 0, 32, 21, 1, 1, 0, 0),
        script_off=0x3aa, script_at=0x3D0, script_words=(40, 0x4003, 1),
        arming=('work[3]=0 arms the step-on EventRec at tile (32,21); '
                'black-01 has work[3]=0.'),
        forward=('Script 10 stores work[3]=1 (0x4003) during the subway '
                 'conversation.'),
        work={3: 1}, require_work={3: 0},
    ),
    Spec(
        id='black-nimbasa-medal-east', title='A Castelia fan cheers for the subway',
        kind='story', base='black-02', next_base='black-03',
        map=29, zone=29, x=38, y=17, height16=0, direction=1,
        trigger='pos', gate_off=0x2B2,
        gate_words=(8, 0, 16385, 0, 0, 38, 17, 1, 1, 0, 0),
        script_off=0x35e, script_at=0x378, script_words=(40, 0x4001, 1),
        arming=('work[1]=0 arms the step-on EventRec at tile (38,17); '
                'black-02 has work[1]=0 and black-03 has 1.'),
        forward=('Script 8 stores work[1]=1 (0x4001) during the Castelia '
                 'subway conversation; black-03 records work[1]=1.'),
        work={1: 1}, require_work={1: 0},
    ),
    Spec(
        id='black-bianca-stolen-pokemon', title='Bianca reflects on her stolen Pokemon',
        kind='story', base='black-03', next_base='black-04',
        map=345, zone=345, x=243, y=180, height16=0, direction=1,
        trigger='pos', gate_off=0x268,
        gate_words=(8, 0, 16587, 0, 0, 243, 180, 1, 1, 0, 0),
        script_off=0x22, script_at=0x119, script_words=(40, 0x40CB, 1),
        arming=('work[203]=0 arms the step-on EventRec at tile (243,180); '
                'black-03 has work[203]=0 and black-04 has 1.'),
        forward=('Script 8 has Bianca recall how Team Plasma took her '
                 'Pokemon in Castelia and stores work[203]=1; black-04 '
                 'records work[203]=1.'),
        work={203: 1}, require_work={203: 0},
    ),
    Spec(
        id='black-twist-mountain-gate', title='The Shadow Triad opens Twist Mountain',
        kind='plasma', base='black-04', next_base='black-05',
        map=214, zone=214, x=13, y=6, height16=3, direction=1,
        trigger='pos', gate_off=0x302,
        gate_words=(4, 0, 16591, 0, 1, 13, 6, 65535, 1, 3, 0),
        script_off=0x68, script_at=0xE5,
        script_words=(40, 0x40CF, 1, 35, 0x2F6, 36, 0x2F7),
        arming=('work[207]=0 arms the Twist Mountain step-on EventRec; '
                'black-04 has work[207]=0 and black-05 has 1.'),
        forward=('Script 4 stores work[207]=1, sets flag 758 and clears flag '
                 '759 as the Shadow Triad opens the mountain route; black-05 '
                 'records work[207]=1 and flag 758 set.'),
        set=(758,), work={207: 1}, require_work={207: 0},
    ),
    Spec(
        id='black-castle-ghetsis-hall', title='Ghetsis addresses the throne room',
        kind='plasma', base='black-06', next_base='black-07',
        map=277, zone=277, x=23, y=9, height16=0, direction=1,
        trigger='pos', gate_off=0x54,
        gate_words=(1, 0, 16604, 0, 0, 23, 9, 3, 1, 0, 0),
        script_off=0xa, script_at=0x1E, script_words=(36, 0x323),
        arming=('work[156]=0 arms the throne-hall trigger at x=23..25, z=9; '
                'black-06 has work[156]=0.'),
        forward=('Script 1 clears flag 803 as Ghetsis welcomes the stone '
                 'holder; black-07 records flag 803 clear.'),
        clear=(803,), require_set=(803,),
    ),
    Spec(
        id='black-n-throne-awakening', title='N calls the legendary dragon',
        kind='plasma', base='black-06', next_base='black-07',
        map=278, zone=278, x=14, y=42, height16=0, direction=1,
        trigger='pos', gate_off=0x10A,
        gate_words=(3, 1, 16566, 0, 0, 14, 42, 5, 1, 0, 0),
        script_off=0x334, script_at=0x342, script_words=(40, 0x40B6, 2),
        arming=('work[182]=1 arms the throne-room step-on EventRec; '
                'black-06 has work[182]=2, so this scene models the '
                'following stone-awakening branch without reversing work.'),
        forward=('Script 3 stores work[182]=2 as the legendary stone '
                 'awakens; black-07 records work[182]=5.'),
        work={182: 2}, require_work={182: 0},
    ),
    # ------------------------------------------------ White story extensions
    Spec(
        id='white-accumula-plasma-warning', title='Team Plasma rallies on Route 2',
        kind='plasma', base='white-01', next_base='white-02',
        map=152, zone=152, x=19, y=45, height16=0, direction=1,
        trigger='pos', gate_off=0x3BC,
        gate_words=(2, 1, 16532, 0, 0, 23, 26, 1, 1, 0, 0),
        script_off=0x349, script_at=0x396, script_words=(40, 0x4094, 2),
        arming=('work[148]=1 arms the step-on EventRec at tile (23,26) on '
                'the Nacrene road; white-01 has work[148]=1.'),
        forward=('Script 2 stores work[148]=2 during the Route 2 Plasma '
                 'rally; white-02 records work[148]=5.'),
        work={148: 2}, require_work={148: 1},
    ),
    Spec(
        id='white-castelia-canal-standoff', title='Plasma blocks the Castelia Canal',
        kind='plasma', base='white-02', next_base='white-03',
        map=30, zone=30, x=1, y=6, height16=6, direction=1,
        trigger='pos', gate_off=0x15C,
        gate_words=(7, 1, 16557, 0, 1, 0, 0, 65532, 1, 6, 0),
        script_off=0x1e, script_at=0x50,
        script_words=(40, 0x40AF, 2, 36, 0x31C),
        arming=('work[173]=1 arms the canal EventRec at height16 6; '
                'white-02 has work[173]=0.'),
        forward=('Script 7 stores work[175]=2 and clears flag 796; white-03 '
                 'records work[175]=5 and flag 796 clear.'),
        work={175: 2}, require_work={175: 0},
    ),
    Spec(
        id='white-castelia-gym-gate-arm', title='Burgh prepares for the Castelia Gym',
        kind='plasma', base='white-02', next_base='white-03',
        map=31, zone=31, x=25, y=52, height16=0, direction=1,
        trigger='frame', gate_off=0x278, gate_words=(16559, 4, 3),
        script_off=0x7a, script_at=0xA3, script_words=(40, 0x40AF, 5),
        arming=('work[175]=4 selects the gym scene script on map load; '
                'white-02 has work[175]=0 and white-03 has 5.'),
        forward=('Script 3 stores work[175]=5 (0x40AF), completing the '
                 'Castelia Gym Plasma sequence.'),
        work={175: 4}, require_work={175: 0},
    ),
    Spec(
        id='white-pinwheel-burgh-arm', title='Burgh sends the player to Pinwheel Forest',
        kind='plasma', base='white-02', next_base='white-03',
        map=154, zone=154, x=592, y=583, height16=0, direction=1,
        trigger='pos', gate_off=0x2EC,
        gate_words=(2, 1, 16524, 0, 0, 592, 583, 1, 3, 0, 0),
                script_off=0x32, script_at=0x5E,
        script_words=(40, 0x408C, 2, 40, 0x408D, 1),
        arming=('work[140]=1 arms the step-on EventRec at x=592, '
                'z=583..585; white-02 has work[140]=1.'),
        forward=('Script 2 stores work[140]=2 and work[141]=1; white-03 '
                 'records work[140]=2 and work[141]=3.'),
        work={140: 2, 141: 1}, require_work={140: 1},
    ),
    Spec(
        id='white-driftveil-ghetsis-arm', title='Ghetsis arrives in Driftveil',
        kind='plasma', base='white-04', next_base='white-05',
        map=96, zone=96, x=206, y=404, height16=0, direction=1,
        trigger='pos', gate_off=0x598,
        gate_words=(9, 2, 16527, 0, 0, 206, 404, 1, 4, 0, 0),
        script_off=0x280, script_at=0x444, script_words=(40, 0x408F, 3),
        arming=('work[143]=2 arms the Driftveil step-on EventRec covering '
                'x=206, z=404..407; white-04 has work[143]=0.'),
        forward=('Script 9 stores work[143]=3 after Ghetsis and Zinzolin '
                 'confront Clay; white-05 records work[143]=4.'),
        work={143: 2}, require_work={143: 0},
    ),
    Spec(
        id='white-cold-storage-entry', title='Cheren enters the Cold Storage',
        kind='plasma', base='white-04', next_base='white-05',
        map=192, zone=192, x=6, y=8, height16=0, direction=1,
        trigger='frame', gate_off=0x204, gate_words=(16523, 0, 1),
        script_off=0x60, script_at=0xA6, script_words=(40, 0x408B, 1),
        arming=('work[139]=0 selects the Cold Storage entry script on map '
                'load; white-04 has work[139]=0 and white-05 has 8.'),
        forward=('Script 1 stores work[139]=1 on entering the Cold Storage; '
                 'white-05 records work[139]=8 after the confrontation.'),
        work={139: 1}, require_work={139: 0},
    ),
    Spec(
        id='white-mistralton-frame-arm', title='Skyla prepares Mistralton City',
        kind='story', base='white-05', next_base='white-06',
        map=107, zone=107, x=100, y=295, height16=0, direction=1,
        trigger='frame', gate_off=0x332, gate_words=(16537, 2, 13),
        script_off=0x3A, script_at=0x13D, script_words=(40, 0x4099, 3),
        arming=('work[153]=2 selects the Mistralton frame script on map '
                'load; white-05 has work[153]=0 and white-06 has 3.'),
        forward=('Script 13 stores work[153]=3 (0x4099) and sets flag 804 '
                 'as Skyla opens the route to Celestial Tower.'),
        work={153: 2}, require_work={153: 0},
    ),
    Spec(
        id='white-route16-plasma', title='Team Plasma blocks Route 16',
        kind='plasma', base='white-05', next_base='white-06',
        map=337, zone=337, x=118, y=252, height16=16, direction=1,
        trigger='pos', gate_off=0x2D6,
        gate_words=(9, 0, 16615, 0, 0, 136, 243, 1, 3, 16, 0),
        script_off=0x61, script_at=0x94, script_words=(40, 0x40E7, 1),
        arming=('work[231]=0 arms the step-on EventRec covering x=136..138 '
                'at z=243, height16 16; white-05 has work[231]=0 and '
                'white-06 has 1.'),
        forward=('Script 9 stores work[231]=1 (0x40E7) during the Route 16 '
                 'Plasma encounter.'),
        work={231: 1}, require_work={231: 0},
    ),
    Spec(
        id='white-cheren-plasma-route4', title='Cheren challenges Team Plasma',
        kind='plasma', base='white-06', next_base='white-07',
        map=202, zone=202, x=52, y=14, height16=0, direction=1,
        trigger='pos', gate_off=0x26C,
        gate_words=(1, 0, 16571, 0, 0, 52, 13, 1, 3, 0, 0),
        script_off=0x3F, script_at=0x14A,
        script_words=(40, 0x40BB, 1, 35, 0x2A5, 40, 0x4097, 1, 35, 0x97D),
        arming=('work[187]=0 arms the step-on EventRec at (52,13)..(52,15); '
                'white-06 has work[187]=0 and white-07 has 1.'),
        forward=('Script 1 plays Cheren and Plasma debating freedom, stores '
                 'work[187]=1 and work[151]=1, and sets flags 677 and 2429; '
                 'white-07 records work[187]=1 and flag 677 set.'),
        set=(677, 2429), work={187: 1, 151: 1},
    ),
    Spec(
        id='white-opelucid-dragon-approach', title='Iris prepares the Opelucid Gym',
        kind='story', base='white-07', next_base='white-08',
        map=120, zone=120, x=415, y=162, height16=0, direction=1,
        trigger='pos', gate_off=0x5D8,
        gate_words=(15, 2, 16552, 0, 0, 415, 162, 7, 1, 0, 0),
        script_off=0xDF4, script_at=0xE46,
        script_words=(40, 0x40A8, 3, 35, 0x2E1),
        arming=('work[168]=2 arms the Opelucid City step-on EventRec at '
                '(415,162); white-07 has work[168]=0 and white-08 has 4.'),
        forward=('Script 15 stores work[168]=3 and sets flag 737 on the way '
                 'to the Opelucid Gym dragon legend; white-08 records '
                 'work[168]=4 and flag 737 set.'),
        set=(737,), work={168: 3}, require_work={168: 0},
    ),
    Spec(
        id='white-twist-mountain-gate', title='The Shadow Triad opens Twist Mountain',
        kind='plasma', base='white-08', next_base='white-09',
        map=214, zone=214, x=13, y=6, height16=3, direction=1,
        trigger='pos', gate_off=0x302,
        gate_words=(4, 0, 16591, 0, 1, 13, 6, 65535, 1, 3, 0),
        script_off=0x68, script_at=0xE5,
        script_words=(40, 0x40CF, 1, 35, 0x2F6, 36, 0x2F7),
        arming=('work[207]=0 arms the Twist Mountain step-on EventRec; '
                'white-08 has work[207]=0 and white-09 has 1.'),
        forward=('Script 4 stores work[207]=1, sets flag 758 and clears flag '
                 '759; white-09 records work[207]=1 and flag 758 set.'),
        set=(758,), work={207: 1}, require_work={207: 0},
    ),
    Spec(
        id='white-castle-rest-arm', title='The Shadow Triad opens the castle corridor',
        kind='plasma', base='white-09', next_base='white-10',
        map=264, zone=264, x=25, y=19, height16=0, direction=1,
        trigger='frame', gate_off=0x236, gate_words=(16549, 0, 1),
        script_off=0xFF, script_at=0x3F9,
        script_words=(40, 0x40A5, 1, 36, 0x29D, 35, 0xB9),
        arming=('work[165]=0 selects the castle entrance frame script on '
                'map load; white-09 has work[165]=0 and white-10 has 1.'),
        forward=('Script 1 stores work[165]=1, clears flag 669 and sets '
                 'flag 185; white-10 records work[165]=1, flag 669 clear '
                 'and flag 185 set.'),
        set=(740,), clear=(601,), work={165: 1},
        require_work={165: 0}, require_set=(601,), require_clear=(740,),
    ),
    Spec(
        id='white-n-throne-awakening', title='N calls the legendary dragon',
        kind='plasma', base='white-09', next_base='white-10',
        map=278, zone=278, x=14, y=42, height16=0, direction=1,
        trigger='pos', gate_off=0x10A,
        gate_words=(3, 1, 16566, 0, 0, 14, 42, 5, 1, 0, 0),
        script_off=0x334, script_at=0x342, script_words=(40, 0x40B6, 2),
        arming=('work[182]=1 arms the throne-room step-on EventRec; '
                'white-09 has work[182]=0 and white-10 has 5.'),
        forward=('Script 3 stores work[182]=2 as the legendary stone '
                 'awakens; white-10 records work[182]=5.'),
        work={182: 2}, require_work={182: 0},
    ),
)


def main() -> None:
    archives = Archives(TREE)
    scenes = [compile_scene(archives, spec) for spec in SCENES]
    ids = [scene['id'] for scene in scenes]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate scene ids')
    if not 15 <= len(scenes) <= 80:
        raise ValueError(f'Expected 15..80 scenes, got {len(scenes)}')
    OUTPUT.write_text(json.dumps(scenes, indent=2, ensure_ascii=False) + '\n')
    print(f'Wrote {len(scenes)} scenes to {OUTPUT}')


if __name__ == '__main__':
    main()