"""Mission heuristics cannot close an unfinished externally validated ML study.

Real heartbeat, reasoning, learning and evidence paths; only model responses and
unused external sensors are fixtures. No cloud calls or scientific results.
"""
import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from test_goal_focus import harness, reject_real_network, start
from test_native_session_finish import closing


def events(h):
    return [json.loads(line) for line in h.evidence.events_path.read_text().splitlines()]


async def prepare(h, required, boundary):
    hb = h.heartbeat
    await start(h, children=0 if boundary == 'retired_subgoals' else 1)
    hb.config.update(
        allowed_actions=['think_more', 'finish_session'], continuous_mission=False,
        require_session_synthesis_validation=required,
        max_cycles=3, max_cycles_before_reflection=10000,
        base_interval_seconds=0, focused_interval_seconds=0, idle_interval_seconds=0,
    )
    hb._require_session_synthesis_validation = required
    hb._current_interval = 0
    hb._perceive = AsyncMock(return_value=[])
    hb._check_breakthrough = AsyncMock(return_value=None)
    hb._mission_cycle_count = {'cycle_limit': 149, 'retired_subgoals': 19, 'phrase': 0}[boundary]
    hb._mission_complete_streak = 2 if boundary == 'phrase' else 0
    h.transport.reply = {
        'action_type': 'think_more',
        'content': 'FINAL SYNTHESIS' if boundary == 'phrase' else 'Controls remain unfinished.',
        'new_facts': [],
    }
    return hb


@pytest.mark.parametrize('boundary', ['cycle_limit', 'retired_subgoals', 'phrase'])
@pytest.mark.parametrize('required', [False, True])
async def test_legacy_mission_boundary_cannot_override_required_validator(harness, required, boundary):
    hb = await prepare(harness, required, boundary)
    root = hb.goal_stack.mission_id
    await hb.run()
    assert hb.ctx.cycle_number == (3 if required else 1)
    assert len(harness.transport.calls) == (3 if required else 1)
    assert not hb._running
    assert hb.goal_stack.mission_id == root
    kinds = [e['kind'] for e in events(harness)]
    assert 'run.session_finish' not in kinds
    assert ('run.limit' in kinds) is required
    assert ('heartbeat.mission_transition_deferred' in kinds) is required
    if required:
        assert hb.stop_reason == 'operator_max_cycles'
        # The local heuristic counter is not reset to hide the boundary.
        if boundary == 'cycle_limit':
            assert hb._mission_cycle_count == 152


@pytest.mark.parametrize('accepted', [False, True])
async def test_explicit_finish_crossing_boundary_still_requires_actual_validator(harness, accepted):
    hb = await prepare(harness, True, 'cycle_limit')
    hb._session_synthesis_validator = Mock(return_value={
        'passed': accepted,
        'scope': 'Fixture seal validation; no scientific claim',
        'errors': [] if accepted else ['Study controls not complete'],
    })
    harness.transport.reply = closing()
    await hb.run()
    assert hb.ctx.cycle_number == (1 if accepted else 3)
    assert hb._session_synthesis_validator.call_count == (1 if accepted else 3)
    kinds = [e['kind'] for e in events(harness)]
    assert ('run.session_finish' in kinds) is accepted
    assert ('run.limit' in kinds) is not accepted
    if accepted:
        assert kinds.index('heartbeat.learn.end') < kinds.index('run.session_finish')
    else:
        assert hb._last_action_outcome['synthesis_validation']['passed'] is False


