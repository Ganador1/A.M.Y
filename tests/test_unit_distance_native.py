import pytest

pytest.importorskip("highspy", reason="needs the HiGHS solver (pip install highspy)")

import asyncio,copy,json
import pytest
from core.execution_evidence import EvidenceRun,verify_run
from experiments.unit_distance_native_20260910.adapter import decode,materialize
from experiments.unit_distance_native_20260910.lab import TOOL,LaboratoryTools,validate,parse

def test_invalid_protocol_and_premature_closure():
    for q in ({'radius':True,'seed':1,'prediction':'no_target'},{'radius':8,'seed':1,'prediction':'no_target','extra':1}):
        with pytest.raises(ValueError):parse(q)
    with pytest.raises(ValueError):decode({'done':False})
    t=materialize('finish_session',{'reason':'done','unresolved':[],'next_steps':[]},[])
    assert not validate(t,[])['passed']

def test_actual_proof_guard_solver_and_factual_closure(tmp_path):
    from experiments.unit_distance_native_20260910 import lab as laboratory
    if not laboratory.DB.is_file():
        pytest.skip('the private recommendation database is not distributed')
    async def run():
        lab=LaboratoryTools(output_root=tmp_path/'studies',seconds=0.0);e=EvidenceRun(tmp_path/'evidence',metadata={'actor':'Codex local control, no model'})
        with e.activate():
            assert lab.knowledge['retrieval']['recommendation_status']=='superseded'
            bad={'radius':4,'seed':1,'prediction':'no_target'};r=await lab.run_scientific_tool(TOOL,json.dumps(bad))
            assert r.startswith('Error:') and not lab.attempted and not (tmp_path/'studies').exists()
            q={'radius':5,'seed':1,'prediction':'no_target'};r=await lab.run_scientific_tool(TOOL,json.dumps(q));assert not r.startswith('Error:'),r
            history=[{'tool_name':TOOL,'experiment_id':'control','input':json.dumps(q),'result':r}]
            t=materialize('finish_session',{'reason':'bounded search only','unresolved':['440 not found'],'next_steps':[]},history)
            assert validate(t,history)['passed'] and t['assessment']['search_reports'][0]['target_verified'] is False
            changed=copy.deepcopy(t);changed['assessment']['search_reports'][0]['target_verified']=True;assert not validate(changed,history)['passed']
            repeat=await lab.run_scientific_tool(TOOL,json.dumps(q));assert repeat.startswith('Error:') and len(lab.records)==1
        seal=e.seal();assert verify_run(e.path,expected_root=seal['root_sha256'])['integrity_verified']
    asyncio.run(run())
