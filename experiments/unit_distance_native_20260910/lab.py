import copy,hashlib,json,math,time
from pathlib import Path
from core.atlas_tools import AtlasTools
from core.execution_evidence import canonical,evidence_span,record_event,record_bytes
from core.evidence_recommendations import retrieve
from experiments.unit_distance_cut_milp_v2_20260910.model import formulation,build,snapshot
from experiments.unit_distance_addition_bound_20260910.verify import verify as verify_addition
from experiments.unit_distance_exchange_bound_20260910.verify import verify_certificate
from .verify import verify_model,candidate
ROOT=Path(__file__).resolve().parents[2];TOOL='amy_unit_distance_search';TOOLS=[TOOL]
DB=ROOT/'output/amy-cut-search-20260910/evidence-v6.sqlite';DB_SHA='6bed0bfed55ff8a08a63e0a89d37e608b926685c203e2008073d11ce70d0a0f0'
PROBLEM=ROOT/'experiments/unit_distance_milp_20260909/run-01/protocol.json'
def strict_object(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('Duplicate JSON key')
        d[k]=v
    return d

def knowledge():
    problem=json.loads(PROBLEM.read_text());inp={'pool':problem['pool'],'baseline_points':problem['baseline']['points']}
    add=ROOT/'experiments/unit_distance_addition_bound_20260910/run-01';rem=ROOT/'experiments/unit_distance_exchange_bound_20260910/run-01'
    if inp!=json.loads((add/'input.json').read_text()) or inp!=json.loads((rem/'input.json').read_text()):raise ValueError('Proof input mismatch')
    a=verify_addition(json.loads((add/'certificate.json').read_text()),inp);r=verify_certificate(json.loads((rem/'certificate.json').read_text()),inp)
    if a['threshold']>r['rows'][3]['minimum_loss'] or not all(x['strict_improvement_excluded'] for x in r['rows'][:3]):raise ValueError('Exclusion not verified')
    retrieved=retrieve(DB,DB_SHA,identifier='lesson:unit-distance-exchange3-excluded')
    if len(retrieved)!=1 or retrieved[0]['recommendation_status']!='superseded' or [x['id'] for x in retrieved[0]['current_recommendations']]!=['lesson:unit-distance-four-exchange-local-optimum']:raise ValueError('Recommendation not resolved')
    return problem,{'retrieval':retrieved[0],'proof_input_sha256':hashlib.sha256(canonical(inp)).hexdigest(),'minimum_changes_for_440_in_this_pool':5,'scope':'Fixed baseline439/pool572 only. Codex supplied and verified the prior theorem; AMY did not discover it in this session.'}

def parse(q):
    if isinstance(q,str):q=json.loads(q,object_pairs_hook=strict_object)
    if type(q)!=dict or set(q)!={'radius','seed','prediction'}:raise ValueError('Exact radius, seed, prediction fields required')
    if type(q['radius'])!=int or q['radius'] not in (4,5,8,16):raise ValueError('Radius must be 4,5,8,16')
    if type(q['seed'])!=int or not 0<=q['seed']<=100000:raise ValueError('Integer seed 0..100000 required')
    if q['prediction'] not in ('target_found','no_target'):raise ValueError('Predict target_found or no_target')
    return copy.deepcopy(q)
def history_state(history):
    records=[];cites=[];failed=[]
    for h in history:
        if h['tool_name']!=TOOL:continue
        if h['result'].startswith('Error:'):failed.append(h['experiment_id']);continue
        r=json.loads(h['result'])
        if parse(h['input'])!=r['request']:raise ValueError('Receipt input differs')
        records.append(r);cites.append({'experiment_id':h['experiment_id'],'result_sha256':r['result_sha256'],'target_verified':r['target_verified']})
    return records,cites,failed

def state(records):
    reports=[{k:r[k] for k in ('measurement_id','request','model_status','nodes','target_verified','prediction_matched')} for r in records]
    content='Bounded unit-distance search: '+json.dumps(reports,sort_keys=True,separators=(',',':'))
    return {'complete':len(records)==1,'reports':reports,'summary':content}
def validate(t,history):
    records,cites,failed=history_state(history);s=state(records);expected={'search_reports':s['reports'],'verified_analyses':cites,'failed_tool_experiment_ids':failed,'session_outcome':'completed'};errors=[]
    if not s['complete']:errors.append('One actual search beyond the excluded neighborhood is required')
    if t.get('assessment')!=expected or t.get('content')!=s['summary']:errors.append('Report must exactly match retained receipts')
    return {'passed':not errors,'errors':errors,'session_outcome':'completed','verified_report':s['summary'] if not errors else None,'scope':'Completion of one bounded search and its factual report only. No global scientific goal, optimality, novelty or free-prose verification.'}

class LaboratoryTools(AtlasTools):
    def __init__(self,*a,output_root=None,seconds=90,**kw):
        super().__init__(*a,**kw);self.out=Path(output_root);self.seconds=seconds;self.problem,self.knowledge=knowledge();self.records=[];self.attempted=False;self.receipt_history=lambda:[]
    async def run_scientific_tool(self,tool_name,tool_input,domain='mathematics'):
        with evidence_span('unit_distance.tool',{'tool_name':tool_name,'tool_input':tool_input,'domain':domain}) as span:
            try:
                if tool_name!=TOOL or domain!='mathematics':raise ValueError('Only declared laboratory')
                q=parse(tool_input)
                if q['radius']==4:raise ValueError('Verified prior proof excludes improving this baseline with <=4 changes in this pool; no solver launched')
                if self.attempted:raise ValueError('One search maximum; inspect the retained result and finish')
            except (ValueError,TypeError,KeyError) as exc:return span.result('Error: search contract: '+str(exc))
            self.attempted=True;out=self.out/'u0001';out.mkdir(parents=True,exist_ok=False);record_event('unit_distance.knowledge_bound',self.knowledge);record_event('unit_distance.prediction_registered',q)
            with evidence_span('unit_distance.fresh_search',q) as fresh:
                try:
                    data=formulation(self.problem,'at_most_four');data['rows'][-2].update(lower=100-q['radius'],upper=95)
                    h=build(data,{'threads':1,'parallel':'off','random_seed':q['seed'],'time_limit':self.seconds,'mip_rel_gap':0.,'output_flag':False,'log_file':str(out/'highs.log')});actual=snapshot(h);check=verify_model(actual,self.problem,q['radius'])
                    (out/'model.json').write_bytes(canonical(actual));(out/'request.json').write_bytes(canonical(q));record_event('unit_distance.model_bound',{'model':record_bytes('model',canonical(actual),'application/json'),'check':check,'solver_options':{k:h.getOptionValue(k)[1] for k in ('threads','parallel','random_seed','time_limit')}})
                    started=time.monotonic();h.run();solver_seconds=time.monotonic()-started;info=h.getInfo();sol=h.getSolution();found=False
                    if sol.value_valid:
                        values=list(sol.col_value);(out/'solution.json').write_bytes(canonical(values));c=candidate(values,self.problem,q['radius']);(out/'candidate.json').write_bytes(canonical(c));found=c['target_verified']
                    result={'measurement_id':'u0001','request':q,'model_status':h.modelStatusToString(h.getModelStatus()),'solver_seconds':solver_seconds,'nodes':info.mip_node_count,'target_verified':found,'prediction_matched':(q['prediction']=='target_found')==found,'model_sha256':hashlib.sha256((out/'model.json').read_bytes()).hexdigest(),'scope':'Exact input-bound finite numerical search. No-target or timeout does not prove impossibility. Prior exclusion supplied by Codex.'}
                    (out/'result.json').write_bytes(canonical(result));ref=record_bytes('search-result',canonical(result),'application/json');result['result_sha256']=ref['sha256'];result['result_ref']=ref;self.records.append(result);fresh.result(result);return span.result(json.dumps(result))
                except Exception as exc:return span.result('Error: search failed: '+type(exc).__name__+': '+str(exc))
