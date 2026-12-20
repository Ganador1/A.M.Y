"""Direct finite-neighborhood certificate. No optimizer or LLM invoked."""
import hashlib,itertools,json,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];sys.path.insert(0,str(ROOT))
from core.execution_evidence import EvidenceRun,canonical,record_event,verify_run

def construct(source):
    points=source['pool'];old={tuple(p) for p in source['baseline']['points']};inside=[i for i,p in enumerate(points) if tuple(p) in old];outside=sorted(set(range(len(points)))-set(inside));edges={tuple(e) for e in source['pool_edges']}
    deg={i:sum(tuple(sorted((i,j))) in edges for j in inside if j!=i) for i in range(len(points))};e0=sum(deg[i] for i in inside)//2;rows=[]
    for k in (1,2,3,4):
        best=None;witness=None;tested=0
        for rem in itertools.combinations(inside,k):
            loss=sum(deg[i] for i in rem)-sum(tuple(sorted(e)) in edges for e in itertools.combinations(rem,2));tested+=1
            if best is None or loss<best:best=loss;witness=list(rem)
        if k==2:upper=max(deg[a]+deg[b]+((a,b) in edges) for a,b in itertools.combinations(outside,2));method='all outside pairs: degree-to-base sum plus pair adjacency'
        else:upper=sum(sorted((deg[i] for i in outside),reverse=True)[:k])+k*(k-1)//2;method='top k degrees-to-base plus choose(k,2)'
        rows.append({'removed_and_added':k,'removal_subsets_checked':tested,'minimum_edges_lost':best,'minimum_loss_witness':witness,'added_edges_upper_bound':upper,'upper_method':method,'net_gain_upper_bound':upper-best,'resulting_edges_upper_bound':e0+upper-best,'strict_improvement_excluded':upper<=best})
    expected={'pool':points,'baseline_points':source['baseline']['points']}
    return expected,{'schema':'amy.finite.unit_distance.exchange_bound.v1','input_sha256':hashlib.sha256(canonical(expected)).hexdigest(),'baseline_vertices':len(inside),'baseline_edges':e0,'pool_vertices':len(points),'pool_edges':len(edges),'rows':rows,
                     'derivation':'E(new)=E(base)-lost(R)+sum(deg_base(a),a in A)+E(A)-E(A,R). Drop nonnegative E(A,R) for an upper bound.',
                     'scope':'Exactly k distinct removals from this fixed baseline and k distinct additions from this finite pool outside it. No other coordinates, intermediate relocations, global optimum or novelty claim.'}
def main():
    plan=json.loads((HERE/'plan.json').read_text())
    for name,digest in plan['source_sha256'].items():
        if hashlib.sha256(Path(name).read_bytes()).hexdigest()!=digest:raise ValueError('Source changed')
    out=HERE/'run-01';out.mkdir(exist_ok=False);source=json.loads(Path(plan['source']).read_text());start=time.monotonic()
    e=EvidenceRun(out/'evidence',metadata=plan,source_paths=[Path(p) for p in plan['source_sha256']]+[HERE/'plan.json'])
    with e.activate():
        record_event('exchange.problem_registered',plan);expected,c=construct(source)
        (out/'input.json').write_bytes(canonical(expected));(out/'certificate.json').write_bytes(canonical(c));record_event('exchange.bound_certificate',c)
        from experiments.unit_distance_exchange_bound_20260910.verify import verify_certificate
        check=verify_certificate(c,expected);record_event('exchange.independent_check',check)
    seal=e.seal();result={'certificate_sha256':hashlib.sha256((out/'certificate.json').read_bytes()).hexdigest(),'root':seal['root_sha256'],'integrity_verified':verify_run(e.path,expected_root=seal['root_sha256'])['integrity_verified'],'verification':check,'elapsed_seconds':time.monotonic()-start,'actor':'Codex direct exact finite analysis; not an AMY-selected run'}
    (out/'result.json').write_bytes(canonical(result));print(json.dumps(result),flush=True)
if __name__=='__main__':main()
