import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import pytest
pytest.importorskip('torch')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'atlas'))
from app import ml_architecture_lab as lab
from app.ml_evolution_graph import SEED_GRAPH,build_graph,random_graphs,validate,architecture_profile

@pytest.mark.parametrize('op',['dilated3','bottleneck','residual3','se'])
def test_expanded_safe_operators_have_gradients_and_profiles(op):
 import torch
 a=copy.deepcopy(SEED_GRAPH);a['nodes'][0]['op']=op
 profile=architecture_profile(a)
 assert profile['within_compute_budget'] and profile['conv_linear_macs_per_image']>0
 model=build_graph(a);out=model(torch.randn(3,784));out.mean().backward()
 assert out.shape==(3,10)
 assert all(p.grad is not None and torch.isfinite(p.grad).all() for p in model.parameters())

@pytest.mark.parametrize('a',random_graphs(981,8))
def test_graphs_have_live_gradients(a):
 import torch
 torch.set_num_threads(1);m=build_graph(a);out=m(torch.randn(4,784))
 assert out.shape==(4,10)
 out.square().mean().backward()
 assert all(p.grad is not None and torch.isfinite(p.grad).all() for p in m.parameters())

@pytest.mark.parametrize('change',['future','dead','overshrink','badtype'])
def test_invalid_programs(change):
 a=copy.deepcopy(SEED_GRAPH)
 if change=='future':a['nodes'][0]['inputs']=[1]
 if change=='dead':a['nodes'][1]['inputs']=[-1]
 if change=='overshrink':a['nodes'].append({**a['nodes'][1],'inputs':[1]})
 if change=='badtype':a['nodes'][0]['channels']=True
 with pytest.raises(ValueError):validate(a)

def test_early_stop_is_guarded():
 s={'trials':[],'promotions':[]}
 assert not lab.closure(s)['eligible']
 assert 'minimum distinct screenings not reached' in lab.closure(s)['reasons']

def test_preregistered_parameter_cap_controls_selection(monkeypatch):
 monkeypatch.setitem(lab.PROTOCOL,'selection_parameter_cap',30000)
 trials=[{'id':'large','parameters':31000,'mean_validation_accuracy':.99},
         {'id':'compact','parameters':29999,'mean_validation_accuracy':.80}]
 assert lab.selection_ranked(trials)[0]['id']=='compact'

def test_experimental_space_requires_two_distinct_expanded_operators(monkeypatch):
 a=copy.deepcopy(SEED_GRAPH)
 monkeypatch.setitem(lab.PROTOCOL,'required_distinct_expanded_operators',2)
 a['nodes'][0]['op']='residual3';a['nodes'][1]['op']='se'
 assert lab.enforce_candidate_constraints(a)>0
 a['nodes'][1]['op']='residual3'
 with pytest.raises(ValueError,match='at least 2 distinct'):
  lab.enforce_candidate_constraints(a)

def test_experimental_random_control_obeys_same_operator_constraint(monkeypatch):
 monkeypatch.setitem(lab.PROTOCOL,'selection_parameter_cap',None)
 monkeypatch.setitem(lab.PROTOCOL,'required_distinct_expanded_operators',2)
 designs=lab._random_designs(4)
 expanded={'dilated3','bottleneck','residual3','se'}
 assert all(len({node['op'] for node in a['nodes']} & expanded)>=2 for a in designs)

@pytest.mark.skipif(not os.getenv('AMY_ML_DATA_ROOT'),reason='requires official archives')
def test_disjoint_data_and_real_replay():
 import numpy as np
 x,y,train,val,test=lab.dataset();origin=lab.origin_indices()
 assert set(origin['official_test_indices']).isdisjoint(origin['excluded_previous_test'])
 assert set(origin['official_train_indices']+origin['official_validation_indices']).isdisjoint(origin['excluded_previous_train_and_validation'])
 _,first,c1=lab.train_seed(SEED_GRAPH,17,x,y,lab.screen_indices(),val,epochs=2)
 _,second,c2=lab.train_seed(SEED_GRAPH,17,x,y,lab.screen_indices(),val,epochs=2)
 assert np.array_equal(first,second) and c1==c2 and c1[-1]['training_loss']<c1[0]['training_loss']

