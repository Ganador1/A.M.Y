"""Actual Heartbeat action, classifier and disk provenance for rejected outputs."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cognition.reasoning import ReasoningEngine
from core.execution_evidence import EvidenceRun, evidence_span, verify_run
from core.experiment_context import compact_receipt, receipt_context
from core.heartbeat import Heartbeat
from core.provenance import ProvenanceManager


@pytest.mark.parametrize('raw,require_certificate', [
    ('Error: one exchange contract: bounded target required', False),
    ('{"success":false,"error":"synthetic upstream failure"}', False),
    ('Completed four samples with residual 0.02.', True),
])
async def test_rejected_return_has_failed_provenance_and_visible_receipt(tmp_path, monkeypatch, raw, require_certificate):
    manager = ProvenanceManager(tmp_path/'experiments')
    monkeypatch.setattr('core.provenance.get_provenance_manager', lambda: manager)
    dependencies = dict.fromkeys(('world_model','goal_stack','curiosity','reflection','reasoning','workspace',
        'episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor','time_sensor',
        'breakthrough_detector','report_generator'))
    world = SimpleNamespace(update_with_observations=AsyncMock())
    episodic = SimpleNamespace(record=AsyncMock())
    dependencies.update(world_model=world, episodic_memory=episodic)
    hb = Heartbeat(config={'base_interval_seconds':0, 'allowed_actions':['run_scientific_tool'],
        'allowed_scientific_tools':['test_tool'], 'require_tool_certificate':require_certificate}, **dependencies)
    hb._atlas_tools = SimpleNamespace(run_scientific_tool=AsyncMock(return_value=raw))
    thought = {'action_type':'run_scientific_tool','tool_name':'test_tool',
               'tool_input':'{"target":1}', 'domain':'mathematics'}
    run = EvidenceRun(tmp_path/'evidence', metadata={'fixture':True,'model_calls':0,'tool_response_doubled':True},
        source_paths=[Path(__file__),Path('core/heartbeat.py'),Path('core/experiment_context.py')])
    with run.activate(), evidence_span('heartbeat.act', {'thought':thought}) as span:
        result = await hb._act(thought)
        span.result(result)
    assert result['success'] is False and result['error'] == 'unusable_tool_output'
    assert result['result'] == raw and result['assessment']['usable'] is False
    identifier = result['experiment_id']
    record = json.loads((manager.base_dir/identifier/'provenance.json').read_text())
    assert record['tool']['success'] is False
    assert record['tool']['input'] == thought['tool_input']
    assert (manager.base_dir/identifier/'output.txt').read_text() == raw
    assert record['tool']['output_hash'] == hashlib.sha256(raw.encode()).hexdigest()
    history, = hb._tool_results_history
    assert history['experiment_id'] == identifier and history['success'] is False
    receipt = hb._experiment_receipts[identifier]
    assert receipt['execution_success'] is False and receipt['certificate_verified'] is False
    assert receipt['error'] == 'unusable_tool_output' and 'verified_summary' not in receipt
    assert receipt['operational_observation']['output']['text'] == raw
    assert receipt['raw_output_sha256'] == record['tool']['output_hash']
    episodic.record.assert_awaited_once()
    assert episodic.record.call_args.kwargs['metadata']['success'] is False
    world.update_with_observations.assert_not_awaited()
    engine = ReasoningEngine.__new__(ReasoningEngine)
    engine.config = {'tool_observation_mode':'certified_summary'}
    prompt = engine._build_reasoning_prompt({}, {'experiment_receipt_index':receipt_context(hb._experiment_receipts)}, None)[1]['content']
    assert identifier in prompt and '"execution_success": false' in prompt
    seal = run.seal()
    assert verify_run(run.path, expected_root=seal['root_sha256'])['integrity_verified']


@pytest.mark.parametrize('patch', [{'success':False}, {'assessment':{'usable':False}}])
def test_rejected_status_never_promotes_a_verified_summary(patch):
    row = {'experiment_id':'failed-1','tool_name':'test_tool','result':'retained output',
        'assessment':{'certificate_verified':True,'input_bound':True,'verified_summary':{'minimum':0}}}
    if 'assessment' in patch:
        row['assessment'].update(patch['assessment'])
    else:
        row.update(patch)
    receipt = compact_receipt(row)
    assert receipt['certificate_verified'] is False
    assert 'verified_summary' not in receipt


async def test_failed_history_is_not_forwarded_as_peer_review_fact():
    deps = dict.fromkeys(('world_model','goal_stack','curiosity','reflection','reasoning','workspace',
        'episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor','time_sensor',
        'breakthrough_detector','report_generator'))
    deps['world_model'] = SimpleNamespace(beliefs={})
    hb = Heartbeat(config={'base_interval_seconds':0}, **deps)
    hb._atlas_bridge = SimpleNamespace(available=True, run_research=AsyncMock(return_value={'success':False}))
    hb._tool_results_history.extend([
        {'experiment_id':'failure-1','tool_name':'test_tool','result':'Error: invalid input','success':False},
        {'experiment_id':'success-2','tool_name':'test_tool','result':'Operational observation','success':True},
    ])
    await hb._act_peer_review_paper({'content':'Review recorded observations','domain':'mathematics'})
    facts = hb._atlas_bridge.run_research.call_args.kwargs['knowledge_facts']
    assert [fact['experiment_id'] for fact in facts] == ['success-2']


async def test_raised_exception_has_failed_provenance_and_traceback(tmp_path, monkeypatch):
    raw = ''
    require_certificate = False
    manager = ProvenanceManager(tmp_path/'experiments')
    monkeypatch.setattr('core.provenance.get_provenance_manager', lambda: manager)
    dependencies = dict.fromkeys(('world_model','goal_stack','curiosity','reflection','reasoning','workspace',
        'episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor','time_sensor',
        'breakthrough_detector','report_generator'))
    world = SimpleNamespace(update_with_observations=AsyncMock())
    episodic = SimpleNamespace(record=AsyncMock())
    dependencies.update(world_model=world, episodic_memory=episodic)
    hb = Heartbeat(config={'base_interval_seconds':0, 'allowed_actions':['run_scientific_tool'],
        'allowed_scientific_tools':['test_tool'], 'require_tool_certificate':require_certificate}, **dependencies)
    hb._atlas_tools = SimpleNamespace(run_scientific_tool=AsyncMock(side_effect=AssertionError()))
    thought = {'action_type':'run_scientific_tool','tool_name':'test_tool',
               'tool_input':'{"target":1}', 'domain':'mathematics'}
    run = EvidenceRun(tmp_path/'evidence', metadata={'fixture':True,'model_calls':0,'tool_response_doubled':True},
        source_paths=[Path(__file__),Path('core/heartbeat.py'),Path('core/experiment_context.py')])
    with run.activate(), evidence_span('heartbeat.act', {'thought':thought}) as span:
        result = await hb._act(thought)
        span.result(result)
    assert result['success'] is False and result['error'] == 'unusable_tool_output'
    raw = result['result']
    assert result['exception']['type'] == 'AssertionError'
    assert result['exception']['message'] == ''
    assert 'Traceback' in result['exception']['traceback']
    assert result['assessment']['usable'] is False
    identifier = result['experiment_id']
    record = json.loads((manager.base_dir/identifier/'provenance.json').read_text())
    assert record['tool']['success'] is False
    assert record['tool']['input'] == thought['tool_input']
    assert (manager.base_dir/identifier/'output.txt').read_text() == raw
    assert record['tool']['output_hash'] == hashlib.sha256(raw.encode()).hexdigest()
    history, = hb._tool_results_history
    assert history['experiment_id'] == identifier and history['success'] is False
    receipt = hb._experiment_receipts[identifier]
    assert receipt['execution_success'] is False and receipt['certificate_verified'] is False
    assert receipt['error'] == 'unusable_tool_output' and 'verified_summary' not in receipt
    assert receipt['operational_observation']['output']['text'] == raw
    assert receipt['raw_output_sha256'] == record['tool']['output_hash']
    episodic.record.assert_awaited_once()
    assert episodic.record.call_args.kwargs['metadata']['success'] is False
    world.update_with_observations.assert_not_awaited()
    engine = ReasoningEngine.__new__(ReasoningEngine)
    engine.config = {'tool_observation_mode':'certified_summary'}
    prompt = engine._build_reasoning_prompt({}, {'experiment_receipt_index':receipt_context(hb._experiment_receipts)}, None)[1]['content']
    assert identifier in prompt and '"execution_success": false' in prompt
    seal = run.seal()
    assert verify_run(run.path, expected_root=seal['root_sha256'])['integrity_verified']


