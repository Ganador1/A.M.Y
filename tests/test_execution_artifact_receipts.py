"""Native output/notification receipts: real bounded subprocesses, no cloud calls."""
import copy
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from communication.breakthrough_detector import BreakthroughDetector, provenance_assessment
from communication.report_generator import ReportGenerator
from core import provenance as provenance_module
from core.execution_evidence import EvidenceRun, verify_run
from core.provenance import ProvenanceManager
from sandbox import executor as sandbox_module
from sandbox.executor import SandboxExecutor
from skills.code_experiment import CodeExperimentSkill


def payloads(run, kind):
    result = []
    for line in run.events_path.read_bytes().splitlines():
        event = json.loads(line)
        if event['kind'] == kind:
            result.append(json.loads((run.path / event['payload']['path']).read_bytes()))
    return result


def retained_bytes(run, reference):
    raw = (run.path / reference['path']).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == reference['sha256']
    assert len(raw) == reference['size_bytes']
    return raw


def finish(run):
    seal = run.seal(status='completed')
    result = verify_run(run.path, expected_root=seal['root_sha256'])
    assert result['integrity_verified'], result
    assert result['scientific_truth_verified'] is False


@pytest.fixture
def manager(tmp_path, monkeypatch):
    manager = ProvenanceManager(tmp_path / 'experiments')
    monkeypatch.setattr(provenance_module, '_provenance', manager)
    monkeypatch.setattr(sandbox_module, '_ALLOWED_WRITE_DIRS', [tmp_path / 'sandbox-directories'])
    return manager


async def test_real_subprocess_retains_full_binary_streams_and_result_file(tmp_path, manager):
    stdout = b'O' * 6200 + b'\xff\x00'
    stderr = b'E' * 2400 + b'\xfe\x00'
    binary = bytes(range(256)) * 3
    code = (
        'import sys\n'
        f'sys.stdout.buffer.write({stdout!r})\n'
        f'sys.stderr.buffer.write({stderr!r})\n'
        f'with open("result.bin", "wb") as target:\n    target.write({binary!r})\n'
    )
    executor = SandboxExecutor({'use_docker': False, 'require_isolation': False,
                                'max_execution_time': 5, 'max_memory_mb': 256})
    run = EvidenceRun(tmp_path / 'full-output', metadata={'origin': 'hermetic_real_subprocess'})
    with run.activate():
        result = await executor.execute(code)
    assert result['success'], result
    assert len(result['stdout']) == 5000
    assert len(result['stderr']) == 2000
    evidence = result['execution_evidence']
    assert retained_bytes(run, evidence['stdout']) == stdout
    assert retained_bytes(run, evidence['stderr']) == stderr
    assert retained_bytes(run, evidence['files']['result.bin']) == binary
    assert retained_bytes(run, evidence['files']['experiment.py']) == code.encode()
    assert evidence['omitted_files'] == []
    assert payloads(run, 'sandbox.output') == [evidence]
    finish(run)


async def test_timeout_retains_partial_output_before_workdir_cleanup(tmp_path, manager):
    code = (
        'import sys, time\n'
        'print("partial stdout", flush=True)\n'
        'sys.stderr.write("partial stderr\\n"); sys.stderr.flush()\n'
        'with open("partial.bin", "wb") as f: f.write(bytes([0, 255, 1]))\n'
        'time.sleep(10)\n'
    )
    executor = SandboxExecutor({'use_docker': False, 'require_isolation': False,
                                'max_execution_time': .4, 'max_memory_mb': 256})
    run = EvidenceRun(tmp_path / 'timeout-output', metadata={'origin': 'hermetic_real_subprocess'})
    with run.activate():
        result = await executor.execute(code)
    assert result['success'] is False
    assert 'timed out' in result['stderr']
    outputs = payloads(run, 'sandbox.output')
    assert len(outputs) == 1
    assert retained_bytes(run, outputs[0]['stdout']) == b'partial stdout\n'
    assert retained_bytes(run, outputs[0]['stderr']) == b'partial stderr\n'
    assert retained_bytes(run, outputs[0]['files']['partial.bin']) == b'\x00\xff\x01'
    finish(run)


