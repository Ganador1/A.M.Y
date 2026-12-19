"""Explicit fixture traces, never claimed as autonomous model executions."""
import json

import pytest

from core.execution_evidence import EvidenceRun, evidence_span
from scripts.verify.audit_native_autonomy import audit_run, markdown


def transport(run, done=True, fail=False):
    request = {'model': 'fixture-model', 'messages': []}
    with evidence_span('llm.transport', {'payload': request}) as span:
        if fail:
            raise RuntimeError('fixture transport failure')
        response = {'done': done, 'done_reason': 'stop' if done else 'length',
                    'message': {'content': '{}'}, 'prompt_eval_count': 10,
                    'eval_count': 2, 'total_duration': 123}
        span.result({'response': response, 'receipt': {'status_code': 200,
            'request_body': run.blob('request', json.dumps(request).encode()),
            'response_body': run.blob('response', json.dumps(response).encode())}})


def fixture_run(tmp_path):
    run = EvidenceRun(tmp_path/'fixture-run', metadata={'fixture': True, 'origin': 'hermetic_test'})
    with run.activate():
        for n in (1, 2):
            with evidence_span('heartbeat.cycle', {'cycle': n, 'goal': f'goal-{n}'}) as cycle:
                thought = {'action_type': 'run_scientific_tool', 'tool_name': 'fixture-tool',
                           'tool_input': 'same exact input', 'domain': 'fixture',
                           'assessment': {'claims': [{'statement': 'fixture claim', 'status': 'supported_within_model',
                                                     'experiment_ids': ['receipt-1', 'invented']}]}}
                with evidence_span('reasoning.decision', {}) as decision:
                    transport(run, done=n == 1)
                    decision.result(thought)
                with evidence_span('heartbeat.act', {'thought': thought}) as action:
                    action.result({'success': True, 'experiment_id': f'receipt-{n}'})
                if n == 2:
                    with evidence_span('heartbeat.reflect', {}) as reflection:
                        with pytest.raises(RuntimeError):
                            transport(run, fail=True)
                        reflection.result(None)
                cycle.result(None)
    return run


def test_open_and_sealed_counts_include_auxiliary_failure_and_typed_synthesis(tmp_path):
    run = fixture_run(tmp_path)
    opened = audit_run(run.path)
    assert opened['provisional'] and opened['prefix']['chain_and_payload_hashes_valid']
    metrics = opened['metrics']
    assert metrics['transport_attempts'] == 3
    assert metrics['completion_counts'] == {'complete': 1, 'incomplete': 1, 'transport_error': 1}
    assert metrics['transport_role_counts'] == {'decision': 2, 'reflection': 1}
    assert metrics['provider_counters']['prompt_eval_count'] == {'sum': 20, 'known_n': 2, 'missing_n': 1}
    assert metrics['unique_exact_tool_inputs'] == 1
    assert metrics['consecutive_exact_action_repeats'] == 1
    assert metrics['known_prior_reference_occurrences'] == 1
    assert metrics['unknown_or_future_reference_occurrences'] == 3
    assert metrics['goal_changes_not_verified_completions'] == 1
    assert opened['attribution']['fixture_declared']
    seal = run.seal()
    sealed = audit_run(run.path, expected_root=seal['root_sha256'])
    assert not sealed['provisional'] and sealed['integrity']['integrity_verified']
    assert sealed['metrics'] == metrics
    assert 'no verifican' in markdown(sealed)


def test_incomplete_tail_is_provisional_and_modified_complete_event_rejected(tmp_path):
    run = fixture_run(tmp_path)
    path = run.path/'events.jsonl'
    original = path.read_bytes()
    path.write_bytes(original+b'{"partial":')
    report = audit_run(run.path)
    assert report['prefix']['pending_tail_bytes'] == len(b'{"partial":')
    assert report['prefix']['chain_and_payload_hashes_valid']
    path.write_bytes(original.replace(b'fixture-model', b'other-model'))
    # Event JSON contains hashes, not request bodies: mutate one hashed event field.
    path.write_bytes(original.replace(b'amy.runtime', b'bad.runtime', 1))
    report = audit_run(run.path)
    assert not report['prefix']['chain_and_payload_hashes_valid']
