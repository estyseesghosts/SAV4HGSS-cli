"""Compile League and castle checkpoints against both local BW1 zone/script archives."""
import json
from pathlib import Path
import struct
import sys

tree = Path(next(a for a in sys.argv[1:] if not a.startswith('--')))
DERIVE = '--derive' in sys.argv
sys.path.insert(0, str(tree / 'tools/assets'))
import narc
import zones

registry = Path(__file__).resolve().parents[1] / 'registry'
# Black donors jump from 0 to 4 badges (black-00 -> black-01). White donors
# white-01, white-02 and white-03 bracket 1, 2 and 3 badges and share the exact
# zone/script/event archives asserted above, so their forward flag and work
# deltas bridge the Black gap. Each derived step leaves its gym victory flag
# (2482, 2483, 2484) unset for the matching gym-after scene; those flags are
# trainer defeated flags written by EVENT_TRAINER_SetDefeatedFlag
# (aletheia/src/game/ov010/event_trainer.c:90; scrcmd_work.c:1228-1235).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import derive_checkpoints as derive

DERIVED_BLACK = [
    dict(id='black-trio', parent='black-00', next='black-01', badge=0,
         donor='white-01', leave_flag=2482,
         derivation=('Trio Badge forward from black-00: badge bit 0 '
                     '[arm9/beacon.c:415 MISC_SetBadge]; trainer-defeated flags '
                     '2480/2481 [ov010/event_trainer.c:90, scrcmd_work.c:1228]; '
                     'forward story flags and work matching white-01, bounded by '
                     'black-01. a/1/2/5 #6+0x370 work[136]=1 -> a/0/5/7 '
                     '#12+0x4d8/0x4dc/0x4e2; a/1/2/5 #9+0xd4 work[135]=1 -> '
                     'a/0/5/7 #18+0x156. Badge-0 checks a/0/5/7 #12+0x206, '
                     '#14+0x92, #18+0x8f [ov010/scrcmd_work.c:873]. '
                     'Flag 2482 left clear for black-gym-trio-after.')),
    dict(id='black-virginia', parent='black-trio', next='black-01', badge=1,
         donor='white-02', leave_flag=2483,
         derivation=('Virginia Badge forward from black-trio: badge bit 1 '
                     '[arm9/beacon.c:415]; forward flags and work matching '
                     'white-02, bounded by black-01. a/1/2/5 #16+0x3ce '
                     'work[146]=3 -> a/0/5/7 #32+0x70d/0x713/0x717 '
                     '(work[146]=4, set 563, clear 547); badge-1 checks '
                     'a/0/5/7 #34+0x1c, #36+0x2ee, #38+0x426 '
                     '[ov010/scrcmd_work.c:873]. Flag 2482 left clear for '
                     'black-gym-virginia-after [ov010/event_trainer.c:90].')),
    dict(id='black-bug', parent='black-virginia', next='black-01', badge=2,
         donor='white-03', leave_flag=2484,
         derivation=('Bug Badge forward from black-virginia: badge bit 2 '
                     '[arm9/beacon.c:415]; forward flags and work matching '
                     'white-03, bounded by black-01. a/1/2/5 #31+0x278 '
                     'work[175]=4 -> a/0/5/7 #62+0xa3 (work[175]=5); '
                     'a/1/2/5 #31+0x20c work[175]=0 -> a/0/5/7 '
                     '#62+0x1bb/0x1c1/0x1c5/0x1c9/0x1cf; badge-2 checks '
                     'a/0/5/7 #58+0x16f, #652+0x1c '
                     '[ov010/scrcmd_work.c:873]. Flag 2483 left clear for '
                     'black-gym-burgh-after [ov010/event_trainer.c:90].')),
]


