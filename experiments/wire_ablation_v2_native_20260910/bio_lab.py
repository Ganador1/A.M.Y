"""Native AMY comparison of exact finite viability-selection instances."""
import copy,hashlib,json,traceback
from fractions import Fraction as F
from pathlib import Path
from core.atlas_tools import AtlasTools
from core.execution_evidence import evidence_span,record_event,record_bytes,canonical
from atlas.app.population_selection_certificate import produce_population_selection_certificate
from atlas.app.population_selection_verifier import parse_population_selection_input

TOOL='amy_population_comparison_lab';RECALL='amy_biology_read_ledger';TOOLS=[TOOL,RECALL]
HERE=Path(__file__).resolve().parent

def parse(text):
 def unique(items):
  d={}
  for k,v in items:
   if k in d:raise ValueError('duplicate key')
   d[k]=v
  return d
 r=json.loads(text,object_pairs_hook=unique)
 if not isinstance(r,dict) or set(r)!={'case','parameters','prediction'}:raise ValueError('exact outer schema required')
 if r['case'] not in ('base','scaled','perturbed'):raise ValueError('case base, scaled or perturbed')
 if r['prediction'] not in ('increase','decrease','equal'):raise ValueError('predict direction relative to this case initial p0')
 r['parameters']=parse_population_selection_input(r['parameters'])
 p=r['parameters']
 if not 2<=p['generations']<=4:raise ValueError('generations 2..4')
 if not 0<F(p['p0'])<1:raise ValueError('p0 strictly inside (0,1)')
 if not F(p['wAa'])>max(F(p['wAA']),F(p['waa'])) or min(F(p['wAA']),F(p['waa']))<=0:
  raise ValueError('positive weights with heterozygote advantage required')
 return r

def state(records):
 by={v['case']:v for v in records}
 finals={k:by[k]['p_final'] for k in sorted(by)}
 complete=set(by)=={'base','scaled','perturbed'}
 same=None
 if 'base' in by and 'scaled' in by:same=by['base']['trajectory']==by['scaled']['trajectory']
 ledger=[{'measurement_id':v['measurement_id'],'case':v['case'],'predicted_direction':v['request']['prediction'],
          'actual_direction':v['actual_direction'],'matched':v['prediction_matched']} for v in records]
 comparison={'final_p_A_by_case':finals,'scaled_matches_base_at_all_generations':same,
             'scope':'Exact finite declared model instances only; no empirical, asymptotic or novelty claim.'}
 summary='Finite population comparison: '+json.dumps(comparison,sort_keys=True,separators=(',',':'))
 return {'complete':complete,'comparison':comparison,'prediction_ledger':ledger,'summary':summary}

class LaboratoryTools(AtlasTools):
 def __init__(self,*args,output_root=None,seconds=None,**kwargs):
  self.output_root=Path(output_root) if output_root else HERE/'bio-studies'
  self.attempts=[];self.records=[];self.receipt_history=lambda:[]
  super().__init__(*args,**kwargs)
 async def run_scientific_tool(self,tool_name,tool_input,domain='biology'):
  with evidence_span('biology.descriptor',{'tool_name':tool_name,'tool_input':tool_input,'domain':domain}) as span:
   if tool_name==RECALL:
    if domain!='biology' or tool_input.strip()!='{}':return span.result('Error: use {} in biology')
    return span.result(json.dumps({'success':True,'attempts':self.attempts,'state':state(self.records),
     'receipts':[{'experiment_id':v['experiment_id'],'success':v.get('success'),'input':v['input'],'result':v['result']} for v in self.receipt_history() if v['tool_name']==TOOL],
     'scope':'Retrieval only; no new computation or certificate.'}))
   try:
    if tool_name!=TOOL or domain!='biology':raise ValueError('only the declared biology tool')
    r=parse(tool_input);p=r['parameters'];by={v['case']:v for v in self.records}
    if r['case'] in by:raise ValueError('this case already has a successful certificate')
    if len(self.attempts)>=4:raise ValueError('maximum four computations')
    if r['case']!='base':
     if 'base' not in by:raise ValueError('compute base first')
     b=by['base']['request']['parameters']
     if p['generations']!=b['generations']:raise ValueError('same generations as base required')
     if r['case']=='scaled':
      factors=[F(p[k])/F(b[k]) for k in ('wAA','wAa','waa')]
      if p['p0']!=b['p0'] or len(set(factors))!=1 or factors[0]==1:raise ValueError('scale all base weights by one positive factor different from 1, keeping p0')
     else:
      if p['p0']==b['p0'] or any(p[k]!=b[k] for k in ('wAA','wAa','waa')):raise ValueError('perturbed changes only p0 from base')
   except (ValueError,TypeError,KeyError) as exc:return span.result('Error: biology contract: '+str(exc))
   ident=f'b{len(self.attempts)+1:04}';attempt={'measurement_id':ident,'request':copy.deepcopy(r),'status':'started'}
   self.attempts.append(attempt);record_event('biology.predictions_registered',attempt)
   out=self.output_root/ident;out.mkdir(parents=True,exist_ok=False)
   with evidence_span('biology.fresh_computation',{'request':r}) as computation:
    try:cert=produce_population_selection_certificate(p)
    except Exception as exc:
     attempt.update(status='failed',exception_type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc())
     (out/'failure.json').write_text(json.dumps(attempt,indent=2)+'\n');record_event('biology.attempt_failed',attempt);computation.result(attempt)
     return span.result('Error: biological computation failed: '+json.dumps(attempt))
    raw=canonical(cert);(out/'certificate.json').write_bytes(raw);(out/'request.json').write_bytes(canonical(r))
    ref=record_bytes('population-comparison-certificate',raw,'application/json')
    delta=F(cert['summary']['delta_p']);direction='increase' if delta>0 else 'decrease' if delta<0 else 'equal'
    value={'success':True,'measurement_id':ident,'case':r['case'],'request':r,'certificate':ref,'certificate_sha256':ref['sha256'],
     'p_final':cert['summary']['p_final'],'p_initial':cert['summary']['p_initial'],'delta_p':str(delta),'actual_direction':direction,
     'prediction_matched':direction==r['prediction'],'trajectory':cert['trajectory'],
     'scope':'Finite exact model trajectory with independent integer-count verification, not empirical biology.',
     'attribution':'AMY selects the parameters and predicts; preexisting Codex producer and independent verifier compute and check.'}
    attempt.update(status='completed',certificate_sha256=ref['sha256']);self.records.append(copy.deepcopy(value))
    value={**state(self.records),**value};value['attempt_ledger']=copy.deepcopy(self.attempts)
    (out/'result.json').write_bytes(canonical(value));computation.result(value)
   return span.result(json.dumps(value,allow_nan=False))
