"""One real Heartbeat._act integration case with the worker response doubled."""
import hashlib
import json
from pathlib import Path
import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import core.atlas_tools as atlas_module
from core.atlas_tools import AtlasTools
from core.heartbeat import Heartbeat
from core.execution_evidence import EvidenceRun, evidence_span, record_bytes, verify_run

HERE=Path(__file__).resolve().parent


async def test_real_act_propagates_service_json_failure_and_retains_receipt(monkeypatch, tmp_path):
    from core.provenance import ProvenanceManager
    manager = ProvenanceManager(tmp_path/'experiments')
    monkeypatch.setattr('core.provenance.get_provenance_manager', lambda: manager)
    def blocked(*args,**kwargs):raise AssertionError('No network in Heartbeat classification bridge')
    monkeypatch.setattr(socket,'getaddrinfo',blocked)
    monkeypatch.setattr(socket.socket,'connect',blocked)
    monkeypatch.setattr(atlas_module,'_evaluate_atlas_misuse_or_fail_closed',lambda **kwargs:{'allowed':True})
    monkeypatch.setattr(atlas_module,'_evaluate_safety_or_fail_closed',lambda **kwargs:{'allowed':True})
    raw=json.dumps({'success':False,'error':'Explicit synthetic upstream failure','service':'PlasmaPhysicsService'}).encode()
    error=raw.decode()
    atlas=AtlasTools.__new__(AtlasTools)
    atlas.available=True;atlas._req_id=0;atlas._worker=None;atlas._worker_ready=False
    atlas._ensure_worker=AsyncMock()
    atlas._send_request=AsyncMock(return_value={'result':error})
    dependencies=dict.fromkeys(('world_model','goal_stack','curiosity','reflection','reasoning','workspace',
        'episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor','time_sensor',
        'breakthrough_detector','report_generator'))
    world=SimpleNamespace(update_with_observations=AsyncMock())
    episodic=SimpleNamespace(record=AsyncMock())
    dependencies.update(world_model=world,episodic_memory=episodic)
    hb=Heartbeat(config={'base_interval_seconds':0,'allowed_actions':['run_scientific_tool'],
        'allowed_scientific_tools':['service_plasmaphysicsservice'],'require_tool_certificate':False},**dependencies)
    hb._atlas_tools=atlas
    request='{"operation":"calculate_parameters","temperature":1000000,"density":100000000000000000000,"magnetic_field":1.0}'
    thought={'action_type':'run_scientific_tool','tool_name':'service_plasmaphysicsservice',
             'tool_input':request,'domain':'physics','content':'Explicit synthetic classification bridge'}
    run=EvidenceRun(tmp_path/'qa-heartbeat',metadata={'fixture':True,'native_amy':False,'model_calls':0,
        'real_service_calls':0,'worker_response_doubled':True,'atlas_preflight_guards_doubled':True,
        'attribution':'Codex real _act/Atlas wrapper integration with production classifier'},
        source_paths=[Path(__file__),Path(atlas_module.__file__),Path(atlas_module.__file__).with_name('heartbeat.py')])
    with run.activate(),evidence_span('fixture.cycle',{'raw_output_bytes':record_bytes('service-output',raw)},actor='codex.fixture'):
        with evidence_span('heartbeat.act',{'thought':thought}) as span:
            result=await hb._act(thought)
            span.result(result)
    assert result['success'] is False and result['error']=='unusable_tool_output',result
    assert result['assessment']['usable'] is False and result['assessment']['evidence_level']=='none'
    assert 'service reported success:false' in result['assessment']['markers']
    assert result['result'].encode()==raw
    assert result['assessment']['certificate_verified'] is False
    assert result['assessment']['scientific_truth_verified'] is False
    identifier = result['experiment_id']
    assert hb._tool_results_history[-1]['success'] is False
    assert hb._experiment_receipts[identifier]['execution_success'] is False
    provenance = json.loads((manager.base_dir/identifier/'provenance.json').read_text())
    assert provenance['tool']['success'] is False
    assert (manager.base_dir/identifier/'output.txt').read_bytes() == raw
    episodic.record.assert_awaited_once();world.update_with_observations.assert_not_awaited()
    atlas._send_request.assert_awaited_once()
    assert atlas._send_request.call_args.args[0]['tool_input']==request
    seal=run.seal();checked=verify_run(run.path,expected_root=seal['root_sha256'])
    assert checked['integrity_verified'],checked
    rows=[]
    for line in run.events_path.read_bytes().splitlines():
        e=json.loads(line);rows.append((e,json.loads((run.path/e['payload']['path']).read_bytes())))
    def only(kind):
        records=[row for row in rows if row[0]['kind']==kind];assert len(records)==1;return records[0]
    act=only('heartbeat.act.begin')[0]
    tool=only('atlas.scientific_tool.begin')[0]
    assessment_event,assessment=only('atlas.tool_assessment')
    assert tool['parent_id']==act['span_id']==assessment_event['parent_id']
    assert only('atlas.scientific_tool.end')[1]['output'].encode()==raw
    assert only('heartbeat.act.end')[1]['output']==result
    assert assessment['assessment']==result['assessment']
    assert (run.path/'blobs'/f'{hashlib.sha256(raw).hexdigest()}.bin').read_bytes()==raw
    (run.path/'review.json').write_text(json.dumps({'root':seal['root_sha256'],'integrity':checked,
        'result':result,'raw_output_sha256':hashlib.sha256(raw).hexdigest(),
        'real_heartbeat_act_used':True,'real_atlas_evidence_wrapper_used':True,'worker_response_doubled':True,
        'error_reaches_outer_success_false':True,'success_provenance_or_memory_created':False},indent=2)+'\n')


@pytest.mark.parametrize('output,usable,level', [
    ('{"success":false,"error":"upstream failure"}', False, 'none'),
    ('{"success":true,"error_estimate":0.02,"result":[1,2,3]}', True, 'operational_only'),
    ('Completed four samples; estimated residual is 0.02.', True, 'operational_only'),
])
def test_explicit_service_status_preserves_operational_boundaries(output, usable, level):
    result = atlas_module.assess_tool_output(output, 'service_plasmaphysicsservice')
    assert result['usable'] is usable and result['evidence_level'] == level
    assert result['preview'] == output
    assert result['certificate_verified'] is False
    assert result['scientific_truth_verified'] is False
