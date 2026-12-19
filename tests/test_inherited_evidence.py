"""Cross-run exact-byte binding and streaming verification regression checks."""
from pathlib import Path
import json

import pytest

from core.execution_evidence import EvidenceRun, verify_run


def origin(tmp_path):
    run = EvidenceRun(tmp_path / 'old', metadata={})
    ref = run.blob('experiment.py', b'print(2 + 2)\n')
    run.event('experiment.result', {'files': {'experiment.py': ref}})
    seal = run.seal()
    return run, ref, seal


def test_import_binds_bytes_preserves_history_and_survives_origin_removal(tmp_path):
    old, ref, seal = origin(tmp_path)
    original_seal = (old.path / 'seal.json').read_bytes()
    new = EvidenceRun(tmp_path / 'new', metadata={})
    assert new.import_inherited_references({'episode': ref}, origin_root=tmp_path) == 1
    new.event('memory.initial', {'episode': ref})
    new.seal()
    assert (old.path / 'seal.json').read_bytes() == original_seal
    assert verify_run(new.path)['integrity_verified']
    (old.path / ref['path']).unlink()
    assert verify_run(new.path)['integrity_verified']
    events = [json.loads(line) for line in new.events_path.read_text().splitlines()]
    imported = next(e for e in events if e['kind'] == 'memory.inherited_blobs')
    payload = json.loads((new.path / imported['payload']['path']).read_bytes())
    assert payload['origins'][0]['origin_root_sha256'] == seal['root_sha256']


@pytest.mark.parametrize('mutation', ['missing', 'bytes', 'seal', 'size', 'path', 'symlink'])
def test_import_fails_closed(tmp_path, mutation):
    old, ref, _ = origin(tmp_path)
    if mutation == 'missing':
        (old.path / ref['path']).unlink()
    elif mutation == 'bytes':
        (old.path / ref['path']).write_bytes(b'altered')
    elif mutation == 'seal':
        p = old.path / 'seal.json'
        data = json.loads(p.read_text())
        data['status'] = 'tampered'
        p.write_text(json.dumps(data))
    elif mutation == 'size':
        ref['size_bytes'] += 1
    elif mutation == 'path':
        ref['path'] = '../escape'
    else:
        p = old.path / ref['path']
        external = tmp_path / 'external'
        p.rename(external)
        p.symlink_to(external)
    new = EvidenceRun(tmp_path / 'new', metadata={})
    with pytest.raises(ValueError):
        new.import_inherited_references(ref, origin_root=tmp_path)


def test_verifier_does_not_read_binary_blobs_or_event_stream_all_at_once(tmp_path, monkeypatch):
    run = EvidenceRun(tmp_path / 'streamed', metadata={})
    large = run.blob('large.bin', b'x' * (4 * 1024 * 1024))
    for i in range(20):
        run.event('result', {'iteration': i, 'raw': large})
    seal = run.seal()
    original = Path.read_bytes

    def guarded(path):
        assert path != run.events_path, 'event stream must be read line by line'
        assert path != run.path / large['path'], 'raw binary must be chunked'
        return original(path)

    monkeypatch.setattr(Path, 'read_bytes', guarded)
    result = verify_run(run.path, expected_root=seal['root_sha256'])
    assert result['integrity_verified'], result
    with (run.path / large['path']).open('r+b') as handle:
        handle.seek(2 * 1024 * 1024)
        handle.write(b'y')
    assert not verify_run(run.path)['integrity_verified']


def test_verifier_reconstructs_checkpoint_sequence_and_rejects_resealed_wrong_base(tmp_path):
    from core.execution_evidence import canonical, digest
    from core.memory_checkpoint import MemoryCheckpoints
    from test_execution_evidence import events, read_seal, rechain, replace_payload

    run = EvidenceRun(tmp_path / 'checkpointed', metadata={})
    checkpoints = MemoryCheckpoints()
    run.event('memory.checkpoint', checkpoints.encode({'facts': {'a': 1}, 'cycles': 0}))
    run.event('memory.checkpoint', checkpoints.encode({'facts': {'a': 2}, 'cycles': 1}))
    run.seal()
    assert verify_run(run.path)['integrity_verified']
    rows = events(run)
    second = [e for e in rows if e['kind'] == 'memory.checkpoint'][1]
    payload = json.loads((run.path / second['payload']['path']).read_bytes())
    payload['base_sha256'] = digest(canonical({'facts': {'a': 999}, 'cycles': 0}))
    seal = read_seal(run)
    replace_payload(run, second, payload, seal)
    rechain(run, rows, seal)
    report = verify_run(run.path)
    assert not report['integrity_verified']
    assert any('memory delta base mismatch' in error for error in report['errors'])