@pytest.mark.skipif(not os.getenv('AMY_ML_DATA_ROOT'),reason='requires official archives')
def test_integration_barrier_lineage_promotions_and_verifier(tmp_path,monkeypatch):
 for k,v in {'min_trials':2,'max_trials':2,'min_descendants':1,'min_lineage_depth':1,'promotions':1,
             'screen_epochs':1,'confirm_epochs':1,'seeds':[17],'screen_seeds':[17]}.items():monkeypatch.setitem(lab.PROTOCOL,k,v)
 with pytest.raises(ValueError,match='premature'):lab.execute({'operation':'finalize'},tmp_path)
 assert not list(tmp_path.rglob('test-*.npz'))
 lab.execute({'operation':'baseline'},tmp_path)
 candidates=random_graphs(727,2)
 for i,a in enumerate(candidates):
  request={'operation':'evaluate','architecture':a,'parents':['seed-graph'] if not i else ['adaptive-01'],'rationale':'integration test'}
  lab.execute(request,tmp_path)
  assert lab.execute(request,tmp_path)['cached']
 lab.execute({'operation':'promote','id':'adaptive-01','rationale':'longer check'},tmp_path)
 assert not list(tmp_path.rglob('test-*.npz'))
 locked=lab.execute({'operation':'finalize'},tmp_path)
 assert locked['status']=='selection_locked'
 assert not list(tmp_path.rglob('test-*.npz'))
 with pytest.raises(ValueError,match='locked'):lab.execute(request,tmp_path)
 steps=[]
 while not (tmp_path/'seal.json').exists():
  steps.append(lab.execute({'operation':'advance'},tmp_path))
 assert len(steps)==4  # 2 screens + 1 confirmation + final held-out evaluation
 assert all('artifacts_sha256' in step['trial'] for step in steps[:-1])
 spec=importlib.util.spec_from_file_location('evolution_verifier',Path(__file__).resolve().parents[1]/'scripts/verify/verify_ml_architecture_lab.py')
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 checked=module.verify(tmp_path,retrain=True);assert checked['passed'],checked
 before=lab.digest(tmp_path/'seal.json')
 with pytest.raises(ValueError,match='sealed'):lab.execute(request,tmp_path)
 assert before==lab.digest(tmp_path/'seal.json')
 (tmp_path/'environment.json').write_text('{}')
 assert not module.verify(tmp_path)['passed']

def test_native_error_receipt(monkeypatch,tmp_path):
 from core.atlas_tools import assess_tool_output
 monkeypatch.setenv('AMY_ML_LAB_ROOT',str(tmp_path));query='{"operation":"wrong"}'
 output=lab.ml_architecture_lab(query)
 assert json.loads(output)['success'] is False
 assert assess_tool_output(output,tool_name='ml_architecture_lab',tool_input=query)['usable'] is False

def test_plateau_and_finite_budget_are_different_stop_reasons(monkeypatch):
 for k,v in {'min_trials':3,'max_trials':5,'min_descendants':2,'min_lineage_depth':2,'promotions':1,'plateau_window':2}.items():
  monkeypatch.setitem(lab.PROTOCOL,k,v)
 def trial(score,depth):return {'mean_validation_accuracy':score,'parents':['p'],'depth':depth}
 s={'trials':[trial(.80,1),trial(.79,2),trial(.795,3)],'promotions':[{}]}
 assert lab.closure(s)['eligible'] and not lab.closure(s)['budget_end']
 s['trials'][-1]['mean_validation_accuracy']=.81
 assert not lab.closure(s)['eligible']
 s['trials'] += [trial(.82,4),trial(.83,5)]
 assert lab.closure(s)['eligible'] and lab.closure(s)['budget_end']
 s['promotions']=[]
 assert not lab.closure(s)['eligible']

def test_receipt_context_stays_bounded(monkeypatch,tmp_path):
 a=copy.deepcopy(SEED_GRAPH)
 for i in range(2,6):a['nodes'].append({'inputs':[i-3,i-2,i-1],'merge':'concat','op':'sep5','channels':64,'pool':False})
 trials=[{'id':f'adaptive-{i:02}','stage':'screen','architecture':a,'mean_validation_accuracy':.8+i*.001,
 'parameters':150000,'parents':['adaptive-01','adaptive-02'],'depth':i} for i in range(48)]
 state={'phase':'search','attempts':48,'trials':trials,'promotions':trials[:6],'baselines':trials[:2],'seed_graph':trials[0]}
 result=lab._status(tmp_path,state)
 monkeypatch.setenv('AMY_ML_LAB_ROOT',str(tmp_path));monkeypatch.setattr(lab,'execute',lambda request,root:result)
 output=lab.ml_architecture_lab('{"operation":"status"}')
 assert len(output.encode())<=16000
 assert len(json.loads(output)['all_scores'])==48