def derive_black_checkpoints(write=False):
    """Build and optionally write the three forward Black badge bridges."""
    b0, b1 = derive.load_state('black-00'), derive.load_state('black-01')
    allowed_set = set(b1['flags']) - set(b0['flags'])
    allowed_clear = set(b0['flags']) - set(b1['flags'])
    states = {'black-00': b0, 'black-01': b1}
    written = []
    for spec in DERIVED_BLACK:
        parent, donor = states[spec['parent']], derive.load_state(spec['donor'])
        flags = set(parent['flags'])
        flags |= (set(donor['flags']) - set(b0['flags'])) & allowed_set
        flags.discard(spec['leave_flag'])
        assert not (set(parent['flags']) & allowed_clear - flags), spec['id']
        work = list(parent['work'])
        for i in range(318):
            if parent['work'][i] < donor['work'][i] <= b1['work'][i]:
                work[i] = donor['work'][i]
        state = parent | {
            'badges': (1 << (spec['badge'] + 1)) - 1,
            'flags': sorted(flags),
            'work': work,
        }
        assert state['badges'] <= b1['badges']
        assert set(state['flags']) - set(parent['flags']) <= set(b1['flags']) - set(parent['flags']), spec['id']
        assert set(parent['flags']) - set(state['flags']) <= set(parent['flags']) - set(b1['flags']), spec['id']
        assert all(parent['work'][i] == state['work'][i] or
                   parent['work'][i] < state['work'][i] <= b1['work'][i]
                   for i in range(318)), spec['id']
        states[spec['id']] = state
        if write:
            record = derive.write_derived(spec['id'], state, spec['parent'], spec['derivation'])
            written.append((spec['id'], record['sourceSha256']))
        else:
            assert derive.load_checkpoint(spec['id'])['state'] == state, spec['id']
    return written


archives = []
for version in ['extract', 'extract_white']:
    def load(path):
        return narc.parse_file(tree / version / 'data/a' / path)
    archives.append((zones.parse_table(load('0/1/2').read(0)), load('1/2/5'), load('0/5/7')))


def member(zone, script=True):
    values = [scripts.read(2 * zone) if script else events.read(table[zone]['zone_perm'])
              for table, events, scripts in archives]
    assert values[0] == values[1], zone
    return values[0]


def check(zone, offset, *words):
    assert struct.unpack_from('<' + 'H' * len(words), member(zone), offset) == words, (zone, offset)


def check_event(zone, offset, *words):
    assert struct.unpack_from('<' + 'H' * len(words), member(zone, False), offset) == words, (zone, offset)


def trigger(zone, variable, expected):
    data = member(zone, False)
    bg, npcs, doors, triggers = data[4:8]
    start = 8 + bg * 20 + npcs * 36 + doors * 20
    records = [struct.unpack_from('<11H', data, start + i * 22) for i in range(triggers)]
    return next(r for r in records if r[1:5] == (expected, variable, 0, 0))


# Aletheia ov010/script_work_cmd.c and the handler table at 0x0217062C.
# op 35/36 set/clear an event flag, 40 stores a constant to a work slot.
check(136, 0x260, 40, 0x40A1, 1)
check(137, 0x49, 36, 357)

# ---------------------------------------------------------------------------
# Eight gyms before/after for both titles. Every gate, script op and badge
# check below is asserted against both extract and extract_white; every staged
# flag/work transition is checked forward between its base and the next
# recorded checkpoint. Badge bits follow MISC_SetBadge (arm9/beacon.c:415,
# ov010/scrcmd_work.c:881). Trainer-defeated flags 2480..2489 and the
# 2416..2424 sequence are set by EVENT_TRAINER_SetDefeatedFlag
# (ov010/event_trainer.c:90, ov010/scrcmd_work.c:1228-1235).
# ---------------------------------------------------------------------------
GATE_SRC = 'aletheia/src/game/ov010/script_sys.c:536'
POS_SRC = 'aletheia/src/game/ov010/eventdata_system.c:660/1163'
FLAG_SRC = 'aletheia/src/game/ov010/script_work_cmd.c:423/432/520'
BADGE_SRC = 'aletheia/src/game/ov010/scrcmd_work.c:873/881'
DEFEAT_SRC = 'aletheia/src/game/ov010/event_trainer.c:90'
BADGE_BIT_SRC = 'aletheia/src/game/arm9/beacon.c:415'
LOC_SRC = 'aletheia/src/game/ov020/event_mapchange.c:758/2040'


