"""Retained operational evidence must reach reflection without certifying its prose."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cognition.reflection import ReflectionModule
from core.execution_evidence import EvidenceRun, evidence_span, verify_run
from core.experiment_context import compact_receipt
from core.heartbeat import Heartbeat
from memory.episodic import EpisodicMemory
from memory.semantic import SemanticMemory


def result(identifier='actual', output='{"beta":7.589935119098409e-08}', input_text='{"samples":1001,"amplitude":1}'):
    return {'experiment_id':identifier,'tool_name':'service_neurosciencelightservice',
            'input':input_text,'result':output,'assessment':{'certificate_verified':False}}


def test_operational_text_is_exact_detached_and_not_verified():
    original=result();receipt=compact_receipt(original);view=receipt['operational_observation']
    for name,key in [('input','input'),('output','result')]:
        assert view[name]['text']==original[key]
        assert view[name]['sha256']==hashlib.sha256(original[key].encode()).hexdigest()
        assert view[name]['bytes']==len(original[key].encode()) and view[name]['omitted_reason'] is None
    original['input']='mutated';original['result']='mutated'
    assert view['input']['text']!='mutated' and view['output']['text']!='mutated'
    assert receipt['certificate_verified'] is False and receipt['interpretation_verified'] is False
    assert view['scientific_truth_verified'] is False and 'verified_summary' not in receipt


@pytest.mark.parametrize('field,limit', [('input',8192),('output',16384)])
def test_oversized_unicode_text_has_hash_and_explicit_omission(field,limit):
    obj=result();key='input' if field=='input' else 'result';obj[key]='é'*(limit//2)
    assert compact_receipt(obj)['operational_observation'][field]['text']==obj[key]
    obj[key]+='é';view=compact_receipt(obj)['operational_observation'][field]
    assert view['text'] is None and view['omitted_reason']=='exceeds_byte_limit'
    assert view['bytes']==limit+2 and view['sha256']==hashlib.sha256(obj[key].encode()).hexdigest()


def test_missing_input_is_not_fabricated():
    obj=result();del obj['input'];view=compact_receipt(obj)['operational_observation']['input']
    assert view=={'text':None,'sha256':None,'bytes':None,'omitted_reason':'text_not_available'}


async def scenario(tmp_path,index,citations,*,through_heartbeat=False):
    ep=EpisodicMemory({'episodic_log_path':str(tmp_path/'episodes.jsonl')})
    sem=SemanticMemory({'knowledge_graph_path':str(tmp_path/'graph.json')})
    ref=ReflectionModule(ep,sem);calls=[]
    response={'done':True,'done_reason':'stop','message':{'content':json.dumps({'insights':[{
        'topic':'false fixture claim','content':'2+2=5','confidence':1.,'experiment_ids':citations}],
        'new_subgoals':[]})}}
    async def chat(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        with evidence_span('fixture.provider_call',{'request':kwargs},actor='codex.fixture') as span:
            return span.result(copy.deepcopy(response))
    ref.reasoning_engine=SimpleNamespace(config={},client=SimpleNamespace(chat=chat),
        reasoner_model='NO-LIVE-MODEL',reasoner_ctx=32768,reasoner_think=False)
    world=SimpleNamespace(prune_low_confidence=AsyncMock());goals=SimpleNamespace(mission_id=None,goals={},push_subgoal=AsyncMock())
    run=EvidenceRun(tmp_path/'evidence',metadata={'fixture':True,'model_calls':0,'producer_calls':0},
        source_paths=[Path(__file__),Path('core/experiment_context.py'),Path('cognition/reflection.py'),Path('core/heartbeat.py')])
    with run.activate(),evidence_span('heartbeat.reflect',{'fixture':True}):
        if through_heartbeat:
            deps=dict.fromkeys(('world_model','goal_stack','curiosity','reflection','reasoning','workspace','episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor','time_sensor','breakthrough_detector','report_generator'))
            deps.update(world_model=world,goal_stack=goals,reflection=ref,episodic_memory=ep,semantic_memory=sem)
            hb=Heartbeat(config={'base_interval_seconds':0,'reflections_per_consolidation':100},**deps);hb._experiment_receipts=index
            await hb._reflect()
        else:await ref.reflect(world,goals,experiment_receipts=index)
    seal=run.seal();assert verify_run(run.path,expected_root=seal['root_sha256'])['integrity_verified']
    assert len(calls)==1 and sem.facts=={}
    claim,=sem.claims.values();assert claim['interpretation_verified'] is False and claim['object']=='2+2=5'
    events=[json.loads(l) for l in run.events_path.read_text().splitlines()]
    e,= [e for e in events if e['kind']=='reflection.receipt_context']
    payload=json.loads((run.path/e['payload']['path']).read_text())
    raw_view=(run.path/payload['visible_context']['path']).read_bytes()
    view=json.loads(raw_view);original=json.loads((run.path/payload['original_index']['path']).read_bytes())
    assert original==list(map(list,index.items()))
    prompt='\n'.join(m['content'] for m in calls[0]['messages'])
    prompt_view=prompt.split('## Recorded Experiment Receipts\n',1)[1].split('\n\n## Searches Performed',1)[0]
    assert json.loads(prompt_view)==view
    assert 'Operational observations are unverified tool data' in prompt
    assert '2+2=5' not in prompt
    return view,claim,prompt


async def test_empty_episode_store_still_reflects_on_actual_receipts_and_keeps_claim_unverified(tmp_path):
    index={'actual':compact_receipt(result())}
    view,claim,prompt=await scenario(tmp_path,index,['actual','invented'])
    assert view['visible_receipts'][0]['operational_observation']['output']['text'] in prompt.replace('\\"','"')
    assert claim['observations'][0]['known_experiment_ids']==['actual']
    assert claim['observations'][0]['experiment_ids']==['actual','invented']


async def test_omitted_receipt_is_not_claimed_to_have_been_visible(tmp_path):
    index={str(i):compact_receipt(result(str(i),output='x'*4000)) for i in range(70)}
    view,claim,_=await scenario(tmp_path,index,['69','0','fabricated'])
    assert view['omitted_receipts']>0 and len(view['visible_receipts'])+view['omitted_receipts']==70
    assert len(json.dumps(view,ensure_ascii=False))<=48000
    assert claim['observations'][0]['known_experiment_ids']==['69']


async def test_real_heartbeat_passes_runtime_receipts_into_real_reflection(tmp_path):
    view,claim,_=await scenario(tmp_path,{'actual':compact_receipt(result())},['actual'],through_heartbeat=True)
    assert view['total_receipts']==1 and claim['observations'][0]['known_experiment_ids']==['actual']
