"""Regression cases for actual failure modes; no model calls in these tests."""
import pytest

pytest.importorskip("highspy", reason="needs the HiGHS solver (pip install highspy)")

import json
import numpy as np
import pytest
from experiments.autocorrelation_resilient_20260909.warm_solver import Solver
from experiments.autocorrelation_resilient_20260909 import lab_tools as lab
from core.execution_catalog import execution_catalog
from core.experiment_context import compact_receipt
from fractions import Fraction
from experiments.autocorrelation_resilient_20260909.engine import certificate
from experiments.autocorrelation_resilient_20260909.validator import validate
from experiments.autocorrelation_resilient_20260909.ranking import rank


def test_tiny_coefficient_warning_keeps_original_matrix_check():
    result, info = Solver().solve(np.array([[1e-12], [.2]]), np.array([.4,.5]), [(-.1,.1),(0,1)], 5)
    assert info['pass_model_status'] == 'HighsStatus.kWarning'
    assert info['small_nonzero_entries'] == 1
    assert result.success and info['maximum_constraint_violation'] <= 1e-7
    assert abs(result.x[0]) <= 1e-7 and result.x[1] <= .4 + 1e-7
    assert info['solver_run_time_before'] == 0


async def test_failed_attempt_reserves_id_and_budget_then_next_attempt_runs(tmp_path, monkeypatch):
    tools = lab.LaboratoryTools(output_root=tmp_path)
    calls=[]
    def fail(source, out, **kw):
        calls.append(out.name)
        out.mkdir()
        raise AssertionError()
    monkeypatch.setattr(lab,'run',fail)
    req=json.dumps(dict(base='seed',factor=1,iterations=10,mode='warm_all',predicted_improvement=True))
    for n in range(1,4):
        raw=await tools.run_scientific_tool(lab.TOOL,req)
        assert raw.startswith('Error:')
        failure=json.loads((tmp_path/f'm{n:04}'/'failure.json').read_text())
        assert failure['exception_type']=='AssertionError' and failure['message']==''
        assert 'AssertionError' in failure['traceback']
    assert calls==['m0001','m0002','m0003']
    raw=await tools.run_scientific_tool(lab.TOOL,req)
    assert 'maximum three' in raw and len(calls)==3


def test_verified_receipt_keeps_request_catalog_without_promoting_text():
    receipt=compact_receipt({'experiment_id':'r1','tool_name':'t','input':'request', 'result':'raw',
        'success':True,'assessment':{'certificate_verified':True,'input_bound':True,'verified_summary':{'x':1}}})
    catalog=execution_catalog({'r1':receipt})
    assert catalog['visible_executions'][0]['input']['text']=='request'
    assert 'verified_summary' not in catalog['visible_executions'][0]


def test_catalog_rejects_changed_source_text():
    receipt=compact_receipt({'experiment_id':'r1','tool_name':'t','input':'request','result':'raw'})
    receipt['original_input']['text']='mutated'
    with pytest.raises(ValueError): execution_catalog({'r1':receipt})


async def test_real_computation_recovers_after_reserved_failed_attempt(tmp_path, monkeypatch):
    tools=lab.LaboratoryTools(output_root=tmp_path/'studies',seconds=2)
    seed=tmp_path/'seed.json'
    seed.write_text(json.dumps(certificate([1]*8,1,Fraction(1,4),{'actor':'synthetic QA'})))
    tools.sources['seed']=seed
    tools.seed_ratio=json.loads(seed.read_text())['exact_ratio']
    actual=lab.run
    count=0
    def first_fails(source,out,**kw):
        nonlocal count
        count+=1
        if count==1:
            out.mkdir(parents=True)
            raise AssertionError()
        return actual(source,out,**kw)
    monkeypatch.setattr(lab,'run',first_fails)
    req=json.dumps(dict(base='seed',factor=1,iterations=10,mode='warm_all',predicted_improvement=True))
    from core.execution_evidence import EvidenceRun, verify_run
    evidence=EvidenceRun(tmp_path/'evidence',metadata={'fixture':True,'model_calls':0})
    with evidence.activate():
        assert (await tools.run_scientific_tool(lab.TOOL,req)).startswith('Error:')
        result=json.loads(await tools.run_scientific_tool(lab.TOOL,req))
    seal=evidence.seal()
    assert verify_run(evidence.path,expected_root=seal['root_sha256'])['integrity_verified']
    assert result['measurement_id']=='m0002' and result['success'] is True
    assert [x['status'] for x in result['attempt_ledger']]==['failed','completed']
    assert (tmp_path/'studies/m0001/failure.json').exists()
    assert (tmp_path/'studies/m0002/verification.json').exists()


def test_partial_closure_requires_three_real_failed_attempts_and_all_citations():
    seed_ratio=json.loads(lab.SEED.read_text())['exact_ratio']
    ranking=rank([],seed_ratio)
    history=[{'tool_name':lab.TOOL,'experiment_id':f'failure-{i}',
        'result':'Error: scientific attempt failed: '+json.dumps({'measurement_id':f'm{i:04}'}),
        'input':'{}'} for i in range(1,4)]
    thought={'content':ranking['summary'],'assessment':{'ranking':ranking,'session_outcome':'partial_failure',
        'prediction_ledger':[],'failed_tool_experiment_ids':[r['experiment_id'] for r in history], 'verified_analyses':[]}}
    assert validate(thought,history)['passed']
    thought['assessment']['session_outcome']='completed'
    assert not validate(thought,history)['passed']
    thought['assessment']['session_outcome']='partial_failure'
    assert not validate(thought,history[:2])['passed']


def test_catalog_prompt_opt_in():
    from cognition.reasoning import ReasoningEngine
    engine=ReasoningEngine.__new__(ReasoningEngine)
    engine.config={'experiment_execution_catalog':True}
    context={'experiment_execution_catalog':{'total_executions':1,'visible_executions':[{'experiment_id':'old-failure'}]}}
    assert 'old-failure' in engine._build_reasoning_prompt({},context,None)[1]['content']
    engine.config={'experiment_execution_catalog':False}
    assert 'old-failure' not in engine._build_reasoning_prompt({},context,None)[1]['content']
