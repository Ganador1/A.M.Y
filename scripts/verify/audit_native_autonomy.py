"""Read-only, domain-neutral audit of an open prefix or sealed native AMY run.

Counters describe observations, not semantic truth or autonomous discovery.
JSON/Markdown destinations are created exclusively; use new paths for snapshots.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from core.execution_evidence import canonical, verify_run


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    value = json.loads(raw, object_pairs_hook=pairs,
                       parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
    canonical(value)
    return value


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def elapsed(begin, end):
    try:
        return (datetime.fromisoformat(end['timestamp_utc']) -
                datetime.fromisoformat(begin['timestamp_utc'])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None


def audit_run(directory, *, expected_root=None):
    path = Path(directory).resolve()
    raw = (path / 'events.jsonl').read_bytes()
    lines = raw.splitlines(keepends=True)
    tail = len(lines.pop()) if lines and not lines[-1].endswith(b'\n') else 0
    prefix = b''.join(lines)
    errors, events, payloads, spans = [], [], {}, {}

    def read_ref(ref):
        relative = ref.get('path', '')
        if not isinstance(relative, str) or not re.fullmatch(r'blobs/[0-9a-f]{64}\.bin', relative):
            raise ValueError('invalid blob path')
        blob = path / relative
        if blob.is_symlink() or not blob.resolve().is_relative_to(path):
            raise ValueError('unsafe blob path')
        data = blob.read_bytes()
        if type(ref.get('size_bytes')) is not int or len(data) != ref['size_bytes'] or sha(data) != ref.get('sha256'):
            raise ValueError('blob bytes differ from receipt')
        return data

    previous = ''
    for number, line in enumerate(lines, 1):
        try:
            event = strict_json(line)
            unsigned = {k: v for k, v in event.items() if k != 'event_hash'}
            if (event['sequence'] != number or type(event['sequence']) is not int
                    or event['previous_hash'] != previous or sha(canonical(unsigned)) != event['event_hash']
                    or event['run_id'] != path.name):
                raise ValueError('event sequence, run ID or chain hash differs')
            payload = strict_json(read_ref(event['payload']))
            events.append(event)
            payloads[number] = payload
            previous = event['event_hash']
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.append({'sequence': number, 'error': str(exc)})
            break

    for event in events:
        if event['kind'].endswith('.begin'):
            sid = event['span_id']
            if sid in spans:
                errors.append({'sequence': event['sequence'], 'error': 'duplicate span begin'})
            spans[sid] = {'begin': event, 'input': payloads[event['sequence']].get('input', {})}
        elif event['kind'].endswith('.end') and event['span_id'] in spans:
            span = spans[event['span_id']]
            if 'end' in span:
                errors.append({'sequence': event['sequence'], 'error': 'duplicate span end'})
            span.update(end=event, result=payloads[event['sequence']])

    def ancestor(span, kind):
        visited = set()
        while span and span['begin']['span_id'] not in visited:
            visited.add(span['begin']['span_id'])
            if span['begin']['kind'] == kind + '.begin':
                return span
            span = spans.get(span['begin']['parent_id'])
        return None

    def output(span):
        value = span.get('result', {}).get('output', {})
        return value if isinstance(value, dict) else {}

    metadata = payloads[events[0]['sequence']].get('metadata', {}) if events else {}
    initial_mission = (metadata.get('config') or {}).get('mission', {}).get('goal')
    calls, cycles, actions, reflections, claims = [], [], [], [], []
    decoded_auxiliary = {}
    receipts = {}
    snapshots = []
    limits = []
    for event in events:
        kind, data = event['kind'], payloads[event['sequence']]
        if kind == 'heartbeat.act.end':
            action = data.get('output', {})
            if isinstance(action, dict) and action.get('success') is True and isinstance(action.get('experiment_id'), str):
                receipts[action['experiment_id']] = {
                    'sequence': event['sequence'], 'certificate_verified':
                    (action.get('assessment') or {}).get('certificate_verified') is True,
                }
        elif kind in ('memory.snapshot', 'memory.final', 'memory.initial'):
            snapshots.append({'sequence': event['sequence'], 'kind': kind,
                              'facts': len(data.get('semantic_facts') or {}),
                              'claims': len(data.get('semantic_claims') or {}),
                              'claim_status_counts': dict(Counter(
                                  str(value.get('verification_status', 'missing'))
                                  for value in (data.get('semantic_claims') or {}).values() if isinstance(value, dict))),
                              'claims_marked_interpretation_verified': sum(
                                  value.get('interpretation_verified') is True
                                  for value in (data.get('semantic_claims') or {}).values() if isinstance(value, dict))})
        if kind == 'run.limit' or kind.startswith(('operator.', 'autonomy.')):
            limits.append({'sequence': event['sequence'], 'kind': kind, 'payload': data})

    for sid, span in spans.items():
        kind = span['begin']['kind'][:-6]
        cycle = ancestor(span, 'heartbeat.cycle')
        cycle_no = cycle['input'].get('cycle') if cycle else None
        if kind == 'heartbeat.cycle':
            cycles.append({'cycle': span['input'].get('cycle'), 'span_id': sid,
                           'goal': span['input'].get('goal'), 'closed': 'end' in span,
                           'status': span.get('result', {}).get('status', 'pending'),
                           'elapsed_seconds': elapsed(span['begin'], span['end']) if 'end' in span else None})
        elif kind == 'heartbeat.reflect':
            reflections.append({'cycle': cycle_no, 'span_id': sid, 'closed': 'end' in span,
                                'status': span.get('result', {}).get('status', 'pending')})
        elif kind == 'heartbeat.act':
            thought = span['input'].get('thought') or {}
            result = output(span)
            action_type = thought.get('action_type', 'think_more')
            exact_input = ({'action_type': action_type, 'tool_name': thought.get('tool_name'),
                            'tool_input': thought.get('tool_input'), 'domain': thought.get('domain')}
                           if action_type == 'run_scientific_tool' else
                           {k: v for k, v in thought.items() if k not in ('cycle', 'source', 'focus_content')})
            actions.append({'cycle': cycle_no, 'span_id': sid, 'action_type': action_type,
                            'exact_input_sha256': sha(canonical(exact_input)),
                            'tool_name': thought.get('tool_name'), 'tool_input': thought.get('tool_input'),
                            'domain': thought.get('domain'), 'closed': 'end' in span,
                            'success_reported': result.get('success'), 'error': result.get('error'),
                            'experiment_id': result.get('experiment_id'),
                            'certificate_verified_reported': (result.get('assessment') or {}).get('certificate_verified'),
                            'scientific_truth_verified': False})
        elif kind == 'llm.transport':
            retained = output(span)
            receipt = retained.get('receipt') or {}
            envelope = {}
            item = {'span_id': sid, 'parent_id': span['begin']['parent_id'], 'cycle': cycle_no,
                    'model': span['input'].get('payload', {}).get('model'),
                    'role': 'decision' if ancestor(span, 'reasoning.decision') else
                            'reflection' if ancestor(span, 'heartbeat.reflect') else 'auxiliary',
                    'status': span.get('result', {}).get('status', 'pending'),
                    'http_status': receipt.get('status_code'), 'error': span.get('result', {}).get('error'),
                    'error_type': span.get('result', {}).get('error_type'),
                    'elapsed_seconds': elapsed(span['begin'], span['end']) if 'end' in span else None,
                    'response_body_sha256': (receipt.get('response_body') or {}).get('sha256')}
            try:
                if receipt.get('request_body'):
                    request = strict_json(read_ref(receipt['request_body']))
                    item['wire_request_matches_payload'] = canonical(request) == canonical(span['input'].get('payload'))
                    messages = request.get('messages', [])
                    texts = [m.get('content', '') for m in messages if isinstance(m, dict) and isinstance(m.get('content'), str)]
                    item['initial_mission_text_present_in_wire'] = (
                        any(initial_mission in text for text in texts) if isinstance(initial_mission, str) and initial_mission else None)
                    if any("You are A.M.Y's mission generator." in text for text in texts):
                        item['role'] = 'mission_generation'
                if receipt.get('response_body') and receipt.get('status_code') == 200:
                    raw_bytes = read_ref(receipt['response_body'])
                    media_type = (receipt['response_body'] or {}).get('media_type', '')
                    if media_type == 'application/x-ndjson':
                        chunks = [strict_json(line) for line in raw_bytes.splitlines() if line.strip()]
                        if not chunks or not all(isinstance(c, dict) for c in chunks):
                            raise ValueError('provider ndjson stream has no valid JSON object chunks')
                        envelope = dict(chunks[-1])
                        content_parts = []
                        thinking_parts = []
                        for ch in chunks:
                            msg = ch.get('message')
                            if isinstance(msg, dict):
                                if isinstance(msg.get('content'), str):
                                    content_parts.append(msg['content'])
                                if isinstance(msg.get('thinking'), str):
                                    thinking_parts.append(msg['thinking'])
                        merged_msg = dict(envelope.get('message') or {}) if isinstance(envelope.get('message'), dict) else {}
                        if content_parts:
                            merged_msg['content'] = ''.join(content_parts)
                        if thinking_parts:
                            merged_msg['thinking'] = ''.join(thinking_parts)
                        if merged_msg:
                            envelope['message'] = merged_msg
                        item['raw_response_matches_decoded'] = (
                            isinstance(retained.get('response'), dict)
                            and retained['response'].get('done') == envelope.get('done')
                            and retained['response'].get('eval_count') == envelope.get('eval_count')
                        )
                    else:
                        envelope = strict_json(raw_bytes)
                        if not isinstance(envelope, dict):
                            envelope = {}
                            raise ValueError('provider response is not a JSON object')
                        item['raw_response_matches_decoded'] = canonical(envelope) == canonical(retained.get('response'))
                elif receipt.get('response_body'):
                    read_ref(receipt['response_body'])
            except (OSError, ValueError, TypeError, KeyError) as exc:
                item['receipt_error'] = str(exc)
            item.update(done=envelope.get('done'), done_reason=envelope.get('done_reason'))
            item['completion'] = ('pending' if 'end' not in span else
                                  'transport_error' if item['status'] != 'returned' else
                                  'incomplete' if envelope.get('done') is False or envelope.get('done_reason') == 'length' else
                                  'complete' if envelope.get('done') is True else 'unknown')
            if item['completion'] == 'incomplete' and item['role'] != 'decision':
                try:
                    message = envelope.get('message', {})
                    decoded_auxiliary[sid] = strict_json(message.get('content') or message.get('thinking') or '')
                except (ValueError, TypeError):
                    pass
            for key in ('prompt_eval_count', 'eval_count', 'prompt_eval_cached_count', 'total_duration'):
                value = envelope.get(key)
                item[key] = value if type(value) is int and value >= 0 else None
            calls.append(item)

    for event in events:
        data = payloads[event['sequence']]
        if event['kind'] == 'heartbeat.learn.begin':
            candidates = data.get('input', {}).get('thought', {}).get('new_facts', [])
            stage = 'learning'
            cycle = ancestor(spans[event['span_id']], 'heartbeat.cycle')
            cutoff = cycle['begin']['sequence'] if cycle else event['sequence']
        elif event['kind'] == 'reasoning.decision.end':
            assessment = (data.get('output') or {}).get('assessment', {})
            candidates = assessment.get('claims', []) if isinstance(assessment, dict) else []
            stage, cutoff = 'synthesis', event['sequence']
        elif event['kind'] == 'reflection.claim_recording.begin':
            candidates = [data.get('input', {})]
            stage, cutoff = 'reflection', event['sequence']
        else:
            continue
        for claim in candidates if isinstance(candidates, list) else []:
            if not isinstance(claim, dict):
                continue
            ids = claim.get('experiment_ids', [])
            ids = list(dict.fromkeys(x for x in ids if isinstance(x, str))) if isinstance(ids, list) else []
            known = [x for x in ids if x in receipts and receipts[x]['sequence'] < cutoff]
            claims.append({'sequence': event['sequence'], 'stage': stage,
                           'declared_status': claim.get('status'),
                           'statement': claim.get('statement', claim.get('object', claim.get('obj'))),
                           'claim_payload_sha256': sha(canonical(claim)),
                           'experiment_ids': ids, 'known_prior_receipt_ids': known,
                           'unknown_or_future_receipt_ids': [x for x in ids if x not in known],
                           'entailment_verified': False})

    streak = longest = repeats = 0
    previous = None
    for action in actions:
        signature = action['exact_input_sha256']
        streak = streak + 1 if signature == previous else 1
        repeats += signature == previous
        longest = max(longest, streak)
        action['consecutive_exact_streak'] = streak
        previous = signature
    tool_actions = [action for action in actions if action['action_type'] == 'run_scientific_tool']
    rollovers = [{'cycle': after['cycle'], 'previous_goal': before['goal'], 'new_goal': after['goal'],
                  'source': 'observed_cycle_goal_change', 'mission_success_verified': False}
                 for before, after in zip(cycles, cycles[1:]) if after['goal'] != before['goal']]
    incomplete_auxiliary = []
    for call in calls:
        if call['completion'] != 'incomplete' or call['role'] == 'decision':
            continue
        source = spans[call['span_id']]
        parent_reflection = ancestor(source, 'heartbeat.reflect')
        later_claims = [s for s in spans.values() if s['begin']['kind'] == 'reflection.claim_recording.begin'
                        and parent_reflection is not None and ancestor(s, 'heartbeat.reflect') is parent_reflection
                        and s['begin']['sequence'] > source.get('end', source['begin'])['sequence']]
        parsed = decoded_auxiliary.get(call['span_id'], {})
        parsed = parsed if isinstance(parsed, dict) else {}
        insights = parsed.get('insights', [])
        matches = sum(any(str(insight.get('topic', 'reflection')) == s['input'].get('subject')
                          and str(insight.get('content', '')) == s['input'].get('obj')
                          for insight in insights if isinstance(insight, dict))
                      for s in later_claims) if isinstance(insights, list) else 0
        next_cycle = next((c for c in cycles if type(c['cycle']) is int and type(call['cycle']) is int
                           and c['cycle'] == call['cycle'] + 1), None)
        incomplete_auxiliary.append({'call_id': call['span_id'], 'role': call['role'], 'cycle': call['cycle'],
            'later_claim_recording_count': len(later_claims), 'raw_incomplete_insights_matching_recordings': matches,
            'raw_incomplete_mission_matches_next_goal': bool(next_cycle and isinstance(parsed.get('next_mission'), str)
                                                           and parsed['next_mission'] == next_cycle['goal']),
            'scope': 'Exact decoded JSON matches when observable; absence of a match does not establish non-consumption.'})
    tokens = {}
    for key in ('prompt_eval_count', 'eval_count', 'prompt_eval_cached_count', 'total_duration'):
        values = [call[key] for call in calls if call[key] is not None]
        tokens[key] = {'sum': sum(values) if values else None, 'known_n': len(values), 'missing_n': len(calls)-len(values)}
    sealed = (path / 'seal.json').is_file()
    integrity = verify_run(path, expected_root=expected_root) if sealed else None
    if not sealed and expected_root is not None:
        errors.append({'error': 'expected final root cannot be verified before sealing'})
    return {
        'schema': 'amy.native_autonomy_observational_audit.v1', 'run_path': str(path),
        'observed_at_utc': datetime.now(timezone.utc).isoformat(),
        'attribution': {'declared_entrypoint': metadata.get('entrypoint'),
                        'fixture_declared': metadata.get('fixture') is True or metadata.get('origin') == 'hermetic_test',
                        'native_lifecycle_present': any(e['kind'] == 'amy.lifecycle.begin' for e in events),
                        'model_ids_observed': sorted({c['model'] for c in calls if isinstance(c['model'], str)}),
                        'independent_autonomy_verified': False},
        'provisional': not sealed, 'integrity': integrity,
        'prefix': {'complete_event_count': len(events), 'sha256': sha(prefix),
                   'last_event_hash': previous if not events else events[-1]['event_hash'],
                   'pending_tail_bytes': tail, 'chain_and_payload_hashes_valid': not errors,
                   'errors': errors, 'externally_anchored': False},
        'metrics': {'cycles_started': len(cycles), 'cycles_closed': sum(c['closed'] for c in cycles),
                    'action_counts': dict(Counter(a['action_type'] for a in actions)),
                    'actions_with_reported_errors': sum(bool(a['error']) for a in actions),
                    'scientific_tool_actions': len(tool_actions),
                    'distinct_tool_names': sorted({a['tool_name'] for a in tool_actions if isinstance(a['tool_name'], str)}),
                    'unique_exact_tool_inputs': len({a['exact_input_sha256'] for a in tool_actions}),
                    'consecutive_exact_action_repeats': repeats, 'longest_exact_action_streak': longest,
                    'transport_attempts': len(calls), 'transport_role_counts': dict(Counter(c['role'] for c in calls)),
                    'completion_counts': dict(Counter(c['completion'] for c in calls)),
                    'decision_requests_without_exact_initial_mission_text': sum(c['role'] == 'decision'
                        and c.get('initial_mission_text_present_in_wire') is False for c in calls),
                    'provider_counters': tokens, 'reflections_started': len(reflections),
                    'goal_changes_not_verified_completions': len(rollovers),
                    'claim_observations': len(claims),
                    'claim_stage_counts': dict(Counter(c['stage'] for c in claims)),
                    'claims_self_labelled_supported': sum(c['declared_status'] == 'supported_within_model' for c in claims),
                    'claims_without_references': sum(not c['experiment_ids'] for c in claims),
                    'known_prior_reference_occurrences': sum(len(c['known_prior_receipt_ids']) for c in claims),
                    'unknown_or_future_reference_occurrences': sum(len(c['unknown_or_future_receipt_ids']) for c in claims)},
        'cycles': cycles, 'actions': actions, 'calls': calls, 'reflections': reflections,
        'goal_changes': rollovers, 'claims': claims, 'memory_snapshots': snapshots,
        'incomplete_auxiliary_outcomes': incomplete_auxiliary,
        'operator_and_controller_events': limits,
        'limits': ['Open prefixes are provisional and lack a final externally anchored seal.',
                   'This is not the six-cycle benchmark scorer and does not declare all causal paths valid.',
                   'Exact repeated requests can be intentional replication; neither uniqueness nor success flags imply useful science.',
                   'Existing receipt IDs establish references, not entailment; free prose remains unassessed.',
                   'Absence of exact initial mission text proves only that those bytes are absent, not that all laboratory constraints were forgotten.',
                   'Scientific oracles must independently verify outputs and bindings in a separate audit.',
                   'Provider token counters are observations, not prices or exact account quota usage.'],
        'provider_identity_authenticated': False, 'scientific_truth_verified': False, 'novelty_verified': False,
    }


def markdown(report):
    m = report['metrics']
    return '\n'.join([
        '# Observación de autonomía nativa', '',
        f"Estado: {'provisional, corrida abierta' if report['provisional'] else 'corrida sellada'}. "
        f"Ciclos: {m['cycles_closed']}/{m['cycles_started']} cerrados. Intentos HTTP: {m['transport_attempts']}.", '',
        f"Completitud: `{json.dumps(m['completion_counts'], ensure_ascii=False)}`.",
        f"Acciones: `{json.dumps(m['action_counts'], ensure_ascii=False)}`.",
        f"Herramientas: {len(m['distinct_tool_names'])}; entradas exactas únicas: {m['unique_exact_tool_inputs']}.",
        f"Repeticiones consecutivas exactas: {m['consecutive_exact_action_repeats']}; racha máxima: {m['longest_exact_action_streak']}.",
        f"Reflexiones: {m['reflections_started']}; cambios de objetivo observados: {m['goal_changes_not_verified_completions']}.",
        f"Claims: {m['claim_observations']}; referencias previas conocidas: {m['known_prior_reference_occurrences']}; "
        f"desconocidas/futuras: {m['unknown_or_future_reference_occurrences']}.", '',
        'Los cambios de objetivo y flags de éxito no verifican que una tarea esté resuelta. '
        'Las referencias no prueban el significado de una afirmación. Los oráculos científicos se evalúan aparte.', '',
        'Prefijo y sello: `' + json.dumps({'prefix_valid': report['prefix']['chain_and_payload_hashes_valid'],
            'seal_verified': (report.get('integrity') or {}).get('integrity_verified'),
            'root': (report.get('integrity') or {}).get('root_sha256')}) + '`.', '',
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--expected-root')
    parser.add_argument('--json', dest='json_path', type=Path)
    parser.add_argument('--markdown', dest='markdown_path', type=Path)
    args = parser.parse_args()
    report = audit_run(args.directory, expected_root=args.expected_root)
    if args.json_path:
        with args.json_path.open('x') as handle:
            handle.write(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    if args.markdown_path:
        with args.markdown_path.open('x') as handle:
            handle.write(markdown(report))
    if not args.json_path and not args.markdown_path:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