def gym_scene(name, title, base, next_base, badges, zone, x, y, height16,
              gate, ops, set_flags=(), clear_flags=(), work=None,
              require_work=None, require_set=(), require_clear=(),
              direction=1, notes=''):
    game = 'black' if base.startswith('black-') else 'white'
    assert (game == 'black') == base.startswith('black-')
    source, following = derive.load_state(base), derive.load_state(next_base)
    assert source['game'] == ('B' if game == 'black' else 'W'), name
    assert source['badges'] == badges, (name, source['badges'], badges)
    flags, w = set(source['flags']), source['work']
    assert following['badges'] >= badges, name
    assert not (set(set_flags) & set(clear_flags)), name
    for f in set_flags:
        assert f not in flags and f != 0x966 and f in following['flags'], (name, f)
    for f in clear_flags:
        assert f in flags and f != 0x966 and f not in following['flags'], (name, f)
    for f in require_set:
        assert f in flags, (name, f)
    for f in require_clear:
        assert f not in flags, (name, f)
    for i, v in (work or {}).items():
        assert w[i] != v and w[i] < v <= following['work'][i], (name, i, v)
    for i, v in (require_work or {}).items():
        assert w[i] == v, (name, i, v)
    sources = []
    if gate is not None:
        gz, goff, gwords = gate
        check_event(gz, goff, *gwords)
        sources.append(f'a/1/2/5 #{archives[0][0][gz]["zone_perm"]}+{goff:#x}: ' +
                       ' '.join(f'{v:04x}' for v in gwords))
        sources.extend([GATE_SRC, POS_SRC])
    for oz, ooff, owords in ops:
        check(oz, ooff, *owords)
        sources.append(f'a/0/5/7 #{2 * oz}+{ooff:#x}: ' +
                       ' '.join(f'{v:04x}' for v in owords))
    sources.extend([FLAG_SRC, BADGE_SRC, DEFEAT_SRC, BADGE_BIT_SRC, LOC_SRC,
                    f'a/0/0/3 #{archives[0][0][zone]["script_id"]}',
                    f'{base} -> {next_base}: badge {badges:#04b} to '
                    f'{following["badges"]:#04b}, forward flags/work'])
    return dict(id=f'{game}-gym-{name}', title=title, kind='gym', base=base,
                map=zone, x=x, y=y, height16=height16, direction=direction,
                requireBadges=badges,
                requireSet=sorted(require_set) or None,
                requireClear=sorted(require_clear) or None,
                requireWork={str(k): v for k, v in sorted((require_work or {}).items())} or None,
                set=sorted(set_flags), clear=sorted(clear_flags),
                work={str(k): v for k, v in sorted((work or {}).items())},
                notes=notes + ' Party, boxes and clock come from the base; '
                              'Continue discards old actors and runs the armed gate.',
                sources=sources)


