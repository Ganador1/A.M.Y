from pathlib import Path
import asyncio
import copy
import json
import pytest
from core.execution_evidence import EvidenceRun, verify_run
from experiments.vertex_cover_vipr_v2_20260910.adapter import decode, materialize
from experiments.vertex_cover_vipr_v2_20260910.lab import TOOL, LaboratoryTools, validate, history_state

BASE={'case':'base','graph':{'n':4,'edges':[[0,1],[1,2],[2,3],[0,3]]},'prediction':2}
def response(args=BASE,name=TOOL,**kw):
    return {'done':True,'done_reason':'stop','message':{'tool_calls':[{'function':{'name':name,'arguments':args}}]},**kw}

@pytest.mark.parametrize('bad',[
    response(done=False),response(done_reason='length'),response(name='undeclared'),
    response(args='{"case":"base","case":"added"}'),
    {'message':{'tool_calls':response()['message']['tool_calls']*2}},
    response(args={**BASE,'prediction':True}),
    response(args={'reason':'done','unresolved':[],'next_steps':[],'extra':1},name='finish_session'),
])
def test_invalid_decision_rejected(bad):
    with pytest.raises((ValueError,TypeError,KeyError)):decode(bad)

def test_premature_closure_rejected():
    t=materialize('finish_session',{'reason':'done','unresolved':[],'next_steps':[]},[])
    assert not validate(t,[])['passed']

def test_three_real_cases_and_adversarial_closure(tmp_path):
    if not (Path(__file__).resolve().parents[1]/'output/amy-ablation-20260910/vipr-probe-01/viprchk').is_file():
        pytest.skip('needs the external VIPR checker, which is not distributed')
    async def run():
        lab=LaboratoryTools(output_root=tmp_path/'studies');history=[]
        e=EvidenceRun(tmp_path/'evidence',metadata={'kind':'local control, no model'})
        with e.activate():
            for i,q in enumerate([BASE,{'case':'added','edge':[0,2],'prediction':3},{'case':'removed','edge':[0,1],'prediction':2}]):
                name,args=decode(response(q));t=materialize(name,args,history);d=t['action_details']
                result=await lab.run_scientific_tool(**d)
                assert not result.startswith('Error:'),result
                history.append({'experiment_id':str(i),'tool_name':TOOL,'input':d['tool_input'],'result':result})
            assert [r['minimum_cover_size'] for r in lab.records]==[2,2,2]
            assert [0,2] not in lab.records[2]['graph']['edges']
            before=len(lab.attempts)
            repeated=await lab.run_scientific_tool(TOOL,json.dumps(BASE))
            assert repeated.startswith('Error:') and len(lab.attempts)==before
            t=materialize('finish_session',{'reason':'finite result','unresolved':['not a novel theorem'],'next_steps':[]},history)
            assert validate(t,history)['passed']
            assert not t['assessment']['prediction_ledger'][1]['matched']
            tampered=copy.deepcopy(t);tampered['assessment']['verified_analyses'][0]['proof_sha256']='0'*64
            assert not validate(tampered,history)['passed']
            altered=copy.deepcopy(history);q=json.loads(altered[0]['input']);q['prediction']=1;altered[0]['input']=json.dumps(q)
            with pytest.raises(ValueError,match='input changed'):history_state(altered)
        seal=e.seal()
        assert verify_run(e.path,expected_root=seal['root_sha256'])['integrity_verified']
    asyncio.run(run())


def test_root_tool_schema_exposes_case_and_parameters():
    from experiments.vertex_cover_vipr_v2_20260910.adapter import FUNCTIONS
    p=FUNCTIONS[0]['function']['parameters']
    assert p['type']=='object' and set(p['properties'])=={'case','graph','edge','prediction'}
    assert p['required']==['case','prediction'] and 'oneOf' not in p
