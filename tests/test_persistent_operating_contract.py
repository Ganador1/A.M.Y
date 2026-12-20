"""Real mission transitions retain operator constraints across all three prompts."""
import json
import pytest
from core.heartbeat import Heartbeat, _validate_run_controls
from test_goal_focus import harness, start

CONTRACT='FIXTURE CONTRACT: choose any hypothesis; only run_scientific_tool and think_more; at most2 channels; frequency step0.5Hz.'

@pytest.fixture
def contract_harness(harness):
    old=harness.heartbeat
    names=('world_model','goal_stack','curiosity','reflection','reasoning','workspace','episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor','time_sensor','breakthrough_detector','report_generator')
    config={**old.config,'continuous_mission':True,'operating_contract':CONTRACT,'reflections_per_consolidation':100}
    harness.heartbeat=Heartbeat(config=config,**{name:getattr(old,name) for name in names})
    return harness

async def test_two_generated_missions_do_not_replace_contract_in_decision_or_reflection(contract_harness):
    h=contract_harness;hb=h.heartbeat;await start(h)
    # An external mutable configuration mapping is not a mission-controlled authority.
    hb.config['operating_contract']='MUTATED CONFIG MUST NOT REPLACE SNAPSHOT'
    for goal in ('Explore phase controls','Explore another domain within contract'):
        h.transport.reply={'next_mission':goal,'rationale':'fixture','first_subgoals':['First valid test']}
        await hb._advance_to_next_mission({'content':'Agent claims phase complete without a proof'})
        assert hb.ctx.current_goal==goal
        assert CONTRACT in h.transport.calls[-1]['messages'][0]['content']
        assert 'not independent verification' in h.transport.calls[-1]['messages'][0]['content']
        h.transport.reply={'action_type':'think_more','content':'fixture','new_facts':[]}
        await hb._think({'content':goal,'source':'goal_stack','type':'goal'})
        assert h.last_context()['operating_contract']==CONTRACT
        assert CONTRACT in h.transport.calls[-1]['messages'][0]['content']
        h.transport.reply={'insights':[],'new_subgoals':[]}
        await hb._reflect()
        assert CONTRACT in h.transport.calls[-1]['messages'][0]['content']
    episodes=await hb.episodic_memory.get_recent(n=60)
    transitions=[e for e in episodes if e['event_type']=='mission_transition']
    assert len(transitions)==2 and all(e['metadata']['completion_verified'] is False for e in transitions)
    assert hb.semantic_memory.facts=={}

@pytest.mark.parametrize('metadata',[{'done':False},{'done':True,'done_reason':'length'}])
async def test_incomplete_mission_never_enters_content_parser(contract_harness,monkeypatch,metadata):
    h=contract_harness;hb=h.heartbeat;await start(h);old=hb.ctx.current_goal;old_id=hb.goal_stack.mission_id
    async def chat(**kwargs):return {**metadata,'message':{'content':json.dumps({'next_mission':'MUST NOT INSTALL','first_subgoals':[]})}}
    h.transport.chat=chat
    def forbidden(*args,**kwargs):raise AssertionError('content parser entered')
    monkeypatch.setattr('cognition.reasoning._extract_content',forbidden)
    await hb._advance_to_next_mission({'content':'complete'})
    assert hb.ctx.current_goal==old and hb.goal_stack.mission_id==old_id
    events=[json.loads(l) for l in h.evidence.events_path.read_text().splitlines()]
    event=next(e for e in events if e['kind']=='mission.proposal.end')
    payload=json.loads((h.evidence.path/event['payload']['path']).read_text())
    assert payload['output']['completion_rejected'] is True
    assert 'no content extraction attempted' in payload['error']

@pytest.mark.parametrize('reply',[
    [], {'next_mission':['bad']}, {'next_mission':' '},
    {'next_mission':'new','rationale':5}, {'next_mission':'new','first_subgoals':'not a list'},
    {'next_mission':'new','first_subgoals':['valid',{'bad':'entry'}]},
])
async def test_malformed_complete_proposal_does_not_install_partial_mission(contract_harness,reply):
    h=contract_harness;await start(h);hb=h.heartbeat;previous=hb.goal_stack.mission_id
    h.transport.reply=reply
    await hb._advance_to_next_mission({'content':'complete'})
    assert hb.goal_stack.mission_id==previous and hb._operating_contract==CONTRACT

@pytest.mark.parametrize('value',[None,[],{},True,12])
def test_nontext_contract_rejected_at_configuration(value):
    with pytest.raises(ValueError,match='operating_contract'):_validate_run_controls({'operating_contract':value})
