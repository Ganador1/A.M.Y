import copy,hashlib
import pytest
from experiments.one_exchange_family_20260909.catalog_prototype import execution_catalog

def row(n,success=True):
    raw='{"target":'+str(n)+'}'
    return {'experiment_id':str(n),'tool_name':'fixture','execution_success':success,'error':'synthetic error',
        'raw_output_sha256':'a'*64,'operational_observation':{'input':{'text':raw,
        'sha256':hashlib.sha256(raw.encode()).hexdigest(),'bytes':len(raw.encode()),'omitted_reason':None}}}

def test_retains_chronological_requests_and_failure_without_claiming_results():
    index={str(n):row(n,n!=1) for n in range(12)}
    result=execution_catalog(index)
    assert result['omitted_executions']==0
    assert [r['experiment_id'] for r in result['visible_executions']]==list(index)
    assert result['visible_executions'][1]['execution_success'] is False
    assert all('verified_summary' not in r and 'result' not in r for r in result['visible_executions'])
    result['visible_executions'][0]['input']['text']='tampered'
    assert index['0']['operational_observation']['input']['text']=='{"target":0}'

@pytest.mark.parametrize('budget,limit',[(1,64),(12000,2)])
def test_omissions_remain_explicit(budget,limit):
    index={str(n):row(n) for n in range(10)};before=copy.deepcopy(index)
    result=execution_catalog(index,character_budget=budget,limit=limit)
    assert result['omitted_executions']+len(result['visible_executions'])==10
    assert len(result['visible_executions'])<=limit and index==before

@pytest.mark.parametrize('mutation',['hash','identity','status'])
def test_inconsistent_receipt_is_rejected(mutation):
    value=row(1)
    if mutation=='hash':value['operational_observation']['input']['text']='changed'
    if mutation=='identity':value['experiment_id']='other'
    if mutation=='status':value['execution_success']=1
    with pytest.raises(ValueError):execution_catalog({'1':value})
