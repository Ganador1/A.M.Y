import json
from fractions import Fraction as F
from experiments.wire_ablation_v2_native_20260910.lab_tools import TOOL, parse
from experiments.wire_ablation_v2_native_20260910.lab_tools import SEED
from experiments.wire_ablation_v2_native_20260910.ranking import rank

def validate(thought,history):
    prior={};ledger=[];failures=[];errors=[];records=[];failed_attempts=0
    seed_ratio=json.loads(SEED.read_text())['exact_ratio']
    for row in history:
        if row['tool_name']!=TOOL: continue
        if row['result'].startswith('Error:'):
            failures.append(row['experiment_id'])
            if row['result'].startswith('Error: scientific attempt failed: '):
                failed_attempts += 1
            continue
        req=parse(row['input']);v=json.loads(row['result'])
        if req!=v['request']: errors.append('request binding')
        records.append(v)
        if v.get('ranking')!=rank(records,seed_ratio): errors.append('retained ranking differs from exact ratios')
        prior[row['experiment_id']]=v
        ledger.append({'measurement_id':v['measurement_id'],'predicted_improvement':req['predicted_improvement'],
                       'actual_improvement':v['strict_improvement'],'matched':v['prediction_matched']})
    assessment=thought.get('assessment',{})
    if not isinstance(assessment,dict): assessment={}
    if assessment.get('prediction_ledger')!=ledger: errors.append('prediction_ledger must equal '+json.dumps(ledger))
    if assessment.get('failed_tool_experiment_ids')!=failures: errors.append('failed_tool_experiment_ids must equal '+json.dumps(failures))
    citations=assessment.get('verified_analyses',[]);seen=set();checked=[]
    if not isinstance(citations,list): citations=[]
    for c in citations:
        try:
            if set(c)!={'experiment_id','exact_ratio','certificate_sha256'}: raise ValueError('citation schema')
            v=prior[c['experiment_id']]
            if c['exact_ratio']!=v['exact_ratio'] or c['certificate_sha256']!=v['certificate_sha256']: raise ValueError('citation values')
            seen.add(c['experiment_id']);checked.append(c)
        except (KeyError,ValueError,TypeError) as exc: errors.append(str(exc))
    partial=len(records)<2 and failed_attempts+len(records)==3 and failed_attempts>0
    outcome='partial_failure' if partial else 'completed'
    if len(seen)!=len(prior): errors.append('cite every successful fresh measurement')
    if not partial and len(seen)<2: errors.append('cite two actual fresh measurements or report partial_failure after all three computation attempts')
    if not partial:
        for mode in ('warm_all','ipm_all'):
            if not any(v['request']['mode']==mode and v['request']['base']=='seed' and v['request']['factor']==2 for v in records):
                errors.append('at least one fresh '+mode+' from seed with factor 2 required')
    if assessment.get('session_outcome')!=outcome: errors.append('session_outcome must equal '+outcome)
    ranking=rank(records,seed_ratio)
    if assessment.get('ranking')!=ranking: errors.append('ranking must equal '+json.dumps(ranking))
    if thought.get('content')!=ranking['summary']: errors.append('content must equal the exact ranking summary: '+ranking['summary'])
    return {'session_outcome':outcome,'passed':not errors,'errors':errors,'checked_analyses':checked,
            'ranking':ranking,'verified_report':json.dumps({'analyses':checked,'prediction_ledger':ledger,'ranking':ranking,'scope':'feasible lower bounds only'}) if not errors else None,
            'novelty_verified':False,'scope':'exact ranking, primary content, citations and predictions; other prose unverified; independent math replay remains separate'}