GYM_SCENES = [
    # ---------------------------------------------------------------- Black
    gym_scene('trio-before', 'Bianca and Cheren, before the Trio Badge',
              'black-00', 'black-trio', 0, 6, 769, 587, 0,
              (6, 0x370, (16520, 1, 14)),
              [(6, 0x4dc, (40, 0x4088, 2)), (6, 0x4e2, (40, 0x4087, 1)),
               (6, 0x18a, (213, 0x8008, 0))],
              work={136: 1}, notes='Arm work[136]=1 so the Nuvema scene script runs on Continue; '
              'badge 0 is still clear and the script advances work[136]=2, work[135]=1.'),
    gym_scene('trio-after', 'Trio Badge settled on the road to Nacrene',
              'black-trio', 'black-virginia', 1, 10, 1, 4, 0,
              (10, 0xa8, (16518, 0, 1)),
              [(10, 0x92, (40, 0x4086, 1)), (10, 0x98, (40, 0x4094, 1)),
               (9, 0x8f, (213, 0x8008, 0))],
              set_flags=(2482,), notes='One badge is owned; stage the observed trainer-defeated '
              'flag 2482 from white-02/black-01 after the opening Trio sequence.'),
    gym_scene('virginia-before', 'Lenora, before the Virginia Badge',
              'black-trio', 'black-virginia', 1, 16, 641, 582, 0,
              (16, 0x3ce, (16530, 3, 7)),
              [(16, 0x70d, (40, 0x4092, 4)), (16, 0x713, (35, 563)),
               (17, 0x18d, (213, 0x8008, 1))],
              work={146: 3}, require_work={146: 0},
              notes='Arm work[146]=3 for the Nacrene Museum script that sets flag 563 '
              'and advances work[146]=4; badge 1 is still clear.'),
    gym_scene('virginia-after', 'Virginia Badge settled at Nacrene Gym',
              'black-virginia', 'black-bug', 3, 18, 12, 28, 0,
              (18, 0x2ec, (3, 0, 16522, 0, 0, 8, 29, 3, 1, 0, 0)),
              [(18, 0x2ee, (213, 0x8008, 1)), (18, 0x134, (40, 0x8020, 0))],
              set_flags=(2483,), notes='Badge 1 owned; stage the trainer-defeated flag 2483 '
              'observed in white-03/black-01 after the Nacrene victory.'),
    gym_scene('burgh-before', 'Burgh, before the Bug Badge',
              'black-virginia', 'black-bug', 3, 31, 25, 52, 0,
              (31, 0x278, (16559, 4, 3)),
              [(31, 0xa3, (40, 0x40af, 5)), (29, 0x16f, (213, 0x8008, 2))],
              work={175: 4}, require_work={175: 0},
              notes='Arm work[175]=4 so the Castelia Gym scene script advances '
              'work[175]=5; badge 2 is still clear.'),
    gym_scene('burgh-after', 'Bug Badge settled after the Castelia Gym',
              'black-bug', 'black-01', 7, 31, 24, 48, 0,
              (31, 0x20c, (4, 0, 16559, 0, 0, 24, 48, 1, 1, 0, 0)),
              [(31, 0x1bb, (40, 0x40af, 1)), (31, 0x1c9, (40, 0x40d3, 1)),
               (29, 0x16f, (213, 0x8008, 2))],
              set_flags=(2484,), notes='Badge 2 owned; stage the trainer-defeated flag 2484 '
              'observed in white-04/black-01 after the Castelia victory.'),
    gym_scene('elesa-before', 'Elesa, before the Volt Badge',
              'black-bug', 'black-01', 7, 63, 16, 43, 32,
              (63, 0x148, (3, 0, 16395, 0, 0, 29, 33, 1, 1, 32, 0)),
              [(63, 0x107, (213, 0x8008, 3))],
              set_flags=(116, 117), notes='Step-on gate in Nimbasa Gym checks badge 3; '
              'stage the observed forward Nimbasa flags 116/117 from black-01.'),
    gym_scene('elesa-after', 'Volt Badge settled on the way to Driftveil',
              'black-01', 'black-02', 15, 62, 395, 436, 16,
              (62, 0x3c2, (16521, 2, 20)),
              [(62, 0xb61, (213, 0x8008, 3))],
              set_flags=(2487,), notes='Four badges owned; stage the forward trainer-defeated '
              'flag 2487 observed in black-02/white-07 after the Nimbasa victory.'),
    gym_scene('clay-before', 'Clay, before the Quake Badge',
              'black-01', 'black-02', 15, 96, 206, 404, 0,
              (96, 0x598, (9, 2, 16527, 0, 0, 206, 404, 1, 4, 0, 0)),
              [(96, 0x444, (40, 0x408f, 3)), (98, 0x71, (213, 0x8008, 4))],
              work={143: 4}, require_work={143: 3},
              notes='Arm work[143]=4 on the Driftveil trigger; script 9 checks '
              'badge 4 in Clay’s gym (zone 98) and advances work[143]=5.'),
    gym_scene('clay-after', 'Quake Badge settled at Driftveil Gym',
              'black-02', 'black-03', 31, 98, 4, 8, 0,
              (96, 0x598, (9, 2, 16527, 0, 0, 206, 404, 1, 4, 0, 0)),
              [(98, 0x71, (213, 0x8008, 4)), (98, 0x112, (213, 0x8008, 4)),
               (96, 0x444, (40, 0x408f, 3))],
              set_flags=(2488,),
              notes='Five badges owned; stage the forward trainer-defeated flag 2488 '
              'observed in black-03/white-08 after the Driftveil victory.'),
    gym_scene('skyla-before', 'Skyla, before the Jet Badge',
              'black-02', 'black-03', 31, 107, 100, 295, 0,
              (107, 0x332, (16537, 2, 13)),
              [(107, 0x13d, (40, 0x4099, 3)), (108, 0xba, (213, 0x8008, 5))],
              work={153: 2}, require_work={153: 1},
              notes='Arm work[153]=2 for the Mistralton frame script that stores '
              'work[153]=3 and sets flag 804; badge 5 is still clear.'),
    gym_scene('skyla-after', 'Jet Badge settled at Mistralton Gym',
              'black-03', 'black-04', 63, 108, 13, 35, 0,
              (107, 0x332, (16537, 2, 13)),
              [(108, 0xba, (213, 0x8008, 5)), (108, 0x163, (213, 0x8008, 5))],
              set_flags=(2489,), notes='Six badges owned; stage the forward trainer-defeated '
              'flag 2489 observed in black-04/white-09 after the Mistralton victory.'),
    gym_scene('brycen-before', 'Brycen, before the Ice Badge',
              'black-03', 'black-04', 63, 114, 23, 53, 0,
              (114, 0x2be, (4, 0, 16399, 0, 0, 23, 53, 1, 1, 0, 0)),
              [(114, 0x42, (213, 0x8008, 6)), (114, 0x1e4, (213, 0x8008, 6))],
              set_flags=(590, 602), notes='Icirrus Gym step-on gate checks badge 6; '
              'stage the observed forward flags 590/602 from black-04.'),
    gym_scene('brycen-after', 'Ice Badge settled at Icirrus Gym',
              'black-04', 'black-05', 127, 114, 15, 60, 48,
              (114, 0x2a8, (5, 0, 16399, 0, 0, 59, 41, 1, 1, 48, 0)),
              [(114, 0x1e4, (213, 0x8008, 6)), (114, 0x285, (213, 0x8008, 6))],
              set_flags=(2491,), notes='Seven badges owned; stage the forward trainer-defeated '
              'flag 2491 observed in black-05 after the Icirrus victory.'),
    gym_scene('legend-before', 'Drayden, before the Legend Badge',
              'black-04', 'black-05', 127, 121, 25, 42, 16,
              (121, 0x1ea, (3, 0, 16384, 0, 0, 6, 29, 1, 1, 16, 0)),
              [(121, 0x83, (213, 0x8008, 7)), (121, 0x3c5, (133, 0x112, 0, 0))],
              set_flags=(136, 137), notes='Opelucid Gym gate and trainer 274 battle script; '
              'stage the observed forward flags 136/137 from black-05.'),
    gym_scene('legend-after', 'Legend Badge settled before the League',
              'black-05', 'black-06', 255, 121, 29, 42, 16,
              (121, 0x1d4, (4, 0, 16384, 0, 0, 18, 29, 1, 1, 16, 0)),
              [(121, 0x4b2, (213, 0x8008, 7)), (121, 0x55d, (213, 0x8008, 7))],
              set_flags=(2409,), notes='Eight badges owned; no badge-8 donor exists below '
              'black-05, so the post-victory League-approach flag 2409 from '
              'black-06 is staged at the Opelucid Gym door.'),
    # ---------------------------------------------------------------- White
    gym_scene('trio-after', 'Trio Badge settled on the road to Nacrene',
              'white-01', 'white-02', 1, 10, 1, 4, 0,
              (10, 0xa8, (16518, 0, 1)),
              [(10, 0x92, (40, 0x4086, 1)), (10, 0x98, (40, 0x4094, 1)),
               (9, 0x8f, (213, 0x8008, 0))],
              set_flags=(2483,),
              notes='One badge is owned; white-01 has no zero-badge White predecessor, '
                    'so this is the post-Trio continuation toward Nacrene, staging '
                    'the observed trainer-defeated flag 2483 from white-02.'),
    gym_scene('virginia-before', 'Lenora, before the Virginia Badge',
              'white-01', 'white-02', 1, 16, 641, 582, 0,
              (16, 0x3ce, (16530, 3, 7)),
              [(16, 0x70d, (40, 0x4092, 4)), (16, 0x713, (35, 563)),
               (17, 0x18d, (213, 0x8008, 1))],
              work={146: 3}, require_work={146: 0},
              notes='Arm work[146]=3 for the Nacrene Museum script that sets flag 563 '
              'and advances work[146]=4; badge 1 is still clear.'),
    gym_scene('virginia-after', 'Virginia Badge settled at Nacrene Gym',
              'white-02', 'white-03', 3, 18, 12, 28, 0,
              (18, 0x2ec, (3, 0, 16522, 0, 0, 8, 29, 3, 1, 0, 0)),
              [(18, 0x2ee, (213, 0x8008, 1))],
              set_flags=(2484,), notes='Badge 1 owned; stage the trainer-defeated flag 2484 '
              'observed in white-03 after the Nacrene victory.'),
    gym_scene('burgh-before', 'Burgh, before the Bug Badge',
              'white-02', 'white-03', 3, 31, 25, 52, 0,
              (31, 0x278, (16559, 4, 3)),
              [(31, 0xa3, (40, 0x40af, 5)), (29, 0x16f, (213, 0x8008, 2))],
              work={175: 4}, require_work={175: 0},
              notes='Arm work[175]=4 so the Castelia Gym scene script advances '
              'work[175]=5; badge 2 is still clear.'),
    gym_scene('burgh-after', 'Bug Badge settled after the Castelia Gym',
              'white-03', 'white-04', 7, 31, 24, 48, 0,
              (31, 0x20c, (4, 0, 16559, 0, 0, 24, 48, 1, 1, 0, 0)),
              [(31, 0x1bb, (40, 0x40af, 1)), (29, 0x16f, (213, 0x8008, 2))],
              set_flags=(2485,), notes='Badge 2 owned; stage the forward trainer-defeated '
              'flag 2485 observed in white-04 after the Castelia victory.'),
    gym_scene('elesa-before', 'Elesa, before the Volt Badge',
              'white-03', 'white-04', 7, 63, 16, 43, 32,
              (63, 0x148, (3, 0, 16395, 0, 0, 29, 33, 1, 1, 32, 0)),
              [(63, 0x107, (213, 0x8008, 3))],
              set_flags=(116, 117), notes='Step-on gate in Nimbasa Gym checks badge 3; '
              'stage the observed forward flags 116/117 from white-04.'),
    gym_scene('elesa-after', 'Volt Badge settled on the way to Driftveil',
              'white-04', 'white-05', 15, 62, 395, 436, 16,
              (62, 0x3c2, (16521, 2, 20)),
              [(62, 0xb61, (213, 0x8008, 3))],
              set_flags=(2486,), notes='Four badges owned; stage the forward trainer-defeated '
              'flag 2486 observed in white-05 after the Nimbasa victory.'),
    gym_scene('clay-before', 'Clay, before the Quake Badge',
              'white-04', 'white-05', 15, 96, 206, 404, 0,
              (96, 0x598, (9, 2, 16527, 0, 0, 206, 404, 1, 4, 0, 0)),
              [(96, 0x444, (40, 0x408f, 3)), (98, 0x71, (213, 0x8008, 4))],
              work={143: 2}, require_work={143: 0},
              notes='Arm work[143]=2 on the Driftveil trigger; script 9 checks '
              'badge 4 in Clay’s gym (zone 98) and advances work[143]=3.'),
    gym_scene('clay-after', 'Quake Badge settled at Driftveil Gym',
              'white-05', 'white-06', 31, 98, 4, 8, 0,
              (96, 0x598, (9, 2, 16527, 0, 0, 206, 404, 1, 4, 0, 0)),
              [(98, 0x71, (213, 0x8008, 4)), (98, 0x112, (213, 0x8008, 4))],
              work={143: 5}, set_flags=(2487,),
              notes='Five badges owned; stage the forward trainer-defeated flag 2487 '
              'observed in white-06 after the Driftveil victory.'),
    gym_scene('skyla-before', 'Skyla, before the Jet Badge',
              'white-05', 'white-06', 31, 107, 100, 295, 0,
              (107, 0x332, (16537, 2, 13)),
              [(107, 0x13d, (40, 0x4099, 3)), (108, 0xba, (213, 0x8008, 5))],
              work={153: 2}, require_work={153: 0},
              notes='Arm work[153]=2 for the Mistralton frame script that stores '
              'work[153]=3 and sets flag 804; badge 5 is still clear.'),
    gym_scene('skyla-after', 'Jet Badge settled at Mistralton Gym',
              'white-06', 'white-07', 63, 108, 13, 35, 0,
              (107, 0x332, (16537, 2, 13)),
              [(108, 0xba, (213, 0x8008, 5)), (108, 0x163, (213, 0x8008, 5))],
              set_flags=(2488,), notes='Six badges owned; stage the forward trainer-defeated '
              'flag 2488 observed in white-07 after the Mistralton victory.'),
    gym_scene('brycen-before', 'Brycen, before the Ice Badge',
              'white-06', 'white-07', 63, 114, 23, 53, 0,
              (114, 0x2be, (4, 0, 16399, 0, 0, 23, 53, 1, 1, 0, 0)),
              [(114, 0x42, (213, 0x8008, 6)), (114, 0x1e4, (213, 0x8008, 6))],
              set_flags=(135, 181), notes='Icirrus Gym step-on gate checks badge 6; '
              'stage the observed forward flags 135/181 from white-07.'),
    gym_scene('brycen-after', 'Ice Badge settled at Icirrus Gym',
              'white-07', 'white-08', 127, 114, 15, 60, 48,
              (114, 0x2a8, (5, 0, 16399, 0, 0, 59, 41, 1, 1, 48, 0)),
              [(114, 0x1e4, (213, 0x8008, 6)), (114, 0x285, (213, 0x8008, 6))],
              set_flags=(2489,), notes='Seven badges owned; stage the forward trainer-defeated '
              'flag 2489 observed in white-08 after the Icirrus victory.'),
    gym_scene('legend-before', 'Iris, before the Legend Badge',
              'white-07', 'white-08', 127, 121, 25, 42, 16,
              (121, 0x1ea, (3, 0, 16384, 0, 0, 6, 29, 1, 1, 16, 0)),
              [(121, 0x83, (213, 0x8008, 7)), (121, 0x3c5, (133, 0x112, 0, 0))],
              set_flags=(125, 145), notes='Opelucid Gym gate and trainer 274 battle script; '
              'stage the observed forward flags 125/145 from white-08.'),
    gym_scene('legend-after', 'Legend Badge settled before the League',
              'white-08', 'white-09', 255, 121, 29, 42, 16,
              (121, 0x1d4, (4, 0, 16384, 0, 0, 18, 29, 1, 1, 16, 0)),
              [(121, 0x4b2, (213, 0x8008, 7)), (121, 0x55d, (213, 0x8008, 7))],
              set_flags=(2415,), notes='Eight badges owned; white-09 is the first donor after '
              'the Opelucid victory, so its forward League-approach flag 2415 is '
              'staged at the Opelucid Gym door.'),
]
scenes = []
for _s in GYM_SCENES:
    _s.setdefault('requireSet', None)
    _s.setdefault('requireClear', None)
    _s.setdefault('requireWork', None)
    scenes.append(_s)
