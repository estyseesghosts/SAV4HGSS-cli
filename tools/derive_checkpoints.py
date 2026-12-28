"""Derive forward synthetic timeline checkpoints from recorded checkpoints.

A derived checkpoint records a modeled state obtained by applying documented
forward transitions to an existing checkpoint (gym victories, story scripts and
warps). It is not a captured raw save: sourceSha256 is the SHA-256 of its
canonical state JSON, derivedFrom names its immediate parent, and derivation
lists the operations with their decomp citations. previousSha256 chains to the
parent so `timeline build --next` can follow a derived lineage.
"""

from __future__ import annotations

import base64
import hashlib
import json
import struct
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TIMELINE = ROOT / 'registry' / 'timeline'
SINNOH = ROOT / 'registry' / 'sinnoh.json'


def canonical(state: dict[str, Any]) -> bytes:
    return json.dumps(state, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def state_sha256(state: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(state)).hexdigest()


def load_checkpoint(name: str) -> dict[str, Any]:
    return json.loads((TIMELINE / f'{name}.json').read_text())


def load_state(name: str) -> dict[str, Any]:
    return load_checkpoint(name)['state']


def write_derived(name: str, state: dict[str, Any], derived_from: str,
                  derivation: str, *, has_party: bool | None = None) -> dict[str, Any]:
    parent = load_checkpoint(derived_from)
    record: dict[str, Any] = {
        'id': name,
        'sourceSha256': state_sha256(state),
        'hasParty': parent['hasParty'] if has_party is None else has_party,
        'state': state,
        'previousSha256': parent['sourceSha256'],
        'derivedFrom': derived_from,
        'derivation': derivation,
    }
    (TIMELINE / f'{name}.json').write_text(json.dumps(record, separators=(',', ':')) + '\n')
    return record


def warp_platinum(state: dict[str, Any], map_id: int, x: int, y: int,
                  direction: int = 1) -> dict[str, Any]:
    """Mirror src/HgssSave.Core/StoryState.cs:31 WarpPlatinum."""
    field = bytearray(base64.b64decode(state['regions']['field']))
    for i, value in enumerate((map_id, -1, x, y, direction)):
        struct.pack_into('<i', field, 60 + 4 * i, value)
    flags = set(state['flags']) | {0x966}
    regions = dict(state['regions'])
    regions['field'] = base64.b64encode(bytes(field)).decode()
    return state | {'flags': sorted(flags), 'regions': regions}


def position_unova(state: dict[str, Any], map_id: int, x: int, y: int, height: int,
                   direction: int = 1, height16: int | None = None) -> dict[str, Any]:
    """Mirror src/HgssSave.Core/StoryState.cs:46 PositionUnova."""
    if state['work'][0x41] != 0:
        raise ValueError('BW work 0x4041 would dispatch script 0x83B on Continue')
    field = bytearray(base64.b64decode(state['regions']['field']))
    location = field[0x38:0x54]
    struct.pack_into('<I', location, 0, 1)
    struct.pack_into('<H', location, 4, map_id)
    struct.pack_into('<h', location, 6, -1)
    struct.pack_into('<h', location, 8, direction)
    struct.pack_into('<i', location, 0x10, x << 16)
    struct.pack_into('<i', location, 0x14, (height16 * 4096) if height16 is not None else (height << 16))
    struct.pack_into('<i', location, 0x18, y << 16)
    regions = dict(state['regions'])
    regions['field'] = base64.b64encode(bytes(field)).decode()
    return state | {'flags': sorted(set(state['flags']) | {0x966}), 'regions': regions}


def award_tm(bag: bytearray, tm: int) -> bool:
    """Mirror src/HgssSave.Core/Sinnoh.cs:35 TryAwardTm (pocket at 0x35C)."""
    pocket = bag[0x35C:0x35C + 100 * 4]
    slots = [struct.unpack_from('<HH', pocket, i * 4) for i in range(100)]
    index = next((i for i, (item, _) in enumerate(slots) if item == tm),
                 next((i for i, s in enumerate(slots) if s == (0, 0)), -1))
    if index < 0 or slots[index][1] >= 99:
        return False
    item, count = slots[index]
    slots[index] = (tm, count + 1)
    slots.sort(key=lambda s: (s[1] == 0, s[0]))
    for i, (item, count) in enumerate(slots):
        struct.pack_into('<HH', pocket, i * 4, item, count)
    bag[0x35C:0x35C + 100 * 4] = pocket
    return True


def gym_win_pt(state: dict[str, Any], gym: dict[str, Any]) -> dict[str, Any]:
    """Mirror src/HgssSave.Core/Sinnoh.cs:15 GymVictory.Win."""
    if state['game'] != 'Pt' or state['badges'] & (1 << gym['badge']):
        raise ValueError(f"badge {gym['leader']} already owned")
    if gym['received'] in state['flags']:
        raise ValueError(f"TM received flag {gym['received']} already set")
    flags = set(state['flags']) | set(gym['set'])
    flags.difference_update(gym['clear'])
    work = list(state['work'])
    for index, value in gym.get('work', {}).items():
        work[int(index)] = value
    bag = bytearray(base64.b64decode(state['regions']['bag']))
    if award_tm(bag, gym['tm']):
        flags.add(gym['received'])
    regions = dict(state['regions'])
    regions['bag'] = base64.b64encode(bytes(bag)).decode()
    return state | {
        'badges': state['badges'] | (1 << gym['badge']),
        'flags': sorted(flags),
        'work': work,
        'regions': regions,
    }


def pt_gym(name: str) -> dict[str, Any]:
    return next(g for g in json.loads(SINNOH.read_text())['gyms'] if g['leader'] == name)
