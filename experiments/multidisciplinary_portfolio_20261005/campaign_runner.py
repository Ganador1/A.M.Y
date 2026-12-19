"""Explicitly launched portfolio runs with fresh outputs and retained evidence.

No output file, client, credential, or network is touched on import. Old campaigns
are never resumed implicitly. A hash chain establishes local consistency only.
"""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import platform
from importlib import metadata
import os
from pathlib import Path
import signal
import time
import uuid

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
MODEL='deepseek-v4.1-flash:cloud'
PROFILES={'focused':['hypothesis']*4+['ssh']*3+['geometry']*3,
          'multidisciplinary':['hypothesis','difference','autocorrelation','geometry','geometry','ssh','ssh','h6','li2','biology']}

def utc(): return datetime.now(timezone.utc).isoformat(timespec='milliseconds')
def canonical(value):
    def default(x):
        if isinstance(x,Fraction): return str(x)
        raise TypeError('non-JSON record value')
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False,default=default).encode()
def sha(value):return hashlib.sha256(canonical(value)).hexdigest()
def atomic(path,value):
    data=canonical(value)+b'\n';temp=path.with_name(path.name+'.tmp')
    with temp.open('wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    os.replace(temp,path)

class Campaign:
    def __init__(self,path,profile,cycles,request_timeout=660):
        if profile not in PROFILES or type(cycles) is not int or not 1<=cycles<=500:
            raise ValueError('invalid profile/cycle budget')
        if not 0<request_timeout<=900:raise ValueError('invalid request timeout')
        self.path=Path(path).resolve();self.path.mkdir(parents=True,exist_ok=False)
        self.run_id=str(uuid.uuid4());self.profile=profile;self.cycles=cycles
        self.request_timeout=request_timeout;self.stop=asyncio.Event();self.state='RUNNING'
        self.assessment_lock=asyncio.Lock();self.active=set();self.completed={str(i):0 for i in range(len(PROFILES[profile]))}
        self.counts={k:0 for k in ['client_calls_started','client_calls_returned','client_calls_failed',
            'client_calls_cancelled','cycles_finished','cycles_cancelled','rejected_candidates','safety_blocks',
            'verified_finite_candidates','hypotheses_retained','duplicate_hypotheses','record_improvements',
            'candidate_proposals','candidates_evaluated','duplicate_candidates','numerical_observations','first_observations']}
        self.best={};self.incumbents={};self.seen_candidates={};self.assessments=[];self.hypotheses=set();self.seq=0;self.tail='0'*64;self.started=utc()
        sources={}
        paths=list(HERE.glob('*.py'))+[ROOT/'core/scientific_certificate_checks.py',
            ROOT/'core/ollama_client.py',ROOT/'core/safety_kernel.py',ROOT/'sandbox/validator.py',
            ROOT/'atlas/app/ssh_spectral_certificate.py',ROOT/'atlas/app/ssh_certificate_tool.py',
            ROOT/'atlas/app/ssh_column_witness.py',ROOT/'atlas/app/population_selection_certificate.py',
            ROOT/'atlas/app/population_selection_verifier.py',
            ROOT/'experiments/autocorrelation_exact_20260906/verifier.py',
            ROOT/'release_evidence/autocorrelation/candidate.json']
        for p in paths:
            data=p.read_bytes();rel=str(p.relative_to(ROOT));h=hashlib.sha256(data).hexdigest()
            dest=self.path/'sources'/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
            sources[rel]=h
        self.sources=sources
        from .candidate_contracts import protocol
        self.protocol={'schema':'amy.portfolio.protocol.v3','domains':{d:protocol(d) for d in sorted(set(PROFILES[profile]))},
                       'source_hashes':sources,'assurance':'finite verification or numerical consistency; novelty unverified'}
        self.protocol_hash=sha(self.protocol)
        atomic(self.path/'protocol.json',self.protocol)
        atomic(self.path/'control.json',{'schema':'amy.portfolio.control.v2','run_id':self.run_id,'profile':profile})
        versions={'python':platform.python_version()}
        for package in ('numpy','scipy','pyscf'):
            try:versions[package]=metadata.version(package)
            except metadata.PackageNotFoundError:versions[package]=None
        self.emit('run_started',{'protocol_sha256':self.protocol_hash,'versions':versions,'profile':profile,'cycles_per_agent':cycles,'model':MODEL,'sources':sources,
            'assurance':{'authenticated':False,'novelty_verified':False,'scientific_truth_verified':False}})
        self.checkpoint()

    def emit(self,kind,payload):
        event={'schema':'amy.portfolio.event.v2','run_id':self.run_id,'seq':self.seq,
               'previous_hash':self.tail,'time_utc':utc(),'kind':kind,'payload':payload}
        digest=sha(event);event['hash']=digest
        with (self.path/'events.jsonl').open('ab') as f:
            f.write(canonical(event)+b'\n');f.flush();os.fsync(f.fileno())
        self.seq+=1;self.tail=digest
        return digest

    def checkpoint(self):
        state={'schema':'amy.portfolio.status.v2','run_id':self.run_id,'status':self.state,
               'started_at_utc':self.started,'updated_at_utc':utc(),'active_streams':len(self.active),
               'cycles_finished_by_agent':self.completed,'counts':self.counts,'leaderboard':self.best,
               'prior_incumbents':self.incumbents,'assessment_categories':{k:sum(e['classification']==k for e in self.assessments)
                    for k in ('prior_incumbent','verified_finite','numerical_observation','hypothesis','duplicate','error')},
               'protocol_sha256':self.protocol_hash,
               'journal_events':self.seq,'journal_tail':self.tail,'novelty_verified_count':0,
               'provider_http_attempts':None,
               'counter_note':'client_calls are logical client invocations, not hidden provider HTTP retries'}
        atomic(self.path/'checkpoint.json',state);atomic(self.path/'status.json',state)
        atomic(self.path/'leaderboard.json',{'schema':'amy.portfolio.leaderboard.v3','run_id':self.run_id,
            'protocol_sha256':self.protocol_hash,'prior_incumbents':self.incumbents,'observed':self.best,
            'assessments':self.assessments,'counts':self.counts,'novelty_verified':False})

    def request_stop(self,reason):
        if self.stop.is_set():return
        self.state='STOPPING';self.stop.set();self.emit('stop_requested',{'reason':reason});self.checkpoint()

    async def ask(self,client,prompt,temp,agent,cycle):
        if self.stop.is_set():raise asyncio.CancelledError
        self.counts['client_calls_started']+=1
        self.emit('request_started',{'agent':agent,'cycle':cycle,'prompt':prompt,'temperature':temp,'model':MODEL})
        task=asyncio.create_task(client.chat(model=MODEL,messages=[{'role':'user','content':prompt}],
            temperature=temp,max_tokens=65536,think=True,num_ctx=131072))
        stopper=asyncio.create_task(self.stop.wait())
        try:
            done,_=await asyncio.wait([task,stopper],timeout=self.request_timeout,return_when=asyncio.FIRST_COMPLETED)
            if self.stop.is_set():
                self.counts['client_calls_cancelled']+=1
                self.emit('request_cancelled',{'agent':agent,'cycle':cycle,'reason':'stop_requested'})
                raise asyncio.CancelledError
            if task not in done:raise TimeoutError('logical client call exceeded wall-clock budget')
            result=task.result();self.counts['client_calls_returned']+=1
            self.emit('response_received',{'agent':agent,'cycle':cycle,'response':result})
            return result
        except asyncio.CancelledError:raise
        except Exception as exc:
            self.counts['client_calls_failed']+=1
            self.emit('request_failed',{'agent':agent,'cycle':cycle,'error_type':type(exc).__name__})
            raise
        finally:
            for pending in (task,stopper):
                if not pending.done():pending.cancel()
            await asyncio.gather(task,stopper,return_exceptions=True)

    def retain(self,agent,cycle,domain,result,proposal=None):
        from .candidate_ledger import retain
        return retain(self,agent,cycle,domain,result,proposal)

    def pin_incumbent(self,domain,proposal):
        """Explicit finite prior, verified under this run's protocol; never a discovery."""
        from .candidate_ledger import retain
        result=evaluate(domain,canonical(proposal).decode())
        entry=retain(self,None,None,domain,result,proposal,prior=True)
        if entry['classification']!='prior_incumbent':raise ValueError('incumbent rejected')
        self.checkpoint()
        return entry

    async def worker(self,client,agent,domain):
        self.active.add(agent)
        try:
            for cycle in range(self.cycles):
                if self.stop.is_set():break
                cancelled=False;stage='request'
                try:
                    _,prompt,temp=make_prompt(domain,agent,cycle,{**self.incumbents,**self.best})
                    response=await self.ask(client,prompt,temp,agent,cycle)
                    stage='format'
                    text=response.get('message',{}).get('content','')
                    if not isinstance(text,str) or not text.strip():raise ValueError('empty final response')
                    # The final answer alone is the input contract; thinking prose is never parsed.
                    from .guardrails import check_agent_safety
                    safe,reason=check_agent_safety(text,is_code=False,agent_id=agent)
                    if not safe:
                        self.counts['safety_blocks']+=1
                        self.retain(agent,cycle,domain,{'valid':False,'reason':reason})
                    else:
                        # Finite calculations finish before shutdown; keep heartbeat responsive.
                        from .candidate_contracts import parse_proposal
                        from .candidate_ledger import duplicate
                        self.counts['candidate_proposals']+=1
                        proposal=parse_proposal(domain,text)
                        # Serialize the short finite assessment boundary so concurrent
                        # streams cannot evaluate the same candidate before it is recorded.
                        async with self.assessment_lock:
                            if not duplicate(self,agent,cycle,domain,proposal):
                                stage='evaluation'
                                self.counts['candidates_evaluated']+=1
                                result=await asyncio.to_thread(evaluate,domain,text)
                                self.retain(agent,cycle,domain,result,proposal)
                except asyncio.CancelledError:
                    cancelled=True
                    self.counts['cycles_cancelled']+=1
                    break
                except Exception as exc:
                    self.counts['rejected_candidates']+=1
                    failure={'agent':agent,'cycle':cycle,'domain':domain,'classification':'error',
                        'error_type':type(exc).__name__,'error_stage':stage,'reason':str(exc),'protocol_sha256':self.protocol_hash}
                    self.emit('cycle_failed',failure);self.assessments.append(failure)
                finally:
                    if not cancelled:
                        self.completed[str(agent)]+=1
                        self.counts['cycles_finished']+=1
                        t_now = datetime.now().strftime("%H:%M:%S")
                        total_expected = len(self.completed) * self.cycles
                        print(f"[{t_now}] [Agent {agent:02d}: {domain:<11}] Cycle {cycle+1:02d}/{self.cycles:02d} done | "
                              f"Finished: {self.counts['cycles_finished']:03d}/{total_expected:03d} | "
                              f"Evaluated: {self.counts['candidates_evaluated']} | "
                              f"Hypotheses: {self.counts['hypotheses_retained']}", flush=True)
                    self.checkpoint()
        finally:self.active.discard(agent);self.checkpoint()

    async def heartbeat(self):
        invalid_seen=None
        while self.state in ('RUNNING','STOPPING'):
            path=self.path/'stop.request.json'
            if path.exists() and not self.stop.is_set():
                try:
                    data=path.read_bytes()
                    if len(data)>4096:raise ValueError('oversized stop request')
                    request=json.loads(data)
                    if request.get('run_id')!=self.run_id:raise ValueError('stop request belongs to a different run')
                    self.request_stop('matching cooperative stop request')
                except (ValueError,TypeError,AttributeError) as exc:
                    if str(exc)!=invalid_seen:self.emit('invalid_stop_request',{'error':str(exc)});invalid_seen=str(exc)
            self.checkpoint();await asyncio.sleep(.5)

    def seed_priors(self):
        # Predeclared controls from the audited pilot; not model discoveries.
        priors={'geometry':[[a,b] for a in range(4) for b in range(4)],
                'ssh':['1','1/10']*10+['1'],'autocorrelation':[[0,0]]}
        for domain in sorted(set(PROFILES[self.profile])):
            if domain in priors:self.pin_incumbent(domain,priors[domain])

    async def run(self,client):
        hb=asyncio.create_task(self.heartbeat());workers=[]
        try:
            self.seed_priors()
            workers=[asyncio.create_task(self.worker(client,i,d)) for i,d in enumerate(PROFILES[self.profile])]
            group=asyncio.gather(*workers)
            done,_=await asyncio.wait([group,hb],return_when=asyncio.FIRST_COMPLETED)
            if hb in done:
                await hb
                raise RuntimeError('heartbeat ended before workers')
            await group
            self.state='STOPPED' if self.stop.is_set() else 'COMPLETED'
        except BaseException:
            self.stop.set()
            self.state='FAILED'
            for t in workers:t.cancel()
            await asyncio.gather(*workers,return_exceptions=True)
            raise
        finally:
            hb.cancel();await asyncio.gather(hb,return_exceptions=True)
            try:await client.close()
            finally:
                changed=[]
                for rel,expected in self.sources.items():
                    try:actual=hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()
                    except OSError:actual=None
                    if actual!=expected:changed.append(rel)
                if changed:
                    self.state='FAILED'
                    self.emit('source_changed_during_run',{'paths':changed})
                self.emit('run_finished',{'status':self.state,'counts':self.counts})
                self.checkpoint()


def make_prompt(domain,agent,cycle,best=None):
    best=best or {}
    if domain=='hypothesis':
        from .domain_p_vs_np import build_p_vs_np_prompt
        return build_p_vs_np_prompt(cycle,[],[])
    if domain=='geometry':
        from .domain_discrete_geometry import build_discrete_geom_prompt
        return build_discrete_geom_prompt(agent,best.get('geometry:n=16',{}).get('score'),16)
    if domain=='ssh':
        from .domain_quantum_physics import build_quantum_physics_prompt
        return build_quantum_physics_prompt(agent,Fraction(best.get('ssh:22-sites:max-t=1',{}).get('score','0')))
    if domain in ('h6','li2'):
        from .domain_quantum_chemistry import build_quantum_chemistry_prompt
        return build_quantum_chemistry_prompt(int(domain=='li2'),0)
    if domain=='biology':
        from .domain_theoretical_biology import build_biology_prompt
        return build_biology_prompt(0)
    if domain=='difference':
        from .domain_additive_combinatorics import build_diff_basis_prompt
        return build_diff_basis_prompt(20,21)
    if domain=='autocorrelation':
        from .candidate_contracts import autocorrelation_baseline
        doc=autocorrelation_baseline()
        return ('Pinned rational autocorrelation perturbation',
            f'Propose at most 6 pairs [index,integer_delta] for a pinned {doc["n"]}-cell rational '
            f'step-function witness; use distinct zero-based indices in [0,{doc["n"]-1}], delta is in [-2,2] units of 1/{doc["snap_denom"]}. '
            'The full input and exact verification will be retained. Return only the JSON array. '
            'Pinned baseline heights: '+json.dumps(doc['heights_over_denom']),.5)
    raise ValueError('unsupported domain')


def evaluate(domain,text):
    from .candidate_contracts import parse_proposal
    proposal=parse_proposal(domain,text)
    if domain=='hypothesis':
        from .domain_p_vs_np import audit_p_vs_np_discovery
        retained,message,details=audit_p_vs_np_discovery(proposal)
        return {'valid':False,'retained':retained,'classification':'unverified_hypothesis','message':message,'details':details}
    if domain=='geometry':
        from .domain_discrete_geometry import verify_unit_distance_graph
        result=verify_unit_distance_graph(proposal)
        if result['valid']:result.update(score=str(result['n_edges']),comparison_key=f'geometry:n={result["n_vertices"]}')
        return result
    if domain=='ssh':
        from .domain_quantum_physics import evaluate_ssh_chain
        valid,score,details=evaluate_ssh_chain(proposal)
        return {'valid':valid,'score':str(score),'score_upper':details.get('normalized_gap_squared_upper'),
                'comparison_key':'ssh:22-sites:max-t=1','details':details}
    if domain=='biology':
        from .domain_theoretical_biology import evaluate_population_selection
        d=proposal
        if not isinstance(d,dict) or set(d)-{'p0','wAA','wAa','waa','rationale'}:raise ValueError('unsupported biology input')
        result=evaluate_population_selection(*(d[k] for k in ('p0','wAA','wAa','waa')))
        if result['valid']:result.update(score=str(abs(Fraction(result['delta_p']))),comparison_key='biology:finite-4-generation-shift')
        return result
    if domain in ('h6','li2'):
        from .domain_quantum_chemistry import evaluate_h6_ring,evaluate_li2_dimer
        d=proposal;key='delta' if domain=='h6' else 'bond_length'
        if not isinstance(d,dict) or set(d)-{key,'rationale'}:raise ValueError('unsupported chemistry input')
        result=(evaluate_h6_ring if domain=='h6' else evaluate_li2_dimer)(d[key])
        if result['valid']:result.update(score=str(-Fraction(str(result['energy_hartree']))),comparison_key=domain+':RHF:sto-3g')
        return result
    if domain=='difference':
        from .domain_additive_combinatorics import verify_difference_basis
        result=verify_difference_basis(proposal,20)
        if result['valid']:result.update(score=str(-result['k']),comparison_key='difference:n=20',optimality_verified=False)
        return result
    if domain=='autocorrelation':
        from experiments.autocorrelation_exact_20260906.verifier import parse_function,evaluate_function,verify_document
        from .candidate_contracts import autocorrelation_baseline
        doc=autocorrelation_baseline()
        baseline_hash=sha(doc);baseline=verify_document(doc)['exact_ratio'];pairs=proposal
        if not isinstance(pairs,list) or not 1<=len(pairs)<=6:raise ValueError('expected 1..6 perturbations')
        values=[Fraction(x) for x in doc['heights_over_denom']]
        for pair in pairs:
            if not isinstance(pair,list) or len(pair)!=2 or any(type(x) is not int for x in pair):raise ValueError('integer perturbations required')
            i,delta=pair
            if not 0<=i<len(values) or not -2<=delta<=2:raise ValueError('perturbation outside declared budget')
            values[i]+=Fraction(delta,doc['snap_denom'])
        if min(values)<0:raise ValueError('negative function height')
        doc['heights_over_denom']=[str(x) for x in values]
        z,denom,width=parse_function(doc);checked=evaluate_function(z,denom,width)
        doc['exact_ratio']=str(checked['exact_ratio']);doc['float_display_only']=float(checked['exact_ratio'])
        verify_document(doc)
        return {'valid':True,'score':str(checked['exact_ratio']),'comparison_key':'autocorrelation:pinned-release-witness',
                'baseline_sha256':baseline_hash,'baseline_ratio':str(baseline),'candidate':doc,
                'improves_pinned_baseline':checked['exact_ratio']>baseline,'verification':checked,'novelty_verified':False}
    raise ValueError('unsupported domain')


def cli(profile):
    parser=argparse.ArgumentParser(description='New evidence-preserving portfolio run; never modifies historical runs')
    parser.add_argument('cycles',type=int,nargs='?',default=1)
    parser.add_argument('--output-dir',type=Path,required=True,help='New directory; existing directories are rejected')
    parser.add_argument('--allow-llm',action='store_true',help='Explicitly authorize external model calls for this new run')
    args=parser.parse_args()
    if not args.allow_llm:parser.error('--allow-llm is required; no client or credential has been loaded')
    async def main():
        campaign=Campaign(args.output_dir,profile,args.cycles)
        from core.ollama_client import OllamaCloudClient
        try:
            client=OllamaCloudClient({'provider':'ollama_cloud','base_url':'https://ollama.com/api',
                                      'max_concurrency':10,'read_timeout':300,'total_timeout':600})
        except Exception as exc:
            campaign.state='FAILED'
            campaign.emit('startup_failed',{'error_type':type(exc).__name__})
            campaign.checkpoint()
            raise
        loop=asyncio.get_running_loop()
        for sig in (signal.SIGINT,signal.SIGTERM):
            loop.add_signal_handler(sig,campaign.request_stop,sig.name)
        await campaign.run(client)
    asyncio.run(main())
