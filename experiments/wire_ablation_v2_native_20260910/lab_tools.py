import copy
import hashlib
import json
import traceback
from pathlib import Path
from fractions import Fraction as F
from core.atlas_tools import AtlasTools
from core.execution_evidence import evidence_span, record_event, record_bytes, canonical
from experiments.wire_ablation_v2_native_20260910.engine import run
from experiments.wire_ablation_v2_native_20260910.ranking import rank

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOL = 'amy_autocorrelation_refine_lab'
RECALL = 'amy_lab_read_ledger'
TOOLS = [TOOL, RECALL]
SEED = ROOT/'experiments/autocorrelation_resilient_20260909/campaign-01/cell-09/studies/m0003/candidate.json'


def parse(text):
    def unique(items):
        out={}
        for k,v in items:
            if k in out: raise ValueError('duplicate key')
            out[k]=v
        return out
    r=json.loads(text, object_pairs_hook=unique)
    if not isinstance(r,dict) or set(r)!={'base','factor','iterations','predicted_improvement','mode'}:
        raise ValueError('exact request schema required')
    if not isinstance(r['base'],str): raise ValueError('base must be a prior measurement ID or seed')
    if type(r['factor']) is not int or r['factor'] not in (1,2): raise ValueError('factor 1 or 2')
    if type(r['iterations']) is not int or not 10<=r['iterations']<=120: raise ValueError('iterations 10..120')
    if type(r['predicted_improvement']) is not bool: raise ValueError('prospective boolean required')
    if r['mode'] not in ('all','pair_split','warm_all','ipm_all'): raise ValueError('mode all, pair_split, warm_all or ipm_all')
    return r


class LaboratoryTools(AtlasTools):
    def __init__(self,*a,output_root=None,seconds=60,**kw):
        self.output_root=Path(output_root) if output_root else HERE/'studies'
        self.seconds=seconds
        self.attempts=[]
        self.receipt_history=lambda: []
        super().__init__(*a,**kw)
        self.records=[]
        self.sources={'seed':SEED}
        self.seed_ratio=json.loads(SEED.read_text())['exact_ratio']
    async def run_scientific_tool(self,tool_name,tool_input,domain='mathematics'):
        with evidence_span('laboratory.descriptor',{'tool_name':tool_name,'tool_input':tool_input,'domain':domain}) as span:
            if tool_name==RECALL:
                if tool_input.strip()!='{}' or domain!='mathematics':
                    return span.result('Error: ledger retrieval requires {} in mathematics')
                return span.result(json.dumps({'success':True,'attempts':self.attempts,
                    'receipts':[{'experiment_id':v['experiment_id'],'success':v.get('success'), 'input':v['input'],'result':v['result']} for v in self.receipt_history() if v['tool_name']==TOOL],
                    'scope':'Original retained observations, including failures; retrieval adds no scientific certificate.'}))
            try:
                if tool_name!=TOOL or domain!='mathematics': raise ValueError('only autocorrelation mathematics tool')
                r=parse(tool_input)
                if r['base'] not in self.sources: raise ValueError('unknown base ID')
                source=self.sources[r['base']]
                if json.loads(source.read_text())['n']*r['factor']>1920: raise ValueError('maximum 1920 heights')
                if len(self.attempts)>=3: raise ValueError('maximum three computations per session')
            except (ValueError,TypeError,KeyError) as exc:
                return span.result('Error: autocorrelation contract: '+str(exc))
            ident=f'm{len(self.attempts)+1:04}'
            attempt={'measurement_id':ident,'request':copy.deepcopy(r),'status':'started'}
            self.attempts.append(attempt)
            record_event('laboratory.predictions_registered',{'measurement_id':ident,'request':r})
            out=self.output_root/ident
            with evidence_span('laboratory.fresh_search',{'request':r}) as study:
                try:
                    result=run(source,out,factor=r['factor'],seconds=self.seconds,iterations=r['iterations'],mode=r['mode'])
                except Exception as exc:
                    attempt.update(status='failed',exception_type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc())
                    out.mkdir(parents=True,exist_ok=True)
                    with (out/'failure.json').open('x') as handle:
                        json.dump(attempt,handle,indent=2)
                    record_event('laboratory.attempt_failed',attempt)
                    study.result(attempt)
                    return span.result('Error: scientific attempt failed: '+json.dumps(attempt))
                proof=json.loads((out/'candidate.json').read_text())
                ref=record_bytes('autocorrelation-witness',canonical(proof),'application/json')
                trace=record_bytes('autocorrelation-search-trace',(out/'trace.jsonl').read_bytes(),'application/x-ndjson')
                verification=record_bytes('autocorrelation-exact-verification',(out/'verification.json').read_bytes(),'application/json')
                value={'success':True,'measurement_id':ident,'request':r,'n':result['n'],
                       'exact_ratio':result['exact_ratio'],'decimal_display_only':result['decimal_display_only'],
                       'strict_improvement':result['strict_improvement'],'exact_gain':result['exact_gain'],
                       'certificate':ref,'certificate_sha256':ref['sha256'],'trace':trace,'verification':verification,
                       'prediction_matched':r['predicted_improvement']==result['strict_improvement'],
                       'elapsed_seconds':result['elapsed_seconds'],
                       'scope':'Verified feasible lower bound for C6.6; no height optimality, global record or novelty proof.',
                       'attribution':'AMY selects base, mesh refinement, iterations and prediction; Codex implements the fixed numerical search and independent exact verifier.'}
                attempt.update(status='completed',certificate_sha256=ref['sha256'])
                self.records.append(copy.deepcopy(value));self.sources[ident]=out/'candidate.json'
                value['prediction_ledger']=[{'measurement_id':v['measurement_id'],'predicted_improvement':v['request']['predicted_improvement'],
                                            'actual_improvement':v['strict_improvement'],'matched':v['prediction_matched']} for v in self.records]
                value['ranking']=rank(self.records,self.seed_ratio)
                value['attempt_ledger']=copy.deepcopy(self.attempts)
                study.result(value)
            return span.result(json.dumps(value,allow_nan=False))
