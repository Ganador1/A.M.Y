"""Retiring work is an operational transition, not proof of achievement."""
import pytest

from cognition.goal_stack import GoalStack, GoalStatus


@pytest.mark.asyncio
async def test_replacing_mission_preserves_unfinished_and_completed_history():
    stack = GoalStack({})
    await stack.set_mission('old mission')
    old_root = stack.mission_id
    blocked = await stack.push_subgoal(old_root, 'blocked investigation')
    await stack.report_impasse(blocked, 'missing evidence')
    done = await stack.push_subgoal(old_root, 'verified control')
    await stack.complete_goal(done, 'control passed')
    completed_at = stack.goals[done].completed_at
    await stack.set_mission('new mission')
    for goal_id in (old_root, blocked):
        goal = stack.goals[goal_id]
        assert goal.status is GoalStatus.DEFERRED
        assert goal.completed_at is None
        assert goal.retired_at is not None
        assert 'achievement not established' in goal.retirement_reason
    assert stack.goals[blocked].attempts == 1
    assert stack.goals[done].status is GoalStatus.COMPLETED
    assert stack.goals[done].completed_at == completed_at
    assert stack.goals[done].result == 'control passed'
    assert [g['id'] for g in await stack.get_current_active_goals()] == [stack.mission_id]


@pytest.mark.asyncio
async def test_retirement_is_idempotent_and_never_satisfies_parent():
    stack = GoalStack({})
    await stack.set_mission('mission')
    root = stack.mission_id
    child = await stack.push_subgoal(root, 'unfinished child')
    sibling = await stack.push_subgoal(root, 'finished sibling')
    await stack.report_impasse(root, 'waiting for both')
    await stack.retire_goal(child, reason='retry budget exhausted')
    first_time = stack.goals[child].retired_at
    await stack.retire_goal(child, reason='second reason')
    await stack.complete_goal(sibling, 'passed')
    assert stack.goals[child].retired_at == first_time
    assert stack.goals[child].retirement_reason == 'retry budget exhausted'
    assert stack.goals[child].completed_at is None
    assert stack.goals[root].status is GoalStatus.BLOCKED
    assert await stack.generate_next_goals() == ['passed']  # only actual completion enters curriculum
