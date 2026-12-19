"""Persistent architecture evolution with a typed graph, staged training and lineage."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import random
import time
from .ml_architecture_legacy_lab import canonical,digest,write_json,read_json,metrics,_locked,_journal
from .ml_architecture_models import build_model as build_legacy, BASELINE
from .ml_evolution_graph import SPACE,SEED_GRAPH,validate,build_graph,random_graphs,architecture_profile
from .ml_evolution_data import dataset,screen_indices,origin_indices,source_manifest
from .ml_portfolio_policy import load_profile,check_candidate,random_candidates,check_promotion
from .ml_training_slots import training_slot

SCHEMA='amy.ml_architecture_lab.v4'
CNN_BASELINE={'family':'cnn','channels':[16,32,64],'kernel_size':5,'activation':'relu','group_norm':True,'dropout':0.0}
PROTOCOL={'schema':SCHEMA,'dataset':'Fashion-MNIST third split excluding both preceding studies',
 'train':6000,'screen_train':3000,'validation':1000,'test':2000,'subset_seed':9232026,
 'screen_epochs':6,'screen_seeds':[17],'confirm_epochs':24,'seeds':[17,29,43],
 'min_trials':36,'max_trials':48,'max_attempts':54,'promotions':6,'min_lineage_depth':3,'min_descendants':24,
 'plateau_window':10,'meaningful_screen_improvement':0.002,'random_seed':9232041,
 'batch_size':128,'learning_rate':0.001,'weight_decay':0.0001,'device':'cpu','torch_threads':1,
 'selection':'maximum mean confirmation validation accuracy, tie fewer parameters then id',
 'control':'same number of distinct graph screenings and six confirmations; random top-screened promotion',
 'budget_scope':'equal example-epochs and seed counts; not equal FLOPs, time, or search-policy compute',
 'test_policy':'one-way lock then baseline MLP, baseline CNN, selected adaptive and selected random only',
 'max_conv_linear_macs_per_image':12000000,'control_reserve_seconds':5400,
 'control_progress_policy':'finalize locks selection; each advance returns one completed control trial; last advance evaluates test',
 'interruption_policy':'fail closed with explicit incomplete receipt; never rerun a partially written trial'}


PORTFOLIO_PROFILE=load_profile()
if PORTFOLIO_PROFILE:
 SCHEMA='amy.ml_architecture_lab.v5'
 SEED_GRAPH=PORTFOLIO_PROFILE['anchor']
 PROTOCOL.update(schema=SCHEMA,max_trials=40,random_seed=PORTFOLIO_PROFILE['random_seed'],
  control_reserve_seconds=PORTFOLIO_PROFILE['control_reserve_seconds'],
  portfolio_profile=PORTFOLIO_PROFILE,
  promotion_screening_thresholds=PORTFOLIO_PROFILE['promotion_screening_thresholds'])
 _base_random_graphs=random_graphs
 def random_graphs(seed,count):return random_candidates(seed,count,PORTFOLIO_PROFILE)


def build_model(a): return build_graph(a) if a.get('family')=='graph' else build_legacy(a)

def train_seed(a,seed,x,y,train,val,*,epochs):
 import numpy as np
 import torch
 torch.set_num_threads(1); torch.use_deterministic_algorithms(True)
 random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
 model=build_model(a); optimizer=torch.optim.AdamW(model.parameters(),lr=PROTOCOL['learning_rate'],weight_decay=PROTOCOL['weight_decay'])
 order_rng=torch.Generator().manual_seed(seed+10000)
 tx,ty=torch.from_numpy(x[train]),torch.from_numpy(y[train]); vx=torch.from_numpy(x[val])
 curves=[]
 for epoch in range(epochs):
  model.train(); total=0.0
  for batch in torch.randperm(len(train),generator=order_rng).split(PROTOCOL['batch_size']):
   optimizer.zero_grad(set_to_none=True); loss=torch.nn.functional.cross_entropy(model(tx[batch]),ty[batch])
   if not torch.isfinite(loss): raise ValueError('non-finite training loss')
   loss.backward(); optimizer.step(); total+=loss.item()*len(batch)
  model.eval()
  with torch.no_grad(): logits=np.concatenate([model(b).numpy() for b in vx.split(128)])
  curves.append({'epoch':epoch+1,'training_loss':total/len(train),'validation':metrics(logits,y[val])})
 return model,logits,curves

def _trial(root,identifier,a,rationale,group,stage,parents=(),depth=0):
 import numpy as np
 x,y,train,val,_=dataset(); epochs=PROTOCOL['confirm_epochs'] if stage=='confirm' else PROTOCOL['screen_epochs']
 seeds=PROTOCOL['seeds'] if stage=='confirm' else PROTOCOL['screen_seeds']
 if stage=='screen': train=screen_indices()
 folder=root/'trials'/identifier
 write_json(root/'active-trial.json',{'id':identifier,'stage':stage,'group':group,'started_unix':time.time()})
 folder.mkdir(parents=True,exist_ok=False)
 request={'architecture':a,'rationale':rationale,'group':group,'stage':stage,'parents':list(parents),'depth':depth,'epochs':epochs,'seeds':seeds}
 write_json(folder/'request.json',request); started=time.monotonic(); scores=[]
 for seed in seeds:
  with training_slot():
   model,logits,curves=train_seed(a,seed,x,y,train,val,epochs=epochs)
  np.savez_compressed(folder/f'weights-{seed}.npz',**{k:v.detach().numpy() for k,v in model.state_dict().items()})
  np.savez_compressed(folder/f'validation-{seed}.npz',logits=logits,labels=y[val],indices=val)
  write_json(folder/f'curve-{seed}.json',curves); scores.append({'seed':seed,**metrics(logits,y[val])})
 result={'id':identifier,**request,'parameters':sum(p.numel() for p in model.parameters()),'validation':scores,
  'mean_validation_accuracy':float(np.mean([s['accuracy'] for s in scores])),'elapsed_seconds':time.monotonic()-started,
  'learning_curve_tail':curves[-3:]}
 result['artifacts_sha256']={p.name:digest(p) for p in sorted(folder.iterdir()) if p.is_file()}
 write_json(folder/'result.json',result); return result

def ranked(trials): return sorted(trials,key=lambda t:(-t['mean_validation_accuracy'],t['parameters'],t['id']))

def selection_ranked(trials):
 """Apply the preregistered deployability constraint before score ranking."""
 cap=PROTOCOL.get('selection_parameter_cap')
 eligible=[t for t in trials if cap is None or t['parameters']<=cap]
 if not eligible:raise ValueError('no candidate satisfies the preregistered selection parameter cap')
 return ranked(eligible)

def enforce_candidate_constraints(a):
 """Enforce preregistered constraints shared by adaptive and random search."""
 model=build_graph(a);parameters=sum(p.numel() for p in model.parameters())
 cap=PROTOCOL.get('selection_parameter_cap')
 if cap is not None and parameters>cap:
  raise ValueError(f'candidate exceeds preregistered selection parameter cap {cap}')
 required=PROTOCOL.get('required_distinct_expanded_operators',0)
 expanded={'dilated3','bottleneck','residual3','se'}
 present=sorted({node['op'] for node in a['nodes']} & expanded)
 if len(present)<required:
  raise ValueError(f'candidate requires at least {required} distinct expanded operators; found {present}')
 return parameters

def _random_designs(count):
 cap=PROTOCOL.get('selection_parameter_cap')
 required=PROTOCOL.get('required_distinct_expanded_operators',0)
 if cap is None and not required:return random_graphs(PROTOCOL['random_seed'],count)
 result=[];seen=set();round_number=0
 while len(result)<count:
  for a in random_graphs(PROTOCOL['random_seed']+round_number, max(count,8)):
   key=canonical(a)
   if key in seen:continue
   seen.add(key)
   try:enforce_candidate_constraints(a)
   except ValueError:continue
   result.append(a)
   if len(result)==count:break
  round_number+=1
  if round_number>100:raise ValueError('unable to preregister enough random designs under parameter cap')
 return result

def closure(state):
 trials=state['trials']; n=len(trials); best=0.; last=0
 for i,t in enumerate(trials,1):
  if t['mean_validation_accuracy']>=best+PROTOCOL['meaningful_screen_improvement']:
   best=t['mean_validation_accuracy'];last=i
 descendants=sum(bool(t['parents']) for t in trials)
 depth=max([t['depth'] for t in trials]+[0]); plateau=n-last
 reasons=[]
 if n<PROTOCOL['min_trials']: reasons.append('minimum distinct screenings not reached')
 if depth<PROTOCOL['min_lineage_depth']: reasons.append('lineage depth below minimum')
 if descendants<PROTOCOL['min_descendants']: reasons.append('insufficient measured descendants')
 if len(state['promotions'])!=PROTOCOL['promotions']: reasons.append('confirmation promotions incomplete')
 if n<PROTOCOL['max_trials'] and plateau<PROTOCOL['plateau_window']: reasons.append('recent screening progress; continue evolution')
 return {'eligible':not reasons,'reasons':reasons,'successful_screenings':n,'descendants':descendants,'max_lineage_depth':depth,
  'screenings_since_meaningful_improvement':plateau,'budget_end':n>=PROTOCOL['max_trials'],
  'stop_rule':'minimum evidence plus screening plateau OR max distinct budget; lineage and confirmations always required'}

def compact(t,architecture=True):
 keys=['id','stage','mean_validation_accuracy','parameters','parents','depth']
 if architecture: keys.append('architecture')
 return {k:t[k] for k in keys}

def archive(state):
 # Diverse elites by parameter band and graph size, plus recent trajectories.
 cells={}
 for t in ranked(state['trials']):
  key=f"p{min(3,t['parameters']//25000)}-n{len(t['architecture']['nodes'])}"
  cells.setdefault(key,t)
 chosen={t['id']:t for t in ranked(state['trials'])[:4]+list(cells.values())[:6]+state['trials'][-3:]}
 return [compact(t) for t in chosen.values()]

def _status(root,state,include_space=True):
 result={'schema':SCHEMA,'phase':state['phase'],'protocol':PROTOCOL,'closure':closure(state),
  'attempts':state['attempts'],'archive':archive(state),'score_columns':['id','screen_validation','parameters','parents','depth'],'all_scores':[[t[k] for k in ('id','mean_validation_accuracy','parameters','parents','depth')] for t in state['trials']],
  'promotions':[compact(t) for t in state['promotions']],'baselines':[compact(t) for t in state['baselines']],
  'seed_graph':compact(state['seed_graph']) if state['seed_graph'] else None,
  'remaining_promotions':max(0,PROTOCOL['promotions']-len(state['promotions'])),
  'control_progress':_control_progress(state),
  'operations':'status; profile(architecture); inspect(id); baseline; evaluate(architecture,rationale,parents); promote(id,rationale); finalize; advance',
  'test_access':'forbidden until final one-way lock; no proposals after lock'}
 if include_space: result['space']=SPACE
 if (root/'final.json').exists(): result['final']=read_json(root/'final.json')
 return result

def _control_progress(state):
 control=state.get('control',{'trials':[],'promotions':[]})
 return {'phase':state['phase'],'screenings':len(control['trials']),'screenings_required':len(state['trials']),
  'confirmations':len(control['promotions']),'confirmations_required':PROTOCOL['promotions'],
  'completed_trial_ids':[t['id'] for t in control['trials']+control['promotions']],
  'next_operation':'advance' if state['phase']=='control' else None,'test_evaluated':state['phase']=='finalized'}

def _initialize(root):
 import numpy as np
 import torch
 if (root/'state.json').exists():
  if read_json(root/'protocol.json')!=PROTOCOL: raise ValueError('frozen protocol mismatch')
  return
 if (root/'protocol.json').exists(): raise ValueError('incomplete initialization; preserve directory')
 write_json(root/'protocol.json',PROTOCOL);write_json(root/'data-sources.json',source_manifest());write_json(root/'data-origin.json',origin_indices())
 x,y,train,val,test=dataset();np.savez_compressed(root/'dataset.npz',x=x,y=y,train=train,validation=val,test=test,screen=screen_indices())
 write_json(root/'environment.json',{'torch':torch.__version__,'numpy':np.__version__,'device':'cpu'})
 write_json(root/'state.json',{'phase':'search','trials':[],'promotions':[],'attempts':0,'baselines':[],'seed_graph':None,
  'control':{'trials':[],'promotions':[]}})

def _finalize(root,state):
 condition=closure(state)
 if not condition['eligible']:
  if condition['budget_end']:
   return _incomplete(root,state,'finite screening budget exhausted before closure: '+json.dumps(condition['reasons']))
  raise ValueError('premature finalization: '+json.dumps(condition))
 if state['phase']=='control':return _control_progress(state)
 selected=selection_ranked(state['promotions'])[0];state.update(phase='control',selected=selected['id']);write_json(root/'state.json',state)
 write_json(root/'selection.json',{'selected':selected['id'],'closure':condition,'promotions':[t['id'] for t in state['promotions']]})
 # Every control candidate and its ordering are deterministic before execution.
 candidates=_random_designs(len(state['trials']));write_json(root/'random-designs.json',candidates)
 progress=_control_progress(state);write_json(root/'control-progress.json',progress)
 return {'schema':SCHEMA,'status':'selection_locked','selected':selected['id'],
  'selection_sha256':digest(root/'selection.json'),'control_progress':progress,
  'message':'Call advance until finalized. Selection is fixed; control work has not completed yet.'}

def _advance(root,state):
 if state['phase']!='control':raise ValueError('advance requires locked control phase')
 control=state['control'];random_trials=control['trials'];promoted=control['promotions']
 candidates=read_json(root/'random-designs.json')
 if len(random_trials)<len(candidates):
  i=len(random_trials);result=_trial(root,f'random-{i+1:02}',candidates[i],'Preregistered random graph draw','random','screen')
  random_trials.append(result)
 elif len(promoted)<PROTOCOL['promotions']:
  t=selection_ranked(random_trials)[len(promoted)]
  result=_trial(root,t['id']+'-confirm',t['architecture'],'Top screening score promotion','random','confirm',[t['id']])
  promoted.append(result)
 else:
  return _test_selected(root,state)
 write_json(root/'state.json',state);progress=_control_progress(state);write_json(root/'control-progress.json',progress)
 return {'schema':SCHEMA,'trial':result,'control_progress':progress,
  'message':'Completed measured control trial. Continue advance; no scientific choices are accepted after lock.'}

def _test_selected(root,state):
 import numpy as np
 import torch
 condition=closure(state);selected=selection_ranked(state['promotions'])[0]
 random_trials=state['control']['trials'];promoted=state['control']['promotions']
 assert len(random_trials)==len(state['trials']) and len(promoted)==PROTOCOL['promotions']
 random_best=selection_ranked(promoted)[0]
 write_json(root/'random-selection.json',{'selected':random_best['id'],'trials':random_trials,'promotions':promoted})
 state['phase']='testing';write_json(root/'state.json',state)
 x,y,_,_,test=dataset();outcomes=[]
 for t in [*state['baselines'],selected,random_best]:
  scores=[]
  for seed in PROTOCOL['seeds']:
   model=build_model(t['architecture'])
   with np.load(root/'trials'/t['id']/f'weights-{seed}.npz',allow_pickle=False) as w:
    model.load_state_dict({k:torch.from_numpy(w[k].copy()) for k in w.files})
   model.eval()
   with torch.no_grad(): logits=np.concatenate([model(b).numpy() for b in torch.from_numpy(x[test]).split(128)])
   np.savez_compressed(root/'trials'/t['id']/f'test-{seed}.npz',logits=logits,labels=y[test],indices=test)
   scores.append({'seed':seed,**metrics(logits,y[test])})
  outcomes.append({**compact(t),'test':scores,'mean_test_accuracy':float(np.mean([s['accuracy'] for s in scores]))})
 byid={t['id']:t for t in outcomes}; score=byid[selected['id']]['mean_test_accuracy'];rnd=byid[random_best['id']]['mean_test_accuracy']
 quantitative={'selected':selected['id'],'test_accuracy':score,'gain_over_baseline_pp':100*(score-byid['baseline-cnn']['mean_test_accuracy']),
  'random_selected':random_best['id'],'random_test_accuracy':rnd,'gain_over_random_pp':100*(score-rnd),'novelty_claimed':False}
 final={'schema':SCHEMA,'status':'completed','selected':selected['id'],'quantitative_summary':quantitative,'outcomes':outcomes,
  'primary_baseline':'baseline-cnn','closure':condition,'random_count':len(random_trials),'test_samples':len(test),
  'interpretation_verified':False,'novelty_verified':False,'limitations':['One adaptive search and one random search; no algorithm-level superiority established.',
   'Typed graph compositions of established operators, not unrestricted executable-code evolution.',
   f"Proxy ranking at {PROTOCOL['screen_epochs']} epochs may miss slow learners. {PROTOCOL['promotions']} promotions at {PROTOCOL['confirm_epochs']} epochs do not remove this bias.",
   'Fresh disjoint Fashion-MNIST subsets, not a new independent dataset. Equal training schedules, unequal FLOPs.',
   'Local hashes and deterministic replay are not external attestation or novelty proofs.']}
 write_json(root/'final.json',final);state['phase']='finalized';write_json(root/'state.json',state)
 write_json(root/'control-progress.json',_control_progress(state));return final

def _incomplete(root,state,reason):
 prior=state['phase'];state['phase']='aborted';write_json(root/'state.json',state)
 active=read_json(root/'active-trial.json') if (root/'active-trial.json').exists() else None
 progress=_control_progress(state)
 write_json(root/'control-progress.json',progress)
 retained=[read_json(p) for p in sorted((root/'trials').glob('*/result.json'))]
 count=lambda group,stage:sum(t['group']==group and t['stage']==stage for t in retained)
 summary={'status':'incomplete','reason':reason,'successful_screenings':count('adaptive','screen'),
  'confirmations_completed':count('adaptive','confirm'),'random_screenings_completed':count('random','screen'),
  'random_confirmations_completed':count('random','confirm'),'pending_trial':active['id'] if active else None,
  'test_accuracy':None,'test_prediction_files':len(list((root/'trials').glob('*/test-*.npz'))),'novelty_claimed':False}
 result={'schema':SCHEMA,'status':'incomplete','phase_before_abort':prior,'quantitative_summary':summary,
  'control_progress':progress,'partial_files_retained':True,'interpretation_verified':False}
 write_json(root/'terminal.json',result);_journal(root,'incomplete',reason=reason)
 files={str(p.relative_to(root)):digest(p) for p in sorted(root.rglob('*')) if p.is_file() and p.name not in ('.lock','partial-seal.json')}
 write_json(root/'partial-seal.json',{'schema':SCHEMA,'scope':'sealed incomplete evidence; no completed scientific comparison',
  'files':files,'root_sha256':hashlib.sha256(canonical(files)).hexdigest()})
 return {**result,'terminal_receipt_sha256':digest(root/'terminal.json'),'partial_seal_sha256':digest(root/'partial-seal.json')}

def _budget_block(root,state,operation):
 deadline=os.getenv('AMY_ML_DEADLINE_UNIX')
 if not deadline:return None
 remaining=float(deadline)-time.time()
 if remaining<60:return _incomplete(root,state,'insufficient_remaining_wall_time')
 admission={'baseline':600,'evaluate':120,'promote':1200}.get(operation,0)
 if state['phase']=='search' and operation in ('baseline','evaluate','promote') and remaining-admission<PROTOCOL['control_reserve_seconds']:
  if closure(state)['eligible']:raise ValueError('search time reserve reached; call finalize to execute reserved controls')
  return _incomplete(root,state,'search budget exhausted before closure; control time reserve preserved')
 if state['phase']=='control' and operation=='advance':
  control=state['control']
  admission=120 if len(control['trials'])<len(state['trials']) or len(control['promotions'])==PROTOCOL['promotions'] else 1200
  if remaining<admission+30:return _incomplete(root,state,'insufficient reserved time for the next complete control step')
 return None

def execute(request,root):
 root=Path(root);op=request.get('operation') if isinstance(request,dict) else None
 expected={'status':{'operation'},'baseline':{'operation'},'finalize':{'operation'},'advance':{'operation'},
  'profile':{'operation','architecture'},'inspect':{'operation','id'},
  'evaluate':{'operation','architecture','rationale','parents'},'promote':{'operation','id','rationale'}}
 if op not in expected or set(request)!=expected[op]: raise ValueError('invalid operation or exact keys: '+str(expected))
 with _locked(root):
  _initialize(root);state=read_json(root/'state.json')
  if state['phase']=='finalized':
   if op not in ('status','finalize','advance','inspect'): raise ValueError('laboratory sealed; training prohibited')
   return read_json(root/'final.json')
  if state['phase']=='aborted':
   result=read_json(root/'terminal.json');return {**result,'terminal_receipt_sha256':digest(root/'terminal.json'),
    'partial_seal_sha256':digest(root/'partial-seal.json')}
  if (root/'active-trial.json').exists() or state['phase']=='testing':
   return _incomplete(root,state,'interrupted operation; retained partial files; no automatic scientific restart')
  _journal(root,'request',request=request)
  try:
   blocked=_budget_block(root,state,op)
   if blocked:return blocked
   if op=='status':result=_status(root,state)
   elif op=='profile':
    a=check_candidate(request['architecture'],PORTFOLIO_PROFILE) if PORTFOLIO_PROFILE else validate(request['architecture']);profile=architecture_profile(a);model=build_graph(a)
    result={'architecture':a,'profile':profile,'parameters':sum(p.numel() for p in model.parameters())}
   elif op=='inspect':
    found=[t for t in [*state['trials'],*state['promotions'],*state['baselines'],state['seed_graph'],*state['control']['trials'],*state['control']['promotions']] if t and t['id']==request['id']]
    if not found:raise ValueError('unknown trial id')
    result=found[0]
   elif op=='advance':result=_advance(root,state)
   elif op=='finalize':result=_finalize(root,state)
   elif state['phase']!='search':raise ValueError('selection locked; only advance/status/inspect allowed')
   elif op=='baseline':
    if not state['baselines']:
     state['baselines']=[_trial(root,'baseline-mlp',BASELINE,'Previously tested MLP reference','baseline','confirm'),
      _trial(root,'baseline-cnn',CNN_BASELINE,'Previous random-search winner; preregistered primary reference','baseline','confirm')]
     state['seed_graph']=_trial(root,'seed-graph',SEED_GRAPH,'Operator warm start','seed','screen')
     write_json(root/'state.json',state)
    result=_status(root,state,False)
   elif op in ('evaluate','promote'):
    if not state['baselines']:raise ValueError('baseline required first')
    rationale=request['rationale']
    if not isinstance(rationale,str) or not 1<=len(rationale)<=2000:raise ValueError('rationale requires 1..2000 characters')
    if op=='evaluate' and any(label in rationale.lower() for label in ('random control','control arm')):
     raise ValueError('adaptive proposal rationale cannot claim tool-generated random-control status')
    if op=='evaluate':
     a=check_candidate(request['architecture'],PORTFOLIO_PROFILE) if PORTFOLIO_PROFILE else validate(request['architecture']);enforce_candidate_constraints(a)
     parents=request['parents'];known={t['id']:t for t in [state['seed_graph'],*state['trials']]}
     if not isinstance(parents,list) or len(parents)>2 or any(type(p) is not str or p not in known for p in parents) or len(set(parents))!=len(parents):raise ValueError('parents: zero, one or two distinct measured screening IDs')
     old=next((t for t in known.values() if t['architecture']==a),None)
     if old:result={'cached':True,'trial':compact(old),'closure':closure(state)}
     else:
      if state['attempts']>=PROTOCOL['max_attempts'] or len(state['trials'])>=PROTOCOL['max_trials']:
       return _incomplete(root,state,'finite screening budget exhausted before closure: '+json.dumps(closure(state)['reasons']))
      depth=max([known[p]['depth'] for p in parents]+[-1])+1
      state['attempts']+=1;write_json(root/'state.json',state)
      result=_trial(root,f"adaptive-{state['attempts']:02}",a,rationale,'adaptive','screen',parents,depth)
      state['trials'].append(result);write_json(root/'state.json',state)
      result={'trial':result,'closure':closure(state),'archive':archive(state)}
    else:
     t=next((t for t in state['trials'] if t['id']==request['id']),None)
     if not t:raise ValueError('promote requires a measured adaptive screening id')
     old=next((p for p in state['promotions'] if p['parents']==[t['id']]),None)
     if old:result={'cached':True,'trial':old}
     else:
      if PORTFOLIO_PROFILE:check_promotion(len(state['trials']),len(state['promotions']),PORTFOLIO_PROFILE)
      if len(state['promotions'])>=PROTOCOL['promotions']:raise ValueError('confirmation promotion budget exhausted')
      result=_trial(root,t['id']+'-confirm',t['architecture'],rationale,'adaptive','confirm',[t['id']],t['depth'])
      state['promotions'].append(result);write_json(root/'state.json',state)
      result={'trial':result,'closure':closure(state),'promotions':[compact(p) for p in state['promotions']]}
   else:raise ValueError('unsupported phase operation')
   (root/'active-trial.json').unlink(missing_ok=True)
   _journal(root,'result',result_sha256=hashlib.sha256(canonical(result)).hexdigest())
   if read_json(root/'state.json')['phase']=='finalized':
    files={str(p.relative_to(root)):digest(p) for p in sorted(root.rglob('*')) if p.is_file() and p.name not in ('.lock','seal.json')}
    write_json(root/'seal.json',{'schema':SCHEMA,'files':files,'root_sha256':hashlib.sha256(canonical(files)).hexdigest()})
   return result
  except Exception as exc:
   _journal(root,'failure',error=type(exc).__name__+': '+str(exc))
   if (root/'active-trial.json').exists() or state['phase']=='testing':
    return _incomplete(root,state,type(exc).__name__+': '+str(exc))
   raise

def ml_architecture_lab(query):
 try:
  if not isinstance(query,str) or len(query.encode())>16384:raise ValueError('query must be JSON string <=16384 bytes')
  root=os.getenv('AMY_ML_LAB_ROOT')
  if not root:raise ValueError('operator must configure AMY_ML_LAB_ROOT')
  result=execute(json.loads(query),root)
  if (Path(root)/'seal.json').exists():result={**result,'artifact_seal_sha256':digest(Path(root)/'seal.json')}
  # Native envelope is 16 KiB: full archive is on disk; inspect retrieves any omitted candidate.
  encoded=json.dumps(result,allow_nan=False)
  while len(encoded.encode())>14500 and result.get('archive'):
   result['archive'].pop();encoded=json.dumps(result,allow_nan=False)
  return encoded
 except Exception as exc:return json.dumps({'schema':SCHEMA,'status':'error','success':False,'error':type(exc).__name__+': '+str(exc)})

TOOL_DESCRIPTOR={'name':'ml_architecture_lab','domain':'mathematics','function':ml_architecture_lab,
 'description':'Real architecture evolution: typed convolutional DAGs, lineage archive, short screenings and longer 3-seed promotions. status gives exact schema and enforced stopping criteria. inspect retrieves any candidate. No test access until final lock; independent random comparator. No novelty certificate.',
 'input_format':'JSON string: status/baseline/finalize/advance; profile(architecture); inspect(id); evaluate(architecture,rationale,parents); promote(id,rationale)',
 'output_format':'Measured scores, learning curves, lineage, diverse elites, closure criteria or sealed test comparison','evidence_grade':'real_local'}
