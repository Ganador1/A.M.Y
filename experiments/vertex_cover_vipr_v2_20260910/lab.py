"""Native finite graph comparisons with input-bound external VIPR proofs."""
import copy,hashlib,json,subprocess
from pathlib import Path
from core.atlas_tools import AtlasTools
from core.execution_evidence import evidence_span,record_event,record_bytes,canonical
from .producer import produce,normalize
from .binding import bind
ROOT=Path(__file__).resolve().parents[2]
CHECKER=ROOT/'output/amy-ablation-20260910/vipr-probe-01/viprchk'
TOOL='amy_vertex_cover_lab';TOOLS=[TOOL]

def strict_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Duplicate JSON key')
        result[key]=value
    return result

def parse(q):
    if isinstance(q,str):q=json.loads(q,object_pairs_hook=strict_object)
    if type(q) is not dict or q.get('case') not in ('base','added','removed'):raise ValueError('Declared case required')
    if set(q)!=({'case','graph','prediction'} if q['case']=='base' else {'case','edge','prediction'}):raise ValueError('Exact case schema required')
    if type(q['prediction']) is not int or not 0<=q['prediction']<=7:raise ValueError('Predict minimum cover size 0..7')
    q=copy.deepcopy(q)
    if q['case']=='base':
        q['graph']=normalize(q['graph']);n=q['graph']['n']
        if not 4<=n<=7 or not 1<=len(q['graph']['edges'])<n*(n-1)//2:raise ValueError('Base: 4..7 vertices, at least one edge and one missing edge')
    elif type(q['edge']) is not list or len(q['edge'])!=2 or any(type(i) is not int for i in q['edge']):raise ValueError('Edge is two vertex indices')
    else:q['edge']=sorted(q['edge'])
    return q

def resolve(q,records):
    if q['case']=='base':return q['graph']
    base=next((r['graph'] for r in records if r['case']=='base'),None)
    if base is None:raise ValueError('Compute base first')
    g=copy.deepcopy(base);edge=q['edge']
    if edge[0]==edge[1] or min(edge)<0 or max(edge)>=g['n']:raise ValueError('Edge outside base vertices')
    if q['case']=='added':
        if edge in g['edges']:raise ValueError('Added edge must be absent from base')
        g['edges'].append(edge)
    else:
        if edge not in g['edges']:raise ValueError('Removed edge must exist in base')
        g['edges'].remove(edge)
    return normalize(g)

def state(records):
    values={r['case']:r['minimum_cover_size'] for r in records}
    comp={'minimum_cover_by_case':values,'scope':'Exact finite labeled graphs only; no unit-distance embedding or novelty claim.'}
    ledger=[{'measurement_id':r['measurement_id'],'predicted':r['request']['prediction'],'actual':r['minimum_cover_size'],'matched':r['request']['prediction']==r['minimum_cover_size']} for r in records]
    return {'complete':set(values)=={'base','added','removed'},'comparison':comp,'prediction_ledger':ledger,
            'summary':'Finite vertex-cover comparison: '+json.dumps(comp,sort_keys=True,separators=(',',':'))}

def history_state(history):
    records=[];citations=[];failures=[]
    for r in history:
        if r['tool_name']!=TOOL:continue
        if r['result'].startswith('Error:'):failures.append(r['experiment_id']);continue
        v=json.loads(r['result'])
        if parse(r['input'])!=v['request']:raise ValueError('Receipt input changed')
        records.append(v);citations.append({'experiment_id':r['experiment_id'],'minimum_cover_size':v['minimum_cover_size'],'proof_sha256':v['proof_sha256'],'graph_sha256':v['graph_sha256']})
    return records,citations,failures

def validate(thought,history):
    records,cites,failures=history_state(history);s=state(records);a=thought.get('assessment',{})
    expected={'comparison':s['comparison'],'prediction_ledger':s['prediction_ledger'],'verified_analyses':cites,'failed_tool_experiment_ids':failures,'session_outcome':'completed'}
    errors=[]
    if not s['complete']:errors.append('All three distinct successful cases required')
    if a!=expected:errors.append('Factual assessment must exactly match retained receipts')
    if thought.get('content')!=s['summary']:errors.append('Primary report differs')
    return {'passed':not errors,'errors':errors,'session_outcome':'completed','verified_report':s['summary'] if not errors else None,
            'checked_analyses':cites,'novelty_verified':False,'scope':'Finite graph optimum and comparison; model prose unverified.'}

class LaboratoryTools(AtlasTools):
    def __init__(self,*args,output_root=None,seconds=None,**kwargs):
        super().__init__(*args,**kwargs);self.output_root=Path(output_root);self.records=[];self.attempts=[];self.receipt_history=lambda:[]
    async def run_scientific_tool(self,tool_name,tool_input,domain='mathematics'):
        with evidence_span('graph.tool',{'tool_name':tool_name,'tool_input':tool_input,'domain':domain}) as span:
            try:
                if tool_name!=TOOL or domain!='mathematics':raise ValueError('Only declared graph laboratory')
                q=parse(tool_input)
                if len(self.attempts)>=4:raise ValueError('Four computation attempts maximum')
                if q['case'] in {r['case'] for r in self.records}:raise ValueError('Case already measured')
                graph=resolve(q,self.records)
            except (ValueError,TypeError,KeyError) as e:return span.result('Error: graph contract: '+str(e))
            ident=f'g{len(self.attempts)+1:04}';out=self.output_root/ident;out.mkdir(parents=True,exist_ok=False)
            attempt={'measurement_id':ident,'case':q['case'],'request':q,'graph':graph};self.attempts.append(attempt)
            record_event('graph.prediction_registered',attempt)
            with evidence_span('graph.fresh_computation',attempt) as fresh:
                try:
                    p=produce(graph);(out/'proof.vipr').write_bytes(p['proof']);(out/'graph.json').write_bytes(canonical(graph));(out/'request.json').write_bytes(canonical(q))
                    binding=bind(p['proof'],graph)
                    cmd=[str(CHECKER),str(out/'proof.vipr')];r=subprocess.run(cmd,capture_output=True,text=True,timeout=30)
                    (out/'vipr.stdout').write_text(r.stdout);(out/'vipr.stderr').write_text(r.stderr)
                    if r.returncode or 'Successfully verified optimal value range' not in r.stdout:raise ValueError('External VIPR rejected proof')
                    ref=record_bytes('vertex-cover-proof',p['proof'],'text/plain')
                    value={'success':True,**attempt,**binding,'proof_sha256':ref['sha256'],'proof':ref,'vipr_returncode':r.returncode,
                           'vipr_binary_sha256':hashlib.sha256(CHECKER.read_bytes()).hexdigest(),'prediction_matched':q['prediction']==binding['minimum_cover_size'],
                           'attribution':'AMY chooses graph, edge and prediction; fixed Codex exhaustive producer plus input binder and external VIPR verify the finite result.'}
                    record_event('graph.external_verification',{'command':cmd,'stdout':record_bytes('vipr-stdout',r.stdout.encode(),'text/plain'),'stderr':record_bytes('vipr-stderr',r.stderr.encode(),'text/plain'),'returncode':r.returncode})
                    self.records.append(copy.deepcopy(value));value={**value,**state(self.records)}
                    (out/'result.json').write_bytes(canonical(value));fresh.result(value);return span.result(json.dumps(value))
                except Exception as e:
                    failure={**attempt,'error_type':type(e).__name__,'error':str(e)};(out/'failure.json').write_bytes(canonical(failure));fresh.result(failure)
                    return span.result('Error: graph computation: '+json.dumps(failure))