async def test_external_cancellation_is_not_swallowed_by_validated_session(harness):
    hb = await prepare(harness, True, 'cycle_limit')
    hb._think = AsyncMock(side_effect=asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await hb.run()
    assert 'run.session_finish' not in [e['kind'] for e in events(harness)]
    await hb.stop()


@pytest.mark.parametrize('blocked', [False, True])
async def test_literature_action_preserves_coverage_and_errors_in_evidence(harness, blocked):
    from types import SimpleNamespace
    hb = harness.heartbeat
    hb.config['allowed_actions'] = ['search_literature']
    result = {
        'papers': [] if blocked else [{'title': 'Fixture architecture', 'abstract': 'Unverified claim'}],
        'support_score': 0.0 if blocked else 0.7,
        'sources_queried': ['arxiv', 'semantic_scholar'],
        'sources_succeeded': [] if blocked else ['arxiv'],
        'source_errors': {'semantic_scholar': 'Fixture rate limit'},
        'blocked': blocked, 'error': 'Fixture policy block' if blocked else None,
        'elapsed_seconds': 1.5, 'relevance': {'matched': not blocked},
    }
    hb._atlas_tools = SimpleNamespace(search_literature=AsyncMock(return_value=result))
    action = await hb._act({'action_type': 'search_literature',
                            'research_query': 'architecture evolution', 'domain': 'computer_science'})
    assert all(action[key] == value for key, value in result.items())
    assert action['type'] == 'search_literature'
    assert action['query'] == 'architecture evolution'
    assert action['scientific_truth_verified'] is False
    episodes = await hb.episodic_memory.get_recent(n=20)
    episode = next(e for e in episodes if e['event_type'] == 'literature_search')
    assert episode['metadata']['literature_result'] == result
    assert episode['metadata']['scientific_truth_verified'] is False


async def test_literature_receipt_id_survives_bounded_action_projection(harness, tmp_path, monkeypatch):
    from types import SimpleNamespace
    hb = harness.heartbeat
    monkeypatch.setenv('AMY_ML_LITERATURE_RECEIPTS', str(tmp_path / 'receipts.jsonl'))
    hb.config['allowed_actions'] = ['search_literature']
    papers = [{'title': 'paper ' + str(i), 'abstract': 'x' * 1000} for i in range(12)]
    hb._atlas_tools = SimpleNamespace(search_literature=AsyncMock(return_value={
        'papers': papers, 'support_score': .5, 'sources_queried': ['fixture'], 'sources_succeeded': ['fixture']}))
    action = await hb._act({'action_type': 'search_literature', 'research_query': 'experimental blocks'})
    projected = json.dumps(action, default=str)[:4000]
    assert action['literature_receipt_id'].startswith('literature-')
    assert action['literature_receipt_id'] in projected


async def test_literature_limit_is_enforced_before_provider_call(harness):
    from types import SimpleNamespace
    hb = harness.heartbeat
    hb.config.update(allowed_actions=['search_literature'], max_literature_searches=1)
    hb._atlas_tools = SimpleNamespace(search_literature=AsyncMock(return_value={
        'papers': [], 'support_score': 0, 'sources_queried': [], 'sources_succeeded': []}))
    first = await hb._act({'action_type': 'search_literature', 'research_query': 'one'})
    second = await hb._act({'action_type': 'search_literature', 'research_query': 'two'})
    assert first['searches_completed'] == 1
    assert second['error'] == 'operator_literature_search_limit_reached'
    hb._atlas_tools.search_literature.assert_awaited_once()


@pytest.mark.parametrize('fails', [False, True])
async def test_operator_cleanup_after_worker_close_exactly_once(harness, fails):
    from types import SimpleNamespace
    hb = harness.heartbeat
    sequence = []

    async def close_worker():
        sequence.append('worker_closed')

    async def cleanup():
        assert sequence == ['worker_closed']
        sequence.append('operator_cleanup')
        if fails:
            raise RuntimeError('Fixture seal failure')
        return {'operator_receipt': 'fixture', 'scientific_goal_verified_complete': False}

    hb._atlas_tools = SimpleNamespace(close=AsyncMock(side_effect=close_worker))
    hb._operator_stop_callback = AsyncMock(side_effect=cleanup)
    hb.semantic_memory.flush = AsyncMock()
    await asyncio.gather(hb.stop(), hb.stop())
    hb._operator_stop_callback.assert_awaited_once()
    assert sequence == ['worker_closed', 'operator_cleanup']
    hb.semantic_memory.flush.assert_awaited()
    recorded = events(harness)
    begin, = [e for e in recorded if e['kind'] == 'operator.session_stop_cleanup.begin']
    end, = [e for e in recorded if e['kind'] == 'operator.session_stop_cleanup.end']
    assert begin['actor'] == end['actor'] == 'operator.runtime'
    payload = json.loads((harness.evidence.path / end['payload']['path']).read_text())
    assert payload['status'] == ('error' if fails else 'returned')
    if fails:
        assert payload['error_type'] == 'RuntimeError'
        assert payload['error'] == 'Fixture seal failure'
    assert not hb._running


async def test_operator_cleanup_cancellation_propagates_without_retry(harness):
    hb = harness.heartbeat
    hb._operator_stop_callback = AsyncMock(side_effect=asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await hb.stop()
    await hb.stop()
    hb._operator_stop_callback.assert_awaited_once()
    assert 'run.session_finish' not in [e['kind'] for e in events(harness)]
