"""Exercise cross-base staging using local raw donors and optional Sinjoh gym traces."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('cli', type=Path)
parser.add_argument('bases', type=Path)
parser.add_argument('--sinjoh-run', type=Path, help='Directory containing pt-gym-*/end.sav')
args = parser.parse_args()


def run(*argv, code=0):
    proc = subprocess.run([args.cli, 'timeline', *argv], capture_output=True, text=True)
    if proc.returncode != code:
        raise RuntimeError(f'{argv}: expected {code}, got {proc.returncode}: {proc.stderr}')
    return json.loads(proc.stdout).get('result')


sources = {}
for region in ('platinum', 'unova'):
    for row in json.loads((root / f'registry/{region}-sources.json').read_text()):
        path = args.bases / row['file']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row['sha256'], path
        sources[row['id']] = path

points = run('list')
by_id = {p['id']: p for p in points}
recorded = [p for p in points if p['derivedFrom'] is None]
assert set(sources) == {p['id'] for p in recorded}
with tempfile.TemporaryDirectory() as tmp:
    output = Path(tmp) / 'stage.sav'
    for target in recorded:
        donor = sources[target['id']]
        assert run('check', donor, '--id', target['id'])['exact'] == [target['id']]
        base = next((sources[p['id']] for p in points if p['game'] == target['game']
                     and p['hasParty'] == target['hasParty'] and p != target), donor)
        result = run('build', base, '--id', target['id'], '--out', output)
        assert result['outputSha256'] == hashlib.sha256(output.read_bytes()).hexdigest()
        assert run('check', output, '--id', target['id'])['exact'] == [target['id']]
        output.unlink()
    by_hash = {p['sourceSha256']: sources[p['id']] for p in recorded}
    for target in recorded:
        if previous := target['previousSha256']:
            result = run('build', by_hash[previous], '--next', '--out', output)
            assert result['checkpoint']['id'] == target['id']
            assert run('check', output)['exact'] == [target['id']]
            output.unlink()

    # Derived checkpoints have no raw donor: stage them from their root recorded
    # checkpoint and check that --next follows the declared derivedFrom chain.
    def root_donor(point):
        while (parent := point['derivedFrom']) is not None:
            point = by_id[parent]
        return sources[point['id']]

    def build_point(point, dest):
        result = run('build', root_donor(point), '--id', point['id'], '--out', dest)
        assert run('check', dest, '--id', point['id'])['exact'] == [point['id']]
        return result

    derived = [p for p in points if p['derivedFrom'] is not None]
    for target in derived:
        assert by_id[target['derivedFrom']]['sourceSha256'] == target['previousSha256']
        build_point(target, output)
        output.unlink()
    # --next is checked only along recorded edges; derived branches from one
    # parent (e.g. pt-gym-8 -> pt-league-first and pt-sandgem-guardians) are
    # intentionally ambiguous without --id.
    white = sources['white-01']
    run('build', white, '--next', '--out', output, code=6)
    run('build', white, '--badges', '255', '--out', output, code=6)
    run('build', white, '--id', 'black-01', '--out', output, code=6)
    run('build', white, '--current', '--work', '318=1', '--out', output, code=2)
    run('build', white, '--current', '--experimental', '--flag', '7=0', '--flag', '7=1', '--out', output, code=2)
    run('build', white, '--id', 'white-02', '--dry-run', '--out', output)
    assert not output.exists()
    for game in ('pt-01', 'white-01'):
        damaged = bytearray(sources[game].read_bytes())
        for offset in ([0xDAC, 0x40DAC] if game == 'pt-01' else [0x20100]):
            damaged[offset] ^= 1
        bad = Path(tmp) / 'damaged.sav'
        bad.write_bytes(damaged)
        run('build', bad, '--id', game, '--out', output, code=4)
        assert not output.exists()
    print(f'{len(recorded)} recorded + {len(derived)} derived checkpoints verified, including selection, CRC and dry-run checks')
    if args.sinjoh_run:
        for rule in run('gyms'):
            folder = args.sinjoh_run / ('pt-gym-' + rule['leader'].lower())
            actual = run('inspect', folder / 'end.sav')
            assert actual['point']['badges'] & (1 << rule['badge']), folder
            assert all(f in actual['flags'] for f in rule['set'] + [rule['received']]), folder
            assert all(f not in actual['flags'] for f in rule['clear']), folder
            assert all(actual['work'][int(i)] == value for i, value in rule['work'].items()), folder
        print('All eight gym victory postconditions agree with the supplied Sinjoh traces')