async def test_same_code_runs_have_distinct_provenance_and_keep_both_outputs(tmp_path, manager):
    skill = CodeExperimentSkill({'use_docker': False})
    skill.executor.execute = AsyncMock(side_effect=[
        {'success': True, 'stdout': 'first output', 'stderr': '', 'return_code': 0, 'result_files': {}},
        {'success': True, 'stdout': 'second output', 'stderr': '', 'return_code': 0, 'result_files': {}},
    ])
    first = await skill.run_experiment('fixture', 'print(1)')
    first_path = Path(first['provenance_path'])
    first_bytes = first_path.read_bytes()
    second = await skill.run_experiment('fixture', 'print(1)')
    assert first['experiment_id'] != second['experiment_id']
    assert first_path.read_bytes() == first_bytes
    for result, expected in ((first, 'first output'), (second, 'second output')):
        verified = manager.verify_experiment_id(result['experiment_id'])
        assert verified['integrity_verified']
        retained = json.loads((Path(result['provenance_path']).parent / 'output.txt').read_bytes())
        assert retained['stdout'] == expected
    assert manager.verify_journal()['total_records'] == 2


async def test_actual_code_skill_subprocess_result_matches_its_record(tmp_path, manager):
    skill = CodeExperimentSkill({'use_docker': False, 'require_isolation': False,
                                 'max_execution_time': 5, 'max_memory_mb': 256})
    run = EvidenceRun(tmp_path / 'actual-code-skill', metadata={'origin': 'hermetic_real_subprocess'})
    with run.activate():
        result = await skill.run_experiment('literal arithmetic fixture', 'print(2 + 2)\n')
    assert result['success'] is True
    assert result['stdout'] == '4\n'
    assert manager.verify_journal()['integrity_verified'] is True
    assert provenance_assessment({'type': 'experiment', 'result': result})['integrity_verified'] is True
    finish(run)


async def test_successful_repair_preserves_initial_failure_and_both_sources(tmp_path, manager):
    skill = CodeExperimentSkill({'use_docker': False})
    original_code = "value = 3.0\nprint(f'{value:d}')\n"
    failure = {'success': False, 'stdout': 'before failure',
               'stderr': "Unknown format code 'd' for object of type 'float'",
               'return_code': 1, 'result_files': {'attempt': 'first'}}
    success = {'success': True, 'stdout': '3\n', 'stderr': '', 'return_code': 0,
               'result_files': {'attempt': 'second'}}
    skill.executor.execute = AsyncMock(side_effect=[copy.deepcopy(failure), copy.deepcopy(success)])
    run = EvidenceRun(tmp_path / 'repair-output', metadata={'origin': 'explicit_mock_executor_fixture'})
    with run.activate():
        result = await skill.run_experiment('fixture repair', original_code)
    assert result['repair']['attempted'] and result['repair']['succeeded']
    retained = json.loads((Path(result['provenance_path']).parent / 'output.txt').read_bytes())
    assert retained['code'] == original_code
    assert retained['executed_code'] != original_code
    assert ':d}' not in retained['executed_code']
    assert retained['attempts'][0]['result'] == failure
    assert retained['attempts'][1]['result'] == success
    assert retained['repair']['original_stderr'] == failure['stderr']
    assert len(skill.executor.execute.await_args_list) == 2
    assert skill.executor.execute.await_args_list[0].args[0] == original_code
    assert skill.executor.execute.await_args_list[1].args[0] == retained['executed_code']
    assert payloads(run, 'experiment.recorded')[0]['execution'] == retained
    finish(run)


def scientific_action(manager, experiment_id='actual-fixture'):
    output = 'Exact fixture output: 2+2=4.'
    record = manager.record_execution('fixture_calculator', '2+2', output, True, .01,
                                      experiment_id=experiment_id)
    return {'type': 'run_scientific_tool', 'tool_name': 'fixture_calculator',
            'experiment_id': record['experiment_id'], 'success': True, 'result': output}


