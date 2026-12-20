"""Post-promotion regressions: real production imports, synthetic inputs/provider.

Prepared only: do not run against the pre-promotion production tree. These six
cases make no scientific producer/verifier or external provider calls. SSH rows
are explicit schema fixtures, not authenticated certificates or native results.
"""
import copy
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from cognition.goal_stack import GoalStack
from cognition.reasoning import ReasoningEngine
from cognition.reflection import ReflectionModule
import cognition.reasoning as reasoning_module
from core.execution_evidence import EvidenceRun, canonical, evidence_span, verify_run
from core.heartbeat import Heartbeat
import core.ollama_client as cloud

VALID = {'diagnosis':'Synthetic complete response', 'insights':[], 'new_subgoals':[], 'knowledge_gaps':[]}


@pytest.fixture(autouse=True)
def offline_provider(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError('Post-promotion QA forbids external network/DNS')
    monkeypatch.setattr(socket, 'getaddrinfo', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)
    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(cloud, '_load_env', lambda: None)
    monkeypatch.setattr(cloud, 'get_ollama_cloud_api_keys', lambda: ['EXPLICIT-SYNTHETIC-NO-REAL-KEY'])


def finish(run):
    seal = run.seal()
    checked = verify_run(run.path, expected_root=seal['root_sha256'])
    assert checked['integrity_verified'], checked
    assert checked['scientific_truth_verified'] is False
    rows = []
    for line in run.events_path.read_bytes().splitlines():
        event = json.loads(line)
        body = (run.path/event['payload']['path']).read_bytes()
        assert hashlib.sha256(body).hexdigest() == event['payload']['sha256']
        rows.append((event, json.loads(body)))
    return rows


def only(rows, kind):
    values = [(event, payload) for event, payload in rows if event['kind'] == kind]
    assert len(values) == 1, (kind, len(values))
    return values[0]


async def reflection_case(tmp_path, *, response, config, memories=None):
    memories = memories or [{'event_type':'cognitive_cycle', 'content':'Synthetic observation', 'metadata':{}}]
    semantic = SimpleNamespace(add_claim=AsyncMock(return_value={'fixture':True, 'interpretation_verified':False}))
    reflection = ReflectionModule(SimpleNamespace(get_recent=AsyncMock(return_value=memories)), semantic)
    calls = []
    async def chat(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        with evidence_span('fixture.response', {'request_arguments':kwargs}, actor='codex.fixture') as span:
            span.result({'synthetic_response':response})
        return copy.deepcopy(response)
    reflection.reasoning_engine = SimpleNamespace(config=config, client=SimpleNamespace(chat=chat),
        reasoner_model='SYNTHETIC-NO-PROVIDER', reasoner_ctx=4096, reasoner_think=True)
    world = SimpleNamespace(prune_low_confidence=AsyncMock())
    goals = SimpleNamespace(mission_id=None, goals={}, push_subgoal=AsyncMock())
    run = EvidenceRun(tmp_path/'reflection', metadata={'fixture':True, 'native_amy':False,
        'model_calls':0, 'scientific_calls':0, 'attribution':'Codex production-import regression'},
        source_paths=[Path(__file__), Path(reasoning_module.__file__).with_name('reflection.py')])
    with run.activate(), evidence_span('heartbeat.reflect', {'fixture':True}, actor='codex.fixture') as span:
        returned = await reflection.reflect(world, goals)
        span.result(returned)
    assert returned is None
    rows = finish(run)
    parent = only(rows, 'heartbeat.reflect.begin')[0]
    extract = only(rows, 'reflection.pattern_extraction.begin')[0]
    response_event = only(rows, 'fixture.response.begin')[0]
    assert extract['parent_id'] == parent['span_id']
    assert response_event['parent_id'] == extract['span_id']
    assert only(rows, 'reflection.completed')[1]['interpretation_verified'] is False
    return rows, calls, semantic


@pytest.mark.parametrize('channel', ['content', 'thinking'])
async def test_promoted_reflection_rejects_length_before_extraction(tmp_path, monkeypatch, channel):
    offered = {**VALID, 'new_subgoals':['This unfinished plan must never be used']}
    response = {'done':True, 'done_reason':'length',
                'message':{'content':'', 'thinking':'', channel:json.dumps(offered)}}
    extractor = Mock(side_effect=AssertionError('Incomplete response reached extractor'))
    cleaner = Mock(side_effect=AssertionError('Incomplete response reached JSON repair'))
    monkeypatch.setattr(reasoning_module, '_extract_content', extractor)
    monkeypatch.setattr(reasoning_module, '_clean_json', cleaner)
    rows, calls, semantic = await reflection_case(tmp_path, response=response, config={})
    extractor.assert_not_called(); cleaner.assert_not_called()
    assert len(calls) == 1 and calls[0]['max_tokens'] == 2048
    rejected = only(rows, 'reflection.completion_rejected')[1]
    assert rejected['content_extraction_attempted'] is False and rejected['json_parse_attempted'] is False
    assert not any(e['kind'] in {'reflection.parse_attempt', 'reflection.parsed_response'} for e,_ in rows)
    outcome = only(rows, 'reflection.pattern_extraction.end')[1]['output']
    assert outcome['mode'] == 'heuristic' and outcome['reason'] == 'incomplete_model_response'
    assert outcome['patterns']['new_subgoals'] == []
    assert only(rows, 'reflection.completed')[1]['subgoal_push_calls'] == 0
    semantic.add_claim.assert_not_called()


async def test_promoted_reflection_parse_fallback_records_results_and_default(tmp_path):
    response = {'done':True, 'done_reason':'stop', 'message':{'content':'not JSON'}}
    rows, calls, semantic = await reflection_case(tmp_path, response=response,
        config={'reasoner':{'max_tokens':9999}},
        memories=[{'event_type':'error', 'content':'Explicit synthetic local error', 'metadata':{}}])
    assert len(calls) == 1 and calls[0]['max_tokens'] == 2048
    assert only(rows, 'reflection.request_budget')[1] == {'requested_max_tokens':2048, 'source':'default', 'think':True}
    assert only(rows, 'reflection.parse_failed')[1]['phase'] == 'json_parse'
    extraction = only(rows, 'reflection.pattern_extraction.begin')[0]
    fallback = only(rows, 'reflection.heuristic_fallback.begin')[0]
    returned_event, returned_payload = only(rows, 'reflection.patterns_returned')
    assert fallback['parent_id'] == extraction['span_id']
    assert returned_event['parent_id'] == fallback['span_id']
    assert returned_payload['mode'] == 'heuristic' and returned_payload['interpretation_verified'] is False
    patterns = returned_payload['patterns']
    assert patterns['insights'][0]['topic'] == 'system_health'
    assert only(rows, 'reflection.heuristic_fallback.end')[1]['output']['patterns'] == patterns
    assert only(rows, 'reflection.pattern_extraction.end')[1]['output']['patterns'] == patterns
    assert only(rows, 'reflection.completed')[1]['patterns'] == patterns
    semantic.add_claim.assert_awaited_once()


async def test_promoted_reflection_complete_json_uses_consumer_override(tmp_path):
    response = {'done':True, 'done_reason':'stop', 'message':{'content':json.dumps(VALID), 'thinking':'Not the final response'}}
    rows, calls, semantic = await reflection_case(tmp_path, response=response,
        config={'reflection':{'max_tokens':731}, 'reasoner':{'max_tokens':9999}})
    assert len(calls) == 1 and calls[0]['max_tokens'] == 731
    assert only(rows, 'reflection.request_budget')[1] == {'requested_max_tokens':731, 'source':'configured', 'think':True}
    parsed_event, parsed = only(rows, 'reflection.parsed_response')
    assert parsed['patterns'] == VALID and parsed['selected_channel'] == 'content'
    assert parsed['interpretation_verified'] is False
    assert parsed_event['parent_id'] == only(rows, 'reflection.pattern_extraction.begin')[0]['span_id']
    assert only(rows, 'reflection.pattern_extraction.end')[1]['output'] == {'mode':'llm', 'patterns':VALID}
    assert only(rows, 'reflection.completed')[1]['patterns'] == VALID
    assert not any(e['kind'] in {'reflection.fallback', 'reflection.completion_rejected'} for e,_ in rows)
    semantic.add_claim.assert_not_called()


@pytest.mark.parametrize('value,label', [(float('nan'), 'NaN'),
                                       (float('inf'), 'Infinity'),
                                       (float('-inf'), '-Infinity')])
async def test_nonfinite_pattern_evidence_preserves_value_and_claim_boundary(tmp_path, value, label):
    offered = {**VALID, 'insights': [{'topic': 'fixture', 'content': 'Unverified claim',
                                    'confidence': value, 'experiment_ids': []}]}
    response = {'done': True, 'done_reason': 'stop',
                'message': {'content': json.dumps(offered)}}
    original_text = response['message']['content']
    rows, calls, semantic = await reflection_case(tmp_path, response=response, config={})
    assert response['message']['content'] == original_text
    semantic.add_claim.assert_awaited_once()
    assert semantic.add_claim.call_args.kwargs['model_confidence'] is None
    for kind in ('reflection.parsed_response', 'reflection.patterns_returned', 'reflection.completed'):
        payload = only(rows, kind)[1]
        assert payload['patterns']['insights'][0]['confidence'] is None
        assert payload['nonfinite_pattern_values'] == [
            {'path': ['insights', 0, 'confidence'], 'value': label}]
        assert payload['patterns_encoding'] == 'nonfinite_to_null_with_paths_v1'
        assert payload['interpretation_verified'] is False
    outcome = only(rows, 'reflection.pattern_extraction.end')[1]['output']
    assert outcome['mode'] == 'llm'
    assert outcome['nonfinite_pattern_values'][0]['value'] == label


def synthetic_index():
    # Deliberately synthetic checked-row preconditions. No scientific producer
    # or verifier is called, and the row labels do not prove their own validity.
    from core.ssh_receipt_projection import GAP_DEFINITION, SCOPE
    hops = ['1','2','1']
    hopping_pairs = [[hex(Fraction(x).numerator), hex(Fraction(x).denominator)] for x in hops]
    raw_hash = hashlib.sha256(b'explicit synthetic receipt bytes').hexdigest()
    summary = {'site_count':4, 'hoppings_rational':hops,
        'hoppings_sha256':hashlib.sha256(canonical(hopping_pairs)).hexdigest(),
        'raw_output_sha256':raw_hash, 'certificate_sha256':raw_hash,
        'gap_squared_lower':['0x2','0x3'], 'gap_squared_upper':['0x3','0x4'],
        'encoding':'hex_numerator_denominator_pairs', 'bounds_kind':'exact_rational_squared_gap',
        'scope':SCOPE, 'gap_definition':GAP_DEFINITION, 'gap_squared_units':'input_hopping_units_squared'}
    row = {'experiment_id':'z-old', 'tool_name':'ssh_gap_certificate',
        'raw_output_sha256':raw_hash, 'certificate_verified':True, 'interpretation_verified':False,
        'verified_summary':summary}
    recent = copy.deepcopy(row);recent['experiment_id'] = 'a-new'
    return {'z-old':row,
            'm-middle':{'experiment_id':'m-middle', 'tool_name':'other',
                        'raw_output_sha256':'0'*64, 'certificate_verified':False, 'interpretation_verified':False},
            'a-new':recent}


@pytest.mark.parametrize('enabled', [True, False], ids=['opt-in-wire', 'gate-false'])
async def test_promoted_ssh_think_keeps_order_and_exact_request_binding(tmp_path, enabled):
    dependencies = dict.fromkeys(('world_model','goal_stack','curiosity','reflection','reasoning','workspace',
        'episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor',
        'time_sensor','breakthrough_detector','report_generator'))
    hb = Heartbeat(config={'base_interval_seconds':0, 'experiment_receipt_projection':'ssh_outward_decimal_v1'}, **dependencies)
    hb.goal_stack = GoalStack({})
    hb.ctx.current_goal = 'Explicit synthetic regression; no research or scientific action.'
    hb._experiment_receipts = synthetic_index()
    before = copy.deepcopy(hb._experiment_receipts)
    config = {'reasoner':{'model':'SYNTHETIC-NO-PROVIDER','max_tokens':512,'num_ctx':4096,'think':False},
        'fast':{'model':'SYNTHETIC-NO-PROVIDER'}, 'base_url':'https://offline.invalid/api',
        'experiment_receipt_context':enabled, 'tool_observation_mode':'certified_summary','total_timeout':2}
    engine = ReasoningEngine(config);hb.reasoning = engine
    captured = []
    def handler(request):
        assert request.url.host == 'offline.invalid'
        captured.append(request.content)
        return httpx.Response(200, request=request, json={'done':True,'done_reason':'stop',
            'message':{'role':'assistant','content':json.dumps({'action_type':'think_more',
            'content':'Explicit synthetic response','new_facts':[]})}})
    if engine.client._http is not None:
        await engine.client._http.aclose()
    engine.client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    run = EvidenceRun(tmp_path/'wire', metadata={'fixture':True,'native_amy':False,'model_calls':0,
        'scientific_calls':0,'mock_http_exchanges':1,'attribution':'Codex production-import regression'},
        source_paths=[Path(__file__), Path(reasoning_module.__file__), Path(cloud.__file__),
                      Path(cloud.__file__).with_name('heartbeat.py'), Path(cloud.__file__).with_name('ssh_receipt_projection.py')])
    try:
        with run.activate(), evidence_span('heartbeat.think', {'fixture':True}, actor='codex.fixture') as span:
            thought = await hb._think({})
            span.result(thought)
    finally:
        await engine.close()
    rows = finish(run)
    assert len(captured) == 1 and hb._experiment_receipts == before
    event, payload = only(rows, 'memory.receipt_context_projected')
    assert payload['original_index_encoding'] == 'ordered_key_value_pairs'
    assert payload['prompt_index_enabled'] is enabled and payload['interpretation_verified'] is False
    original = json.loads((run.path/payload['original_index']['path']).read_bytes())
    view = json.loads((run.path/payload['projected_context']['path']).read_bytes())
    assert original == [[key,value] for key,value in before.items()]
    assert [r['experiment_id'] for r in view['visible_receipts']] == ['z-old','m-middle','a-new']
    assert view['visible_receipts'][1] == before['m-middle']
    for projected in (view['visible_receipts'][0], view['visible_receipts'][2]):
        summary = projected['verified_summary']
        lo, hi = map(Fraction, summary['gap_squared_enclosure'])
        assert lo <= Fraction(2,3) <= Fraction(3,4) <= hi
        assert summary['hoppings_rational'] == ['1','2','1']
        assert projected['raw_output_sha256'] == before[projected['experiment_id']]['raw_output_sha256']
    definition, = view['projection_definitions'].values()
    assert definition['rounding'] == 'outward_enclosure' and definition['physical_truth_verified'] is False
    assert len(json.dumps(view, ensure_ascii=False, allow_nan=False)) <= 48000
    decision, d = only(rows, 'reasoning.decision.begin')
    assert event['parent_id'] == decision['parent_id'] == only(rows, 'heartbeat.think.begin')[0]['span_id']
    assert d['input']['context']['experiment_receipt_index'] == view
    transport, _ = only(rows, 'llm.transport.begin')
    assert transport['parent_id'] == decision['span_id']
    receipt = only(rows, 'llm.transport.end')[1]['output']['receipt']
    sent = (run.path/receipt['request_body']['path']).read_bytes()
    assert sent == captured[0] and hashlib.sha256(sent).hexdigest() == receipt['request_body']['sha256']
    user = json.loads(sent)['messages'][1]['content']
    header = '## Experiment Receipt Index\n'
    if enabled:
        assert user.count(header) == 1
        block = user.split(header, 1)[1]
        wire_view = json.JSONDecoder().raw_decode(block[block.index('{'):])[0]
        assert wire_view == view
    else:
        assert header not in user
        assert not any(key in user for key in before)
