"""Native lifecycle integration for portfolio operator cleanup, without inference.

A minimal empty laboratory fixture tests operational sealing, not model training
or scientific protocol completeness. No source verification is claimed here.
"""
import asyncio
import importlib.util
import json
import os
import time
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from test_goal_focus import reject_real_network

ROOT = Path(__file__).resolve().parents[1]
FULL_PYTHON = Path(os.environ.get('AMY_ML_TEST_PYTHON', ROOT / 'atlas/.venv/bin/python'))


def launcher():
    spec = importlib.util.spec_from_file_location('portfolio_runtime_fixture', ROOT / 'scripts/run/run_ml_architecture_study.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("deadline_offset", [None, 1800, 999999])
async def test_real_native_shutdown_binds_operator_partial_seal_before_native_seal(tmp_path, monkeypatch, deadline_offset):
    if not FULL_PYTHON.exists():
        pytest.skip('ML runtime required for real operator closure subprocess')
    import amy
    from core.execution_evidence import verify_run
    module = launcher()
    config = amy.load_config(str(ROOT / 'config.yaml'))
    config['heartbeat'].update(max_cycles=1, continuous_mission=False,
        max_cycles_before_reflection=10000, operating_contract=module.CONTRACT,
        require_session_synthesis_validation=True, base_interval_seconds=0,
        focused_interval_seconds=0, idle_interval_seconds=0, allowed_actions=['think_more'])
    for role in ('reasoner', 'fast'):
        config['llm'][role]['model'] = module.MODEL
    config['memory'].update(namespace_by_mission=True, mission_memory_root=str(tmp_path/'memory'))
    config['skills'].update(library_path=str(tmp_path/'skills'), use_embedding_recall=False)
    config['research'].update(sources=[])
    config['communication'].update(method='file', report_path=str(tmp_path/'reports'))
    config['evidence'] = {'enabled': True, 'root': str(tmp_path/'runs')}
    module.write(tmp_path/'effective_config.json', config)
    monkeypatch.setattr(module, 'verify_sources', lambda directory: 1394)
    monkeypatch.setattr('core.ollama_client._load_env', lambda: None)
    monkeypatch.setenv('OLLAMA_CLOUD_API_KEY', 'hermetic-fixture-not-a-real-key')
    monkeypatch.setenv('AMY_ATLAS_PYTHON', str(FULL_PYTHON))
    monkeypatch.delenv('AMY_ML_PROFILE_PATH', raising=False)
    monkeypatch.setenv('AMY_ML_LAB_ROOT', str(tmp_path/'lab'))
    monkeypatch.setenv('AMY_ML_DEADLINE_UNIX', 'fixture-removed-before-execute')
    monkeypatch.delenv('AMY_ML_DEADLINE_UNIX')
    requested_deadline = None if deadline_offset is None else time.time() + deadline_offset
    if requested_deadline is not None:
        monkeypatch.setenv('AMY_ML_DEADLINE_UNIX', str(requested_deadline))
    real_amy = amy.AMY

    def native_fixture(config):
        mind = real_amy(config)
        async def perceive():
            root = tmp_path/'lab'
            root.mkdir()
            module.write(root/'state.json', {'phase':'search', 'trials':[],
                'promotions':[], 'attempts':0, 'baselines':[], 'seed_graph':None,
                'control':{'trials':[], 'promotions':[]}})
            return []
        mind.heartbeat._perceive = perceive
        mind.heartbeat._think = AsyncMock(return_value={
            'action_type':'think_more', 'content':'Fixture unfinished controls', 'new_facts':[]})
        mind.heartbeat._check_breakthrough = AsyncMock(return_value=None)
        mind.reflection.consolidate_before_shutdown = AsyncMock()
        return mind

    monkeypatch.setattr(amy, 'AMY', native_fixture)
    # Exercise monitor reentry while cleanup is awaiting its local subprocess.
    real_wait_for = asyncio.wait_for
    async def frequent_monitor(awaitable, timeout):
        return await real_wait_for(awaitable, timeout=.01 if timeout == 5 else timeout)
    monkeypatch.setattr(module.asyncio, 'wait_for', frequent_monitor)
    before_execute = time.time()
    exit_code = await module.execute(tmp_path)
    result = json.loads((tmp_path/'result.json').read_text())
    assert exit_code == 1  # Honest incomplete scientific outcome.
    assert result['failure'] is None
    assert result['deadline_unix'] <= before_execute + module.DURATION_SECONDS + 2
    if deadline_offset == 1800:
        assert result['deadline_unix'] == requested_deadline
    assert result['stop_reason'] == 'operator_max_cycles'
    assert result['lab_terminal_incomplete'] is True
    assert not result['lab_finalized']
    evidence = Path(result['evidence_path'])
    assert verify_run(evidence)['integrity_verified'] is True
    events = [json.loads(line) for line in (evidence/'events.jsonl').read_text().splitlines()]
    receipt_event, = [e for e in events if e['kind'] == 'operator.laboratory_incomplete_receipt']
    receipt = json.loads((evidence/receipt_event['payload']['path']).read_text())
    assert receipt_event['actor'] == 'operator.runtime'
    assert receipt['partial_seal_sha256'] == module.sha(tmp_path/'lab/partial-seal.json')
    assert receipt['terminal_receipt_sha256'] == module.sha(tmp_path/'lab/terminal.json')
    assert receipt['quantitative_summary']['test_accuracy'] is None
    closure = json.loads((tmp_path/'lab/operator-closure.json').read_text())
    assert closure['issuer'] == 'operator.runtime'
    assert receipt_event['sequence'] < next(e['sequence'] for e in events if e['kind'] == 'amy.lifecycle.end')


def test_profile_bytes_are_part_of_source_verification(tmp_path, monkeypatch):
    module = launcher()
    sources = tmp_path/'source'
    sources.mkdir()
    (sources/'fixture.py').write_text('# hermetic source\n')
    run = tmp_path/'run'
    run.mkdir()
    module.write(run/'portfolio-profile.json', {'topology':'fixed'})
    module.write(run/'source-manifest.json', {
        'files': {'fixture.py': module.sha(sources/'fixture.py')}, 'data_files': {}})
    module.write(run/'protocol.json', {
        'portfolio_profile_sha256': module.sha(run/'portfolio-profile.json')})
    monkeypatch.setattr(module, 'ROOT', sources)
    assert module.verify_sources(run) == 1
    module.write(run/'portfolio-profile.json', {'topology':'open'})
    with pytest.raises(ValueError, match='portfolio-profile.json'):
        module.verify_sources(run)


def test_portfolio_cycle_budget_and_contract_are_300():
    module = launcher()
    module.configure_portfolio({'literature_enabled':False, 'topology':'open',
                                'max_parameters':250000})
    assert module.MAX_CYCLES == 300
    assert module.MAX_TRANSPORT_ATTEMPTS == 360
    assert module.DURATION_SECONDS == 36000
    assert 'Maximum 300 cycles' in module.CONTRACT
    assert 'Maximum 200 cycles' not in module.CONTRACT
