"""Real heartbeat/reasoning regression checks; only external boundaries are fixtures."""
import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cognition.reasoning import ReasoningEngine
from core import heartbeat as module
from test_goal_focus import harness, start


def action(value=1, **extra):
    return {'action_type':'run_scientific_tool','tool_name':'fixture_measure',
            'tool_input':json.dumps({'value':value}),'domain':'mathematics','content':'Fixture measurement',
            'new_facts':[], **extra}


@pytest.fixture
def beats(harness, monkeypatch):
    h=harness;hb=h.heartbeat
    hb._running = True
    hb.config.update(max_cycles_before_reflection=100,adaptive_interval=False,focused_interval_seconds=1,idle_interval_seconds=1,
                     allowed_actions=['run_scientific_tool','think_more'],require_tool_certificate=False)
    hb.time_sensor=SimpleNamespace(sense=AsyncMock(return_value={'elapsed_seconds':1}))
    hb.breakthrough_detector=SimpleNamespace(evaluate=AsyncMock(return_value=False))
    async def local_result(tool_name,tool_input,domain):
        return json.dumps({'success':True,'fixture':True,'measurement':tool_input})
    hb._atlas_tools=SimpleNamespace(run_scientific_tool=local_result)
    # Reflection output itself is outside this loop-policy regression.
    reflection=AsyncMock(return_value={'fixture':True});monkeypatch.setattr(hb,'_reflect',reflection)
    return h,reflection


async def advance(h,replies):
    for reply in replies:
        h.transport.reply=copy.deepcopy(reply)
        await h.heartbeat._beat()
        h.heartbeat.ctx.cycle_number+=1


async def test_distinct_tool_inputs_do_not_force_a_loop_or_reflection(beats):
    h,reflection=beats;await start(h)
    await advance(h,[action(i) for i in range(10)])
    prompt=h.transport.calls[-1]['messages'][1]['content']
    assert 'LOOP DETECTED' not in prompt
    assert "DO NOT choose 'run_scientific_tool'" not in prompt
    assert h.heartbeat._consecutive_same_action==0
    reflection.assert_not_awaited()


async def test_identical_requests_are_detected_but_new_tool_inputs_remain_allowed(beats):
    h,reflection=beats;await start(h)
    await advance(h,[action() for _ in range(9)])
    prompt=h.transport.calls[-1]['messages'][1]['content']
    assert 'REPEATED TOOL REQUEST' in prompt
    assert 'different' in prompt.lower() and 'input' in prompt.lower()
    assert "DO NOT choose 'run_scientific_tool'" not in prompt
    assert 'replication' in prompt.lower()
    reflection.assert_awaited_once()
    await advance(h,[action(2)])
    assert h.heartbeat._consecutive_same_action==0


async def test_json_reordering_is_a_repeat_but_domain_change_resets_it(beats):
    h,_=beats;await start(h)
    first=action(tool_input='{"x":1,"y":2}')
    second=action(tool_input=' { "y": 2, "x": 1 } ')
    await advance(h,[first,second])
    assert h.heartbeat._consecutive_same_action==1
    await advance(h,[action(tool_input=second['tool_input'],domain='physics')])
    assert h.heartbeat._consecutive_same_action==0


@pytest.mark.parametrize('left,right,equal',[
    (action(tool_input='{"x":1,"y":2}'),action(tool_input=' {"y":2,"x":1}'),True),
    (action(tool_input='{"x":1}'),action(tool_input='{"x":1.0}'),False),
    (action(tool_input='{"x":true}'),action(tool_input='{"x":1}'),False),
    (action(),action(tool_name='different_tool'),False),
    (action(),action(domain='physics'),False),
    (action(tool_input='x + 1'),action(tool_input='x+1'),False),
    (action(tool_input='{"x":1,"x":2}'),action(tool_input='{"x":2}'),False),
    (action(tool_input='{"x":NaN}'),action(tool_input='{"x":null}'),False),
    (action(tool_input='{"x":"é"}'),action(tool_input='{"x":"\\u00e9"}'),True),
    (action(tool_input='{"x":"\\ud800"}'),action(tool_input='{"x":"\\ud800"}'),True),
    (action(tool_input='{"x":1}'),{'action_type':'run_scientific_tool','action_details':{'tool_name':'fixture_measure','tool_input':'{"x":1}','domain':'mathematics'}},True),
    (action(),{'action_type':'think_more','tool_input':action()['tool_input']},False),
])
def test_executed_request_identity_preserves_types_and_invalid_input(left,right,equal):
    key=module._action_repetition_key
    before=copy.deepcopy((left,right))
    assert (key(left)==key(right)) is equal
    assert (left,right)==before


def test_legacy_type_streak_cannot_establish_identical_tool_requests():
    reasoner=object.__new__(ReasoningEngine);reasoner.config={}
    messages=reasoner._build_reasoning_prompt({}, {'consecutive_same_action':9,
             'last_action_type':'run_scientific_tool','allowed_actions':['run_scientific_tool','think_more']},None)
    assert 'LOOP DETECTED' not in messages[1]['content']
    assert "DO NOT choose 'run_scientific_tool'" not in messages[1]['content']


def test_non_tool_loop_guidance_respects_enabled_actions():
    reasoner=object.__new__(ReasoningEngine);reasoner.config={}
    messages=reasoner._build_reasoning_prompt({}, {'consecutive_same_action':9,
             'last_action_type':'think_more','allowed_actions':['run_scientific_tool','think_more']},None)
    prompt=messages[1]['content']
    assert 'LOOP DETECTED' in prompt
    assert "Use 'search_literature'" not in prompt
    assert "Use 'experiment'" not in prompt
