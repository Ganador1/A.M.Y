#!/usr/bin/env python3
"""Tests for runtime provenance continuous hash-chaining and journal integrity."""
from __future__ import annotations

import json
from pathlib import Path
import pytest
from core.provenance import ProvenanceManager


def test_hash_chain_sequential_linking(tmp_path):
    pm = ProvenanceManager(base_dir=tmp_path)
    r1 = pm.record_execution('tool_a', 'in1', 'out1', True, 0.1, experiment_id='exp_1')
    r2 = pm.record_execution('tool_b', 'in2', 'out2', True, 0.2, experiment_id='exp_2')
    r3 = pm.record_execution('tool_c', 'in3', 'out3', True, 0.3, experiment_id='exp_3')

    assert r1['provenance_version'] == '2.0'
    assert r1['integrity']['journal_sequence'] == 1
    assert r1['integrity']['prev_record_hash'] == ''

    assert r2['provenance_version'] == '2.0'
    assert r2['integrity']['journal_sequence'] == 2
    assert r2['integrity']['prev_record_hash'] == r1['integrity']['record_hash']

    assert r3['provenance_version'] == '2.0'
    assert r3['integrity']['journal_sequence'] == 3
    assert r3['integrity']['prev_record_hash'] == r2['integrity']['record_hash']

    # Verify journal passes
    j_res = pm.verify_journal()
    assert j_res['integrity_verified'] is True
    assert j_res['total_records'] == 3
    assert j_res['head_hash'] == r3['integrity']['record_hash']
    assert not j_res['errors']


def test_journal_detects_tampering(tmp_path):
    pm = ProvenanceManager(base_dir=tmp_path)
    pm.record_execution('tool_a', 'in1', 'out1', True, 0.1, experiment_id='exp_1')
    pm.record_execution('tool_b', 'in2', 'out2', True, 0.2, experiment_id='exp_2')

    journal_path = tmp_path / 'provenance_journal.jsonl'
    lines = journal_path.read_text(encoding='utf-8').splitlines()
    entry2 = json.loads(lines[1])
    entry2['record_hash'] = '0' * 64
    lines[1] = json.dumps(entry2)
    newline = chr(10)
    journal_path.write_text(newline.join(lines) + newline, encoding='utf-8')

    j_res = pm.verify_journal()
    assert j_res['integrity_verified'] is False
    assert len(j_res['errors']) > 0


def test_journal_detects_experiment_dir_tampering(tmp_path):
    pm = ProvenanceManager(base_dir=tmp_path)
    pm.record_execution('tool_a', 'in1', 'out1', True, 0.1, experiment_id='exp_1')
    pm.record_execution('tool_b', 'in2', 'out2', True, 0.2, experiment_id='exp_2')

    # Modify output of exp_1
    (tmp_path / 'exp_1' / 'output.txt').write_text('tampered_output', encoding='utf-8')
    j_res = pm.verify_journal()
    assert j_res['integrity_verified'] is False
    assert any('exp_1' in err for err in j_res['errors'])


def test_relinked_journal_cannot_reorder_unchanged_records(tmp_path):
    pm = ProvenanceManager(base_dir=tmp_path)
    for index in range(3):
        pm.record_execution('tool', str(index), 'out', True, .1,
                            experiment_id=f'exp_{index}')
    entries = [json.loads(line) for line in pm.journal_path.read_text().splitlines()]
    previous = ''
    for index, entry in enumerate(reversed(entries), 1):
        entry['sequence'] = index
        entry['prev_record_hash'] = previous
        previous = entry['record_hash']
    pm.journal_path.write_text(''.join(json.dumps(e) + '\n' for e in reversed(entries)))
    assert pm.verify_journal()['integrity_verified'] is False


@pytest.mark.parametrize('field,value', [
    ('experiment_id', None), ('experiment_id', ''),
    ('record_hash', 'invented'), ('timestamp', 'invented'),
    ('tool_output_hash', '0' * 64), ('sequence', True),
])
def test_journal_requires_complete_record_bound_metadata(tmp_path, field, value):
    pm = ProvenanceManager(base_dir=tmp_path)
    pm.record_execution('tool', 'in', 'out', True, .1, experiment_id='exp_1')
    entry = json.loads(pm.journal_path.read_text())
    entry[field] = value
    pm.journal_path.write_text(json.dumps(entry) + '\n')
    assert pm.verify_journal()['integrity_verified'] is False


def test_missing_runtime_journal_is_not_verified_as_empty(tmp_path):
    pm = ProvenanceManager(base_dir=tmp_path)
    pm.record_execution('tool', 'in', 'out', True, .1, experiment_id='exp_1')
    pm.journal_path.unlink()
    result = pm.verify_journal()
    assert result['integrity_verified'] is False
    assert 'missing journal' in result['errors'][0]
    assert not pm.journal_path.exists()


@pytest.mark.parametrize('value', [None, [], 'not an entry'])
def test_malformed_runtime_journal_fails_closed(tmp_path, value):
    pm = ProvenanceManager(base_dir=tmp_path)
    pm.journal_path.write_text(json.dumps(value) + '\n')
    assert pm.verify_journal()['integrity_verified'] is False
