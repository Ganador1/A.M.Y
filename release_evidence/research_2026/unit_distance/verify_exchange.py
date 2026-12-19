"""Independent Cartesian radical geometry and incident-edge bitset proof check."""
import hashlib,itertools,json,math,sys
from pathlib import Path

def require(c,m):
    if not c:raise ValueError(m)
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def verify_certificate(cert,expected):
    require(set(expected)=={'pool','baseline_points'},'Input schema')
    require(cert.get('schema')=='amy.finite.unit_distance.exchange_bound.v1','Certificate schema')
    require(all(type(cert.get(k))==int for k in ('baseline_vertices','baseline_edges','pool_vertices','pool_edges')),'Integer summary fields')
    points=expected['pool'];base=expected['baseline_points']
    require(1<=len(points)<=1000 and 4<=len(base)<=100,'Finite scope bound')
    require(all(type(p)==list and len(p)==4 and all(type(x)==int for x in p) for p in points+base),'Exact coordinate types')
    require(len({tuple(p) for p in points})==len(points) and len({tuple(p) for p in base})==len(base),'Duplicate points')
    require(all(p in points for p in base),'Baseline outside pool')
    edges=[]
    for i,j in itertools.combinations(range(len(points)),2):
        a,b,c,d=[points[i][t]-points[j][t] for t in range(4)];A=12*a+6*b+10*c+5*d;B=6*b+5*d;C=2*c+d
        if A*A+33*d*d+3*B*B+11*C*C==144 and -A*d+B*C==0:edges.append((i,j))
    inside=[points.index(p) for p in base];iset=set(inside);outside=sorted(set(range(len(points)))-iset);require(len(outside)>=4,'At least four outside candidates');internal=[(i,j) for i,j in edges if i in iset and j in iset]
    # Edge unions count every deleted base edge once, unlike the producer's degree subtraction formula.
    incident={i:0 for i in inside}
    for index,(i,j) in enumerate(internal):incident[i]|=1<<index;incident[j]|=1<<index
    outside_degrees={i:0 for i in outside};outer=set()
    for i,j in edges:
        if i in iset and j not in iset:outside_degrees[j]+=1
        elif j in iset and i not in iset:outside_degrees[i]+=1
        elif i not in iset and j not in iset:outer.add((i,j))
    require(cert['input_sha256']==hashlib.sha256(canonical(expected)).hexdigest(),'Input digest mismatch')
    require((cert['baseline_vertices'],cert['baseline_edges'],cert['pool_vertices'],cert['pool_edges'])==(len(inside),len(internal),len(points),len(edges)),'Geometry summary differs')
    require(len(cert['rows'])==4 and [r['removed_and_added'] for r in cert['rows']]==[1,2,3,4],'Coverage rows')
    checks=[]
    for row in cert['rows']:
        require(all(type(row.get(key))==int for key in ('removed_and_added','removal_subsets_checked','minimum_edges_lost','added_edges_upper_bound','net_gain_upper_bound','resulting_edges_upper_bound')) and type(row.get('strict_improvement_excluded'))==bool,'Row field types')
        k=row['removed_and_added'];minimum=len(internal)+1
        for subset in itertools.combinations(inside,k):
            mask=0
            for i in subset:mask|=incident[i]
            minimum=min(minimum,mask.bit_count())
        if k==2:
            upper=0
            for x in range(len(outside)):
                for y in range(x+1,len(outside)):
                    a,b=outside[x],outside[y];upper=max(upper,outside_degrees[a]+outside_degrees[b]+int((a,b) in outer))
        else:upper=sum(sorted(outside_degrees.values(),reverse=True)[:k])+math.comb(k,2)
        witness=row['minimum_loss_witness'];require(len(witness)==k and len(set(witness))==k and all(i in iset for i in witness),'Loss witness indices')
        mask=0
        for i in witness:mask|=incident[i]
        require(mask.bit_count()==minimum==row['minimum_edges_lost'],'Loss bound/witness mismatch')
        require(row['removal_subsets_checked']==math.comb(len(inside),k),'Subset coverage mismatch')
        require((row['added_edges_upper_bound'],row['net_gain_upper_bound'],row['resulting_edges_upper_bound'],row['strict_improvement_excluded'])==(upper,upper-minimum,len(internal)+upper-minimum,upper<=minimum),'Gain bound differs')
        checks.append({'k':k,'minimum_loss':minimum,'addition_upper':upper,'gain_upper':upper-minimum,'strict_improvement_excluded':upper<=minimum})
    return {'valid':True,'baseline_edges':len(internal),'pool_vertices':len(points),'geometry_pairs_checked':math.comb(len(points),2),'rows':checks,'scope':'Exact finite neighborhood bound only; not global optimality, external human review or scientific novelty.'}
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('certificate.json and expected input.json required')
    print(json.dumps(verify_certificate(json.loads(Path(sys.argv[1]).read_text()),json.loads(Path(sys.argv[2]).read_text()))))