for game, base, stone in [('black', 'black-05', 616), ('white', 'white-09', 617)]:
    set_flags, clear_flags, work = set(), {357}, {0xA1: 1}
    edge = 'black-05 to black-06' if game == 'black' else 'white-09 to white-10'
    sources = ['a/0/5/7 #272+0x260, #274+0x49', f'{edge}: four win flags, flag 357 and work 0x40A1']
    def emit(name, title, zone, x, y, height, notes, kind='league', remove=False, direction=1):
        # EVENT_MAPCHANGE_DirToAngle: 1 north (angle 0), 2 south (0x8000),
        # 3 west (0x4000), 4 east (0xc000).
        scenes.append(dict(id=f'{game}-{name}', title=title, kind=kind, base=base, map=zone, x=x, y=y,
            height16=height, direction=direction, requireBadges=255, requireClear=[2400,2409,2410,2411,2412],
            requireWork={'161':0,'162':0,'182':0}, requireItems=[stone], removeItems=[stone] if remove else None,
            set=sorted(set_flags), clear=sorted(clear_flags), work=dict(work), notes=notes,
            sources=[*sources, f'a/1/2/5 #{zone}, a/0/5/7 #{2*zone}, a/0/0/3 #{archives[0][0][zone]["script_id"]}']))
    # A legal first challenge can take the four rooms in any order. Stage each first.
    for i, (leader, offset) in enumerate([('Shauntal',0xC8),('Grimsley',0xD8),('Marshal',0xD8),('Caitlin',0xCA)]):
        zone = 140+i
        check(zone, offset, 35, 2409+i)
        data = member(zone, False)
        assert data[4:6] == bytes([0,1])
        x, y, elevation = struct.unpack_from('<HHi', data, 8+0x1C)
        sources.append(f'a/0/5/7 #{2*zone}+{offset:#x} sets win flag {2409+i}')
        emit(leader.lower(), f'{leader} as first Elite Four opponent', zone, x, y+1, elevation >> 12,
             'Talk to the opponent. All four victory flags start clear.')
    set_flags.update(range(2409,2413))
    def step(name, title, zone, var, value, dx, dy, note, direction=1):
        row = trigger(zone, var, value)
        work[var-0x4000] = value
        sources.append(f'zone {zone} trigger {row[0]} requires {var:#x}={value} at {row[5]},{row[6]}')
        emit(name, title, zone, row[5]+dx, row[6]+dy, row[9], note, 'plasma', direction=direction)
    step('n-alder','N defeats Alder',144,0x40A2,0,1,1,'Step north to the confrontation after all four victories.')
    def change(zone, offset, op, field, value=None):
        check(zone,offset,op,field,*([] if value is None else [value]))
        if op == 40: work[field-0x4000] = value
        else:
            on, off = (set_flags, clear_flags) if op == 35 else (clear_flags, set_flags)
            on.add(field)
            off.discard(field)
        sources.append(f'a/0/5/7 #{2*zone}+{offset:#x}: op {op} {field:#x}' + ('' if value is None else f' = {value}'))
    change(144,0x1A0,35,2428)
    change(144,0x1FA,35,595)
    change(144,0x1FE,36,600)
    change(144,0x29D,40,0x40A2,1)
    work[0xA5] = 0
    sources.append('a/0/5/7 #529 frame table: 0x40A5=0, script 1')
    emit('sages','Seven Sages and the Gym Leaders',264,25,19,0,'The castle entrance frame script begins on load.', 'plasma')
    change(264,0x101,36,601)
    change(264,0x3F9,40,0x40A5,1)
    change(264,0x3FF,36,669)
    change(264,0x403,35,185)
    step('castle-rest','The Shadow Triad points out the rest room',265,0x40A6,0,-1,2,'Step east into the corridor trigger.', 4)
    change(265,0x15A,40,0x40A6,1)
    step('castle-triad','The Shadow Triad discusses N',269,0x40D4,0,1,1,'Step north to trigger the encounter.')
    change(269,0xD6,40,0x40D4,1)
    work[0xD5] = 0
    sources.append('a/0/5/7 #547 frame table: 0x40D5=0, script 1')
    emit('n-room','The Shadow Triad introduces N’s room',273,7,15,0,'The corridor frame script runs on entry.', 'plasma')
    change(273,0x16C,40,0x40D5,1)
    step('ghetsis-welcome','Ghetsis welcomes the stone holder',277,0x40DC,0,1,1,'Step north toward the throne room.')
    change(277,0x1E,36,803)
    change(277,0x251,40,0x40DC,1)
    step('n-throne','N calls his dragon',278,0x40B6,0,2,1,'Step north to start the throne-room sequence.')
    change(278,0x2FD,40,0x40B6,1)
    change(278,0x49A,36,660)
    step('stone','The legendary stone awakens',278,0x40B6,1,2,1,'Step north. The version-specific stone is still in the bag.')
    change(278,0x342,40,0x40B6,2)
    change(278,0x65B,36,661)
    sources.append('a/0/5/7 #556+0x604/0x618 removes item 617/616. black-07 confirms the position and removed stone.')
    dragon = 'Reshiram' if game == 'black' else 'Zekrom'
    emit(dragon.lower(),f'Face {dragon} before battling N',278,16,40,0,'Interact with the dragon to begin the capture battle.', 'legendary',True)
if DERIVE:
    for name, sha in derive_black_checkpoints(write=True):
        print(f'Wrote {name}: {sha}')
else:
    derive_black_checkpoints(write=False)
(registry / 'bw-league-scenes.json').write_text(json.dumps(scenes, indent=2, ensure_ascii=False)+'\n')
