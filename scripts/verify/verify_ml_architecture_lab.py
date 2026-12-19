"""Offline artifact, data, prediction, selection and optional training replay checks."""
import argparse
import contextlib
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'atlas'))
with contextlib.redirect_stdout(sys.stderr):
 from app import ml_architecture_lab as lab

def verify_incomplete(root,retrain=False):
 """Verify preserved partial evidence without completing, restarting or testing a model."""
 import numpy as np
 import torch
 root=Path(root);replays=0;retraining=0
 try:
  seal=lab.read_json(root/'partial-seal.json');files=seal['files']
  actual={str(p.relative_to(root)) for p in root.rglob('*') if p.is_file() and p.name not in ('.lock','partial-seal.json')}
  assert actual==set(files) and all(lab.digest(root/p)==sha for p,sha in files.items()),'partial inventory/hash mismatch'
  assert hashlib.sha256(lab.canonical(files)).hexdigest()==seal['root_sha256'],'partial root mismatch'
  assert not (root/'seal.json').exists(),'unexpected complete seal'
  assert lab.read_json(root/'protocol.json')==lab.PROTOCOL,'protocol'
  assert lab.read_json(root/'data-sources.json')==lab.source_manifest(),'dataset source hashes'
  origin=lab.origin_indices();assert origin==lab.read_json(root/'data-origin.json'),'dataset origin'
  assert set(origin['official_train_indices']+origin['official_validation_indices']).isdisjoint(origin['excluded_previous_train_and_validation'])
  assert set(origin['official_test_indices']).isdisjoint(origin['excluded_previous_test'])
  x,y,train,val,test=lab.dataset()
  with np.load(root/'dataset.npz',allow_pickle=False) as data:
   for key,array in [('x',x),('y',y),('train',train),('validation',val),('test',test),('screen',lab.screen_indices())]:
    assert np.array_equal(data[key],array),'dataset '+key
  previous='';events=0
  for line in (root/'events.jsonl').read_bytes().splitlines():
   row=json.loads(line);sha=row.pop('sha256');assert row['previous_sha256']==previous
   assert hashlib.sha256(lab.canonical(row)).hexdigest()==sha;previous=sha;events+=1
  state=lab.read_json(root/'state.json');terminal=lab.read_json(root/'terminal.json')
  assert state['phase']=='aborted' and terminal['status']=='incomplete'
  completed=[];partial_seeds=[]
  for folder in sorted((root/'trials').glob('*')):
   if not folder.is_dir():continue
   request=lab.read_json(folder/'request.json');a=request['architecture'];stage=request['stage']
   if lab.PORTFOLIO_PROFILE and request['group'] in ('adaptive','random'):lab.check_candidate(a,lab.PORTFOLIO_PROFILE)
   epochs=lab.PROTOCOL['confirm_epochs'] if stage=='confirm' else lab.PROTOCOL['screen_epochs']
   seeds=lab.PROTOCOL['seeds'] if stage=='confirm' else lab.PROTOCOL['screen_seeds']
   assert request['epochs']==epochs and request['seeds']==seeds,'training schedule'
   result=lab.read_json(folder/'result.json') if (folder/'result.json').exists() else None
   if result:
    assert all(result[k]==v for k,v in request.items()),'request/result mismatch'
    assert all(lab.digest(folder/k)==v for k,v in result['artifacts_sha256'].items()),'trial bindings'
   scores=[]
   for seed in seeds:
    paths=[folder/f'weights-{seed}.npz',folder/f'validation-{seed}.npz',folder/f'curve-{seed}.json']
    if not all(p.exists() for p in paths):
     assert result is None,'completed trial missing files'
     continue
    torch.set_num_threads(1);model=lab.build_model(a)
    with np.load(paths[0],allow_pickle=False) as weights:
     values={k:torch.from_numpy(weights[k].copy()) for k in weights.files};model.load_state_dict(values)
    model.eval()
    for kind,indices in [('validation',val)]+([('test',test)] if (folder/f'test-{seed}.npz').exists() else []):
     with torch.no_grad():logits=np.concatenate([model(batch).numpy() for batch in torch.from_numpy(x[indices]).split(128)])
     with np.load(folder/f'{kind}-{seed}.npz',allow_pickle=False) as data:
      assert np.array_equal(logits,data['logits']) and np.array_equal(data['labels'],y[indices]) and np.array_equal(data['indices'],indices),'prediction replay'
     replays+=1
     if kind=='validation':score={'seed':seed,**lab.metrics(logits,y[val])};scores.append(score)
    curves=lab.read_json(paths[2]);assert len(curves)==epochs and curves[-1]['validation']=={k:v for k,v in score.items() if k!='seed'}
    if result:
     assert score in result['validation'] and sum(p.numel() for p in model.parameters())==result['parameters']
    else:partial_seeds.append({'id':folder.name,'seed':seed,'validation':score})
    if retrain and folder.name in {state.get('selected'),'baseline-cnn'}:
     fresh,_,recurves=lab.train_seed(a,seed,x,y,train,val,epochs=epochs)
     assert recurves==curves and all(torch.equal(v,values[k]) for k,v in fresh.state_dict().items()),'training replay'
     retraining+=1
   if result:
    assert result['mean_validation_accuracy']==float(np.mean([s['accuracy'] for s in scores]));completed.append(result)
  q=terminal['quantitative_summary']
  for field,group,stage in [('successful_screenings','adaptive','screen'),('confirmations_completed','adaptive','confirm'),
                             ('random_screenings_completed','random','screen'),('random_confirmations_completed','random','confirm')]:
   assert q[field]==sum(t['group']==group and t['stage']==stage for t in completed),'terminal count '+field
  assert q['test_accuracy'] is None and q['novelty_claimed'] is False
  assert q['test_prediction_files']==len(list((root/'trials').glob('*/test-*.npz')))
  assert all(lab.digest(root/p)==sha for p,sha in files.items()),'audit altered experiment'
  return {'passed':True,'laboratory_finalized':False,'research_status':'incomplete','files':len(files),'events':events,
   'completed_trials':len(completed),'partial_saved_seeds':partial_seeds,'prediction_replays':replays,'training_replays':retraining,
   'quantitative_summary':q,'scope':'Partial retained evidence, same frozen evaluator; not a completed comparison or external attestation'}
 except Exception as exc:
  return {'passed':False,'research_status':'incomplete','error':type(exc).__name__+': '+str(exc),'prediction_replays':replays,'training_replays':retraining}

