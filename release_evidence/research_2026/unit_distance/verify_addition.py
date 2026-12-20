"""Independent proof-tree coverage and exact weighted-subset inequality verifier."""
import hashlib,json
from itertools import combinations

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def require(c,m):
    if not c:raise ValueError(m)
def geometry(points):
    edges=set()
    require(len({tuple(p) for p in points})==len(points),'Unique pool points required')
    require(all(type(p)==list and len(p)==4 and all(type(v)==int for v in p) for p in points),'Exact coordinates required')
    for a,b in combinations(range(len(points)),2):
        x,y,z,w=[points[a][i]-points[b][i] for i in range(4)];A=12*x+6*y+10*z+5*w;B=6*y+5*w;C=2*z+w
        if A*A+33*w*w+3*B*B+11*C*C==144 and -A*w+B*C==0:edges.add((a,b))
    return edges

def verify(cert,expected):
    require(cert['schema']=='amy.weighted.four.addition.bound.v1' and cert['subset_size']==4,'Certificate profile')
    require(type(cert['threshold'])==int and 0<=cert['threshold']<=100,'Bound type')
    require(cert['input_sha256']==hashlib.sha256(canonical(expected)).hexdigest(),'Input commitment mismatch')
    pool=expected['pool'];base=expected['baseline_points'];require(all(p in pool for p in base) and len({tuple(p) for p in base})==len(base),'Baseline indices')
    edges=geometry(pool);inside={pool.index(p) for p in base};outside=set(range(len(pool)))-inside
    weights={v:sum((min(u,v),max(u,v)) in edges for u in inside) for v in outside};ordering=sorted(outside,key=lambda v:(-weights[v],v));require(cert['ordering']==ordering,'Ordering mismatch');require(len(outside)>=4,'Four exterior points required')
    count=0;leaves=0
    def walk(node,prefix,first):
        nonlocal count,leaves
        count+=1;require(count<=300000,'Proof too large');need=4-len(prefix);require(type(node)==dict,'Proof node type')
        if set(node)=={'upper'}:
            score=sum(weights[v] for v in prefix)+sum((min(a,b),max(a,b)) in edges for a,b in combinations(prefix,2))
            terms=[weights[v]+sum((min(v,u),max(v,u)) in edges for u in prefix) for v in ordering[first:]]
            bound=score+sum(sorted(terms,reverse=True)[:need])+need*(need-1)//2
            require(type(node['upper'])==int and node['upper']==bound and bound<=cert['threshold'],'Invalid pruning inequality');leaves+=1
        else:
            require(set(node)=={'children'} and need>0 and type(node['children'])==list,'Branch node schema')
            choices=list(range(first,len(ordering)-need+1));require(len(node['children'])==len(choices),'Omitted or extra branch')
            for child,pos in zip(node['children'],choices):walk(child,prefix+[ordering[pos]],pos+1)
    walk(cert['proof'],[],0);require((cert['nodes'],cert['leaves'])==(count,leaves),'Proof coverage counts')
    return {'valid':True,'threshold':cert['threshold'],'nodes':count,'leaves':leaves,'outside_vertices':len(outside),'subsets_covered':len(outside)*(len(outside)-1)*(len(outside)-2)*(len(outside)-3)//24,'scope':'Exact finite weighted-addition upper bound; combine only with a verified removal bound for the same input.'}
