"""Closure is a model proposal, never a forced action or scientific proof."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from cognition.reflection import ReflectionModule
from cognition.goal_stack import GoalStack, GoalStatus
from memory.episodic import EpisodicMemory
from memory.semantic import SemanticMemory


@pytest.mark.asyncio
@pytest.mark.parametrize('contract', [
    'Run three controls. finish_session is explicitly allowed after all three receipts.',
    'Read-only investigation; finish_session is not an available action.',
])
async def test_reflection_exposes_conditional_closure_without_executing_it(tmp_path, contract):
    ep = EpisodicMemory({'episodic_log_path': str(tmp_path / 'episodes.jsonl')})
    sem = SemanticMemory({'knowledge_graph_path': str(tmp_path / 'graph.json')})
    await ep.record('thought', 'Fixture bounded tasks exhausted, unresolved scientific questions remain.')
    ref = ReflectionModule(ep, sem)
    calls = []
    async def chat(**kwargs):
        calls.append(kwargs)
        return {'done': True, 'done_reason': 'stop', 'message': {'content': json.dumps({
            'diagnosis': 'Unverified fixture proposal', 'insights': [],
            'new_subgoals': [], 'knowledge_gaps': [],
            'recommended_next_action': 'finish_session'})}}
    ref.reasoning_engine = SimpleNamespace(config={}, client=SimpleNamespace(chat=chat),
        reasoner_model='fixture', reasoner_ctx=32768, reasoner_think=False)
    goals = GoalStack({})
    await goals.set_mission('Bounded fixture mission')
    await ref.reflect(SimpleNamespace(prune_low_confidence=AsyncMock()), goals,
                      operating_contract=contract)
    prompt = '\n'.join(m['content'] for m in calls[0]['messages'])
    assert 'finish_session only when that action is explicitly allowed' in prompt
    assert 'new_subgoals: [] and knowledge_gaps: []' in prompt
    assert 'does not verify a scientific claim' in prompt
    assert contract in prompt
    # Even a disallowed recommendation from the transport fixture is not an action.
    assert len(goals.goals) == 1
    assert goals.goals[goals.mission_id].status is GoalStatus.ACTIVE
    assert goals.goals[goals.mission_id].completed_at is None
    assert sem.facts == {} and sem.claims == {}
