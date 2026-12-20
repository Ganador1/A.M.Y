"""Standalone integer verifier for forced-lift contradiction certificates."""
import hashlib,json,sys
from pathlib import Path

def ensure(ok,why):
    if not ok:raise ValueError(why)

def witness_terms(basis,step,difference):
    # Lookup lifted coordinates rather than replaying the producer's all-pair loop.
    positions={}
    for index,point in enumerate(basis):
        for value in (0,1):positions.setdefault(point+value*step,[]).append((index,value))
    result=set()
    for coordinate,lefts in positions.items():
        for i,a in lefts:
            for j,b in positions.get(coordinate+difference,[]):
                if i!=j:result.add(tuple(sorted(((i,a),(j,b)))))
    return sorted(result)

def verify(data):
    basis=data['basis'];step=data['step'];target=data['target']
    ensure(isinstance(basis,list) and 1<=len(basis)<=500 and all(type(x) is int and 0<=x<=10**9 for x in basis),'bounded integer basis')
    ensure(sorted(set(basis))==basis,'sorted distinct basis')
    ensure(type(step) is int and 0<step<=10**9 and type(target) is int and 1<=target<=10**6,'step/target')
    trace=data['trace'];ensure(isinstance(trace,list) and len(trace)<=len(basis),'bounded trace')
    assigned={}
    for row in trace:
        ensure(set(row)=={'difference','forced_index','forced_value','remaining_witnesses'},'trace schema')
        d,i,v,count=[row[k] for k in ('difference','forced_index','forced_value','remaining_witnesses')]
        ensure(all(type(x) is int for x in (d,i,v,count)) and 1<=d<=target and 0<=i<len(basis) and v in (0,1),'trace values')
        ensure(i not in assigned,'reassigned index')
        available=[t for t in witness_terms(basis,step,d) if all(j not in assigned or assigned[j]==b for j,b in t)]
        ensure(available and len(available)==count,'remaining witness count')
        ensure(all((i,v) in t for t in available),'forced literal does not follow')
        assigned[i]=v
    d=data['contradiction_difference'];ensure(type(d) is int and 1<=d<=target,'contradiction outside required interval')
    terms=witness_terms(basis,step,d)
    ensure(not any(all(j not in assigned or assigned[j]==b for j,b in t) for t in terms),'contradiction still has a possible witness')
    return {'verified':True,'forced_steps':len(trace),'contradiction_difference':d,
        'basis_size':len(basis),'binary_assignments_excluded':str(2**len(basis)),
        'claim':f'For every binary lift of these {len(basis)} labeled integers by step {step}, at least one integer in 1..{target} is missing from the positive differences.',
        'scope':'Exact finite implication certificate for this explicit family only; no claim about other bases or general record optimality.',
        'verifier_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}

if __name__=='__main__':
    p=Path(sys.argv[1]);result=verify(json.loads(p.read_text()));result['certificate_sha256']=hashlib.sha256(p.read_bytes()).hexdigest();print(json.dumps(result,indent=2))