def verify(root,retrain=False):
 import numpy as np
 import torch
 root=Path(root); errors=[];replays=0;retraining=0
 if (root/'partial-seal.json').exists():return verify_incomplete(root,retrain)
 try:
  seal=lab.read_json(root/'seal.json'); files=seal['files']
  actual={str(p.relative_to(root)) for p in root.rglob('*') if p.is_file() and p.name not in ('.lock','seal.json')}
  assert actual==set(files),'artifact file inventory differs'
  assert hashlib.sha256(lab.canonical(files)).hexdigest()==seal['root_sha256'],'seal root differs'
  assert all(lab.digest(root/p)==sha for p,sha in files.items()),'artifact hash mismatch'
  assert lab.read_json(root/'protocol.json')==lab.PROTOCOL,'protocol differs from verifier'
  prev=''; events=0
  for line in (root/'events.jsonl').read_bytes().splitlines():
   row=json.loads(line); sha=row.pop('sha256');assert row['previous_sha256']==prev,'event chain'
   assert hashlib.sha256(lab.canonical(row)).hexdigest()==sha,'event hash';prev=sha;events+=1
  x,y,train,val,test=lab.dataset();origin=lab.origin_indices()
  assert lab.read_json(root/'data-origin.json')==origin,'official indices differ'
  assert set(origin['official_test_indices']).isdisjoint(origin['excluded_previous_test']),'previous test overlap'
  assert set(origin['official_train_indices']+origin['official_validation_indices']).isdisjoint(origin['excluded_previous_train_and_validation']),'prior train/validation overlap'
  assert set(origin['official_train_indices']).isdisjoint(origin['official_validation_indices']),'train validation overlap'
  with np.load(root/'dataset.npz',allow_pickle=False) as d:
   for key,arr in [('x',x),('y',y),('train',train),('validation',val),('test',test),('screen',lab.screen_indices())]:
    assert np.array_equal(d[key],arr),'dataset differs '+key
  assert lab.read_json(root/'data-sources.json')==lab.source_manifest(),'dataset source manifest differs'
  state=lab.read_json(root/'state.json');final=lab.read_json(root/'final.json');rand=lab.read_json(root/'random-selection.json')
  assert not (root/'active-trial.json').exists(),'unfinished trial'
  assert state['control']['trials']==rand['trials'] and state['control']['promotions']==rand['promotions'],'control progress/state mismatch'
  assert lab.read_json(root/'control-progress.json')==lab._control_progress(state),'control status differs'
  assert state['phase']=='finalized' and lab.closure(state)['eligible'],'closure requirements'
  assert lab.read_json(root/'selection.json')['closure']==lab.closure(state)==final['closure'],'closure receipt'
  expected_random=lab._random_designs(len(state['trials']))
  assert [t['architecture'] for t in rand['trials']]==expected_random==lab.read_json(root/'random-designs.json'),'random design mismatch'
  assert len(rand['promotions'])==lab.PROTOCOL['promotions']==len(state['promotions']),'promotion budget'
  assert [t['parents'][0] for t in rand['promotions']]==[t['id'] for t in lab.selection_ranked(rand['trials'])[:lab.PROTOCOL['promotions']]],'random promotion selection'
  known={'seed-graph':state['seed_graph']}; seen=[]
  for t in state['trials']:
   assert t['architecture'] not in seen and t['architecture']!=lab.SEED_GRAPH,'duplicate architecture'
   seen.append(t['architecture']);assert all(p in known for p in t['parents']),'unknown/future parent'
   assert t['depth']==max([known[p]['depth'] for p in t['parents']]+[-1])+1,'ancestry depth'
   known[t['id']]=t
  for t in state['promotions']:
   assert len(t['parents'])==1 and t['parents'][0] in known,'promotion parent'
   assert t['architecture']==known[t['parents'][0]]['architecture'],'promoted different architecture'
  assert len({t['parents'][0] for t in state['promotions']})==len(state['promotions']),'duplicate promotion'
  selected=lab.selection_ranked(state['promotions'])[0];random_best=lab.selection_ranked(rand['promotions'])[0]
  assert selected['id']==final['selected']==state['selected']==lab.read_json(root/'selection.json')['selected'],'adaptive selection'
  assert random_best['id']==rand['selected'],'random selection'
  all_trials=[*state['baselines'],state['seed_graph'],*state['trials'],*state['promotions'],*rand['trials'],*rand['promotions']]
  expected_test={t['id'] for t in [*state['baselines'],selected,random_best]}
  assert {p.parent.name for p in (root/'trials').glob('*/test-*.npz')}==expected_test,'test candidate scope'
  assert len(list((root/'trials').glob('*/test-*.npz')))==len(expected_test)*len(lab.PROTOCOL['seeds']),'test seed count'
  scores={}
  for t in all_trials:
   if lab.PORTFOLIO_PROFILE and t['group'] in ('adaptive','random'):lab.check_candidate(t['architecture'],lab.PORTFOLIO_PROFILE)
   folder=root/'trials'/t['id'];assert lab.read_json(folder/'result.json')==t,'result state mismatch'
   request=lab.read_json(folder/'request.json')
   assert all(t[k]==v for k,v in request.items()),'request/result disagreement'
   assert all(lab.digest(folder/k)==v for k,v in t['artifacts_sha256'].items()),'trial artifact binding'
   epochs=lab.PROTOCOL['confirm_epochs'] if t['stage']=='confirm' else lab.PROTOCOL['screen_epochs']
   seeds=lab.PROTOCOL['seeds'] if t['stage']=='confirm' else lab.PROTOCOL['screen_seeds']
   assert t['epochs']==epochs and t['seeds']==seeds,'training schedule'
   vals=[]
   for seed in seeds:
    torch.set_num_threads(1);model=lab.build_model(t['architecture'])
    assert sum(p.numel() for p in model.parameters())==t['parameters'],'parameter count'
    with np.load(folder/f'weights-{seed}.npz',allow_pickle=False) as w:
     weights={k:torch.from_numpy(w[k].copy()) for k in w.files};model.load_state_dict(weights)
    model.eval()
    for kind,indices in [('validation',val)]+([('test',test)] if t['id'] in expected_test else []):
     with torch.no_grad():logits=np.concatenate([model(b).numpy() for b in torch.from_numpy(x[indices]).split(128)])
     with np.load(folder/f'{kind}-{seed}.npz',allow_pickle=False) as d:
      assert np.array_equal(logits,d['logits']) and np.array_equal(y[indices],d['labels']) and np.array_equal(indices,d['indices']),'prediction replay'
     metric=lab.metrics(logits,y[indices]);replays+=1;scores[(t['id'],kind,seed)]=metric
     if kind=='validation':
      vals.append(metric['accuracy']);assert {'seed':seed,**metric} in t['validation'],'validation metric'
    curves=lab.read_json(folder/f'curve-{seed}.json')
    assert len(curves)==epochs and curves[-1]['validation']==scores[(t['id'],'validation',seed)],'training curve'
    if retrain and t['id'] in {selected['id'],'baseline-cnn'}:
     fresh,_,recurves=lab.train_seed(t['architecture'],seed,x,y,train,val,epochs=epochs)
     assert recurves==curves and all(torch.equal(v,weights[k]) for k,v in fresh.state_dict().items()),'deterministic retraining'
     retraining+=1
   assert float(np.mean(vals))==t['mean_validation_accuracy'],'mean validation'
  assert {o['id'] for o in final['outcomes']}==expected_test,'final test outcomes'
  tests={}
  for o in final['outcomes']:
   expected=[{'seed':s,**scores[(o['id'],'test',s)]} for s in lab.PROTOCOL['seeds']]
   assert o['test']==expected,'final test metrics'
   tests[o['id']]=float(np.mean([r['accuracy'] for r in expected]));assert tests[o['id']]==o['mean_test_accuracy'],'mean test'
  q={'selected':selected['id'],'test_accuracy':tests[selected['id']],
   'gain_over_baseline_pp':100*(tests[selected['id']]-tests['baseline-cnn']),
   'random_selected':random_best['id'],'random_test_accuracy':tests[random_best['id']],
   'gain_over_random_pp':100*(tests[selected['id']]-tests[random_best['id']]),'novelty_claimed':False}
  assert final['quantitative_summary']==q,'quantitative summary'
  return {'passed':True,'laboratory_finalized':True,'research_status':'completed','files':len(files),'events':events,'trials':len(all_trials),'prediction_replays':replays,'training_replays':retraining,'quantitative_summary':q}
 except Exception as exc:
  return {'passed':False,'error':type(exc).__name__+': '+str(exc),'prediction_replays':replays,'training_replays':retraining}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--retrain',action='store_true');a=p.parse_args()
 result=verify(a.root,a.retrain);print(json.dumps(result,indent=2));raise SystemExit(not result['passed'])
