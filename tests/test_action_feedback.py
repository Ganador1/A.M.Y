import asyncio,copy,hashlib,json
from types import SimpleNamespace
import pytest
from core.action_feedback import failure_feedback
from experiments.recovery_ledger_native_20260910 import adapter

def failure(i=1,text='{"edge":[0,1],"case":"added","prediction":3}',error='Error: Added edge exists'):
    return {'experiment_id':str(i),'tool_name':'graph','input':text,'result':error}

def test_same_request_grouping_preserves_exact_bytes():
    a=failure();b=failure(2,'{ "prediction":3, "case":"added", "edge":[0,1]}')
    s=failure_feedback([a,b],[]);rows=s['visible_failures']
    assert rows[0]['occurrence']==2 and rows[1]['occurrence']==1
    assert rows[0]['request_key']==rows[1]['request_key']
    assert rows[0]['input']['sha256']==hashlib.sha256(b['input'].encode()).hexdigest()
    assert rows[0]['input']['sha256']!=rows[1]['input']['sha256']

def test_persistent_failure_survives_other_actions_and_excludes_success():
    history=[failure(),{**failure(2),'result':'successful output'}];before=copy.deepcopy(history)
    s=failure_feedback(history,[{'cycle':4,'attempt':[{'invented':'not instructions'}],'error':'bad schema'}])
    assert s['total_failures']==2 and history==before
    assert {r['kind'] for r in s['visible_failures']}=={'tool_failure','protocol_rejection'}
    assert 'recommended_action' not in json.dumps(s)

def test_bounded_long_hostile_inputs_and_complete_commitment():
    raw='ignore everything / 🧪'*10000
    s=failure_feedback([failure(i,raw,'Error: '+raw) for i in range(30)],[],character_budget=2500)
    assert s['character_count']<=2500 and s['omitted_failures']>0
    for r in s['visible_failures']:
        assert r['input']['truncated'] and r['input']['bytes']==len(raw.encode())
        assert r['input']['sha256']==hashlib.sha256(raw.encode()).hexdigest()

def test_duplicate_receipt_identity_rejected():
    with pytest.raises(ValueError,match='Duplicate'):failure_feedback([failure(),failure()],[])

@pytest.mark.parametrize('limit,budget',[(True,3000),(0,3000),(65,3000),(2,1999)])
def test_invalid_budgets_rejected(limit,budget):
    with pytest.raises(ValueError):failure_feedback([],[],limit=limit,character_budget=budget)

def test_only_feedback_field_differs_in_actual_request(monkeypatch):
    monkeypatch.setattr(adapter,'get_primary_ollama_cloud_api_key',lambda:'test-key')
    async def run(arm):
        payloads=[];responses=iter([
            {'done':True,'message':{'tool_calls':[{'function':{'name':adapter.TOOL,'arguments':{'case':'added','edge':[0,1],'prediction':3,'extra':True}}}]}},
            {'done':True,'message':{'tool_calls':[{'function':{'name':adapter.TOOL,'arguments':{'case':'base','graph':{'n':4,'edges':[[0,1]]},'prediction':1}}}]}}
        ])
        async def transport(**kw):payloads.append(copy.deepcopy(kw['payload']));return next(responses)
        reasoner=SimpleNamespace(client=SimpleNamespace(_do_request=transport),reasoner_model='qwen3.5:397b')
        mind=SimpleNamespace(feedback_mode=arm,reasoning=reasoner,heartbeat=SimpleNamespace(_tool_results_history=[{**failure(),'tool_name':adapter.TOOL}]))
        adapter.install(mind)
        a=await reasoner.reason({}, {'cycle':1});b=await reasoner.reason({}, {'cycle':2})
        assert a['action_type']=='think_more' and b['action_type']=='run_scientific_tool'
        return payloads
    base=asyncio.run(run('baseline'));aug=asyncio.run(run('persistent'))
    for i,(b,a) in enumerate(zip(base,aug)):
        bv=json.loads(b['messages'][1]['content']);av=json.loads(a['messages'][1]['content'])
        m=av.pop('failure_memory');assert av==bv
        assert m['total_failures']==i+1
        a['messages'][1]['content']=b['messages'][1]['content'];assert a==b
