"""Adversarial protocol gates and a real certificate-backed closure."""
import asyncio
import copy
import json
from types import SimpleNamespace

import pytest

from core.execution_evidence import EvidenceRun, verify_run
from experiments.typed_biology_native_20260909.adapter import decode, materialize, install, ledger
from experiments.typed_biology_native_20260909.bio_lab import TOOL, LaboratoryTools
from experiments.typed_biology_native_20260909.bio_validator import validate


def response(name=TOOL, args=None, **other):
    if args is None:
        args = {'case': 'base', 'parameters': {'p0': '1/4', 'wAA': '1', 'wAa': '2', 'waa': '1', 'generations': 3}, 'prediction': 'increase'}
    return {'done': True, 'done_reason': 'stop', 'message': {'tool_calls': [{'function': {'name': name, 'arguments': args}}]}, **other}


@pytest.mark.parametrize('bad', [
    response(done=False), response(done_reason='length'), response('undeclared'),
    {'message': {'content': '{"case":"base"}'}},
    {'message': {'tool_calls': response()['message']['tool_calls'] * 2}},
    response(args='{"case":"base","case":"scaled"}'),
    response('finish_session', {'reason': 'done', 'unresolved': [], 'next_steps': [], 'invented': 3}),
])
def test_rejects_nonexecutable_protocol(bad):
    with pytest.raises((ValueError, TypeError, KeyError)):
        decode(bad)


def test_premature_closure_is_still_rejected():
    thought = materialize('finish_session', {'reason': 'premature', 'unresolved': [], 'next_steps': []}, [])
    assert not validate(thought, [])['passed']


def test_real_cases_wrong_prediction_and_factual_closure(tmp_path):
    async def run():
        lab = LaboratoryTools(output_root=tmp_path/'studies'); history = []
        e = EvidenceRun(tmp_path/'evidence', metadata={'kind': 'local test, not a native model session'})
        with e.activate():
            for i, (case, p0, scale) in enumerate([('base', '1/4', 1), ('scaled', '1/4', 3), ('perturbed', '1/3', 1)]):
                req = {'case': case, 'parameters': {'p0': p0, 'wAA': str(scale), 'wAa': str(2*scale), 'waa': str(scale), 'generations': 3}, 'prediction': 'equal' if case == 'scaled' else 'increase'}
                name, args = decode(response(args=req))
                thought = materialize(name, args, history)
                details = thought['action_details']
                result = await lab.run_scientific_tool(**details)
                assert not result.startswith('Error:'), result
                history.append({'experiment_id': 'real-test-'+str(i), 'tool_name': TOOL, 'input': details['tool_input'], 'result': result})
            before = copy.deepcopy(history)
            final = materialize('finish_session', {'reason': 'finite comparison only', 'unresolved': ['no empirical validation'], 'next_steps': []}, history)
            assert history == before
            assert validate(final, history)['passed']
            assert final['assessment']['prediction_ledger'][1]['matched'] is False
            assert final['interpretation_verified'] is False
            assert len(final['assessment']['verified_analyses']) == 3
            bad = copy.deepcopy(final); bad['assessment']['verified_analyses'][0]['p_final'] = '1/2'
            assert not validate(bad, history)['passed']
            changed = copy.deepcopy(history); q = json.loads(changed[0]['input']); q['parameters']['p0'] = '1/3'; changed[0]['input'] = json.dumps(q)
            with pytest.raises(ValueError, match='binding'):
                ledger(changed)
        seal = e.seal()
        assert verify_run(e.path, expected_root=seal['root_sha256'])['integrity_verified']
    asyncio.run(run())


def test_rejected_response_never_executes_tool(monkeypatch):
    import experiments.typed_biology_native_20260909.adapter as adapter
    monkeypatch.setattr(adapter, 'get_primary_ollama_cloud_api_key', lambda: 'test-key')
    async def transport(**kwargs):
        return response(done_reason='length')
    reasoner = SimpleNamespace(client=SimpleNamespace(_do_request=transport), reasoner_model='glm-5.3')
    mind = SimpleNamespace(reasoning=reasoner, heartbeat=SimpleNamespace(_tool_results_history=[]))
    install(mind)
    thought = asyncio.run(reasoner.reason({}, {'cycle': 1}))
    assert thought['action_type'] == 'think_more'
    assert 'action_details' not in thought
