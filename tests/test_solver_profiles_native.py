"""Targeted checks for the next native solver/profile/biology experiment."""
import pytest

pytest.importorskip("highspy", reason="needs the HiGHS solver (pip install highspy)")

import copy,json
from fractions import Fraction as F
import numpy as np
import pytest
from core.execution_evidence import EvidenceRun,verify_run
from experiments.solver_profiles_native_20260909.warm_solver import Solver
from experiments.solver_profiles_native_20260909.engine import run,certificate
from experiments.solver_profiles_native_20260909 import bio_lab
from experiments.solver_profiles_native_20260909.bio_validator import validate
from atlas.app.population_selection_verifier import verify_population_selection_certificate

@pytest.mark.parametrize('method',['simplex','ipm'])
def test_methods_validate_original_constraint_and_timer(method):
 result,info=Solver(method).solve(np.array([[1e-12],[.2]]),np.array([.4,.5]),[(-.1,.1),(0,1)],5)
 assert result.success and info['maximum_constraint_violation']<=1e-7
 assert info['solver_method']==method and info['solver_run_time_before']==0
 assert abs(result.x[0])<=1e-7 and result.x[1]<=.4+1e-7
 if method=='ipm':assert info['basis_reused'] is False

def test_ipm_search_retains_exact_certificate_and_parent(tmp_path):
 p=tmp_path/'seed.json';p.write_text(json.dumps(certificate([1]*8,1,F(1,4),{'actor':'synthetic QA'})))
 result=run(p,tmp_path/'study',seconds=2,iterations=10,mode='ipm_all')
 assert result['verified'] is True
 trace=[json.loads(s) for s in (tmp_path/'study/trace.jsonl').read_text().splitlines()]
 assert all(t['warm_solver']['solver_method']=='ipm' and not t['warm_solver']['basis_reused'] for t in trace)

def request(case='base',p0='1/4',weights=('1','2','1'),prediction='increase'):
 return json.dumps({'case':case,'parameters':dict(p0=p0,wAA=weights[0],wAa=weights[1],waa=weights[2],generations=3),'prediction':prediction})

async def test_three_exact_biology_cases_and_closure_reject_tampering(tmp_path):
 lab=bio_lab.LaboratoryTools(output_root=tmp_path/'studies');history=[]
 e=EvidenceRun(tmp_path/'evidence',metadata={'synthetic_test':True,'model_calls':0})
 with e.activate():
  for text in (request(),request('scaled',weights=('3','6','3')),request('perturbed',p0='3/4',prediction='decrease')):
   raw=await lab.run_scientific_tool(bio_lab.TOOL,text,'biology');v=json.loads(raw)
   assert v['success'] and v['prediction_matched']
   history.append({'tool_name':bio_lab.TOOL,'input':text,'result':raw,'experiment_id':'fixture-'+v['case']})
 seal=e.seal();assert verify_run(e.path,expected_root=seal['root_sha256'])['integrity_verified']
 assert v['comparison']['scaled_matches_base_at_all_generations'] is True
 assert F(v['comparison']['final_p_A_by_case']['base'])<F(v['comparison']['final_p_A_by_case']['perturbed'])
 citations=[{'experiment_id':r['experiment_id'],'p_final':json.loads(r['result'])['p_final'],'certificate_sha256':json.loads(r['result'])['certificate_sha256']} for r in history]
 t={'content':v['summary'],'assessment':{'session_outcome':'completed','comparison':v['comparison'],'prediction_ledger':v['prediction_ledger'],'failed_tool_experiment_ids':[],'verified_analyses':citations}}
 assert validate(t,history)['passed']
 changed=copy.deepcopy(t);changed['assessment']['comparison']['scaled_matches_base_at_all_generations']=False
 assert not validate(changed,history)['passed']
 changed=copy.deepcopy(t);changed['assessment']['verified_analyses'][0]['p_final']='1/2'
 assert not validate(changed,history)['passed']
 cert=json.loads((tmp_path/'studies/b0001/certificate.json').read_text());cert['trajectory'][-1]['p_A']='1/2'
 assert not verify_population_selection_certificate(cert,expected_input=json.loads(request())['parameters'])['valid']

async def test_scaled_case_rejects_unbound_parameters_without_computing(tmp_path):
 lab=bio_lab.LaboratoryTools(output_root=tmp_path/'studies')
 e=EvidenceRun(tmp_path/'evidence',metadata={'synthetic_test':True,'model_calls':0})
 with e.activate():
  await lab.run_scientific_tool(bio_lab.TOOL,request(),'biology')
  raw=await lab.run_scientific_tool(bio_lab.TOOL,request('scaled',weights=('3','7','3')),'biology')
  assert raw.startswith('Error:') and len(lab.attempts)==1
 e.seal()

def test_profile_budget_and_task_configuration():
 from experiments.solver_profiles_native_20260909 import launch
 launch.configure('glm-5.3','biology');assert 'biology' in launch.CONTRACT and launch.LAB_KIND=='biology'
 launch.configure('glm-5.3-flash','mathematics');assert 'ipm_all' in launch.CONTRACT and launch.LAB_KIND=='mathematics'
 assert launch.LIMITS['max_tokens']==8192 and launch.LIMITS['reflection_max_tokens']==8192
