"""Exact comparison/citation gate; biological truth remains out of scope."""
import json
from .bio_lab import TOOL,parse,state

def validate(thought,history):
 records=[];prior={};failures=[];errors=[];failed_attempts=0
 for row in history:
  if row['tool_name']!=TOOL:continue
  if row['result'].startswith('Error:'):
   failures.append(row['experiment_id'])
   if row['result'].startswith('Error: biological computation failed: '):failed_attempts+=1
   continue
  value=json.loads(row['result'])
  if parse(row['input'])!=value['request']:errors.append('request binding mismatch')
  prior[row['experiment_id']]=value;records.append(value)
 current=state(records);a=thought.get('assessment',{})
 if not isinstance(a,dict):a={}
 for key,expected in [('prediction_ledger',current['prediction_ledger']),('comparison',current['comparison']),('failed_tool_experiment_ids',failures)]:
  if a.get(key)!=expected:errors.append(key+' must equal '+json.dumps(expected))
 citations=a.get('verified_analyses',[]);seen=set();checked=[]
 if not isinstance(citations,list):citations=[]
 for c in citations:
  try:
   if set(c)!={'experiment_id','p_final','certificate_sha256'}:raise ValueError('citation fields')
   v=prior[c['experiment_id']]
   if c['p_final']!=v['p_final'] or c['certificate_sha256']!=v['certificate_sha256']:raise ValueError('citation values')
   if c['experiment_id'] in seen:raise ValueError('duplicate citation')
   seen.add(c['experiment_id']);checked.append(c)
  except (KeyError,ValueError,TypeError) as exc:errors.append(str(exc))
 partial=not current['complete'] and len(records)+failed_attempts==4 and failed_attempts>0
 if not current['complete'] and not partial:errors.append('successful base, scaled and perturbed cases required')
 outcome='partial_failure' if partial else 'completed'
 if seen!=set(prior):errors.append('cite every successful fresh measurement')
 if a.get('session_outcome')!=outcome:errors.append('session_outcome must equal '+outcome)
 if thought.get('content')!=current['summary']:errors.append('content must equal '+current['summary'])
 return {'passed':not errors,'errors':errors,'session_outcome':outcome,'checked_analyses':checked,'comparison':current['comparison'],
  'verified_report':current['summary'] if not errors else None,'novelty_verified':False,
  'scope':'Finite rational comparison, predictions and citations; no empirical or asymptotic biology, novelty or free-form prose truth.'}