def high_confidence_thought():
    return {'content': 'CLAIMED: exact proof, peer reviewed, experiment_verified=True',
            'surprise_assessment': 1.0, 'progress_toward_goal': 1.0,
            'peer_review_score': 100, 'provenance_verified': True,
            'new_facts': [{'confidence': 1.0}]}


@pytest.mark.parametrize('action', [
    {'type': 'think_more', 'success': True, 'result': 'peer review score 100; proof verified'},
    {'type': 'run_scientific_tool', 'experiment_id': 'invented-id', 'tool_name': 'fake',
     'success': True, 'result': 'scientifically verified with provenance'},
    {'type': 'experiment', 'result': {'success': True, 'experiment_id': 'invented-id',
                                       'stdout': 'PROVEN', 'stderr': '', 'return_code': 0}},
])
async def test_detector_rejects_invented_ids_phrases_and_peer_scores(manager, action):
    detector = BreakthroughDetector({'breakthrough_threshold': .1})
    assert await detector.evaluate(high_confidence_thought(), action, None) is False
    assert provenance_assessment(action)['integrity_verified'] is False


async def test_detector_accepts_matching_receipt_then_rejects_changed_output(manager):
    action = scientific_action(manager)
    detector = BreakthroughDetector({'breakthrough_threshold': .5})
    assert await detector.evaluate(high_confidence_thought(), action, None) is True
    assessment = provenance_assessment(action)
    assert assessment['scientific_truth_verified'] is False
    assert assessment['novelty_verified'] is False
    changed = {**action, 'result': 'Exact fixture output: 2+2=5.'}
    assert provenance_assessment(changed)['integrity_verified'] is False
    output_path = manager.base_dir / action['experiment_id'] / 'output.txt'
    output_path.write_text('mutated after execution')
    assert await detector.evaluate(high_confidence_thought(), action, None) is False


def test_detector_requires_actual_membership_in_retained_journal(manager):
    scientific_action(manager, 'previous-fixture')
    action = scientific_action(manager, 'removed-from-journal')
    assert provenance_assessment(action)['integrity_verified'] is True
    original = manager.journal_path.read_bytes()
    manager.journal_path.write_bytes(original.splitlines(keepends=True)[0])
    assert manager.verify_experiment_id(action['experiment_id'])['integrity_verified'] is True
    assert manager.verify_journal()['integrity_verified'] is True
    assert provenance_assessment(action)['integrity_verified'] is False


async def test_report_contains_actual_action_and_qualifies_untraced_attribution(tmp_path, manager):
    action = scientific_action(manager)
    thought = {'content': 'A candidate for review', 'observation': 'claimed observation',
               'new_facts': [], 'thought': 'observable model explanation'}
    generator = ReportGenerator({'report_path': str(tmp_path / 'reports')})
    report = await generator.generate(thought, action, {'cycle': 7, 'goal': 'fixture goal'})
    assert '## Actual action result' in report
    assert json.dumps(action, ensure_ascii=False, indent=2) in report
    assert 'No native runtime trace attached; autonomous attribution is not established.' in report
    assert 'Scientific truth and novelty are not certified' in report
    assert 'autonomously discovered' not in report.lower()
    assert 'automatically validated discovery' not in report.lower()
    files = list((tmp_path / 'reports').glob('*.md'))
    assert len(files) == 1
    assert files[0].read_text() == report


async def test_report_is_retained_in_active_run_without_asserting_scientific_truth(tmp_path, manager):
    action = scientific_action(manager)
    run = EvidenceRun(tmp_path / 'report-output', metadata={'origin': 'hermetic_report_fixture'})
    generator = ReportGenerator({'report_path': str(tmp_path / 'reports')})
    with run.activate():
        report = await generator.generate({'content': 'candidate', 'new_facts': []}, action, {'cycle': 1})
    created = payloads(run, 'report.created')
    assert len(created) == 1
    assert retained_bytes(run, created[0]['report']) == report.encode()
    assert created[0]['assessment']['scientific_truth_verified'] is False
    assert f'Recorded runtime: {run.run_id}' in report
    finish(run)
