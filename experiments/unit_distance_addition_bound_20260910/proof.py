"""Integer branch certificate for a weighted four-vertex induced-edge upper bound."""
import hashlib,itertools,json,time

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def produce(problem,threshold=21,max_nodes=300000,seconds=60):
    pool=problem['pool'];inside={i for i,p in enumerate(pool) if p in problem['baseline']['points']};edges={tuple(e) for e in problem['pool_edges']}
    weights={i:sum(tuple(sorted((i,j))) in edges for j in inside) for i in range(len(pool)) if i not in inside};order=sorted(weights,key=lambda i:(-weights[i],i));nodes=0;leaves=0;deadline=time.monotonic()+seconds
    def visit(chosen,start,score):
        nonlocal nodes,leaves
        nodes+=1
        if nodes>max_nodes or time.monotonic()>deadline:raise TimeoutError('Declared certificate generation budget')
        need=4-len(chosen);remaining=order[start:]
        bonus=sorted((weights[v]+sum(tuple(sorted((u,v))) in edges for u in chosen) for v in remaining),reverse=True)
        upper=score+sum(bonus[:need])+need*(need-1)//2
        if upper<=threshold:leaves+=1;return {'upper':upper}
        if need==0:raise ValueError('Counterexample: '+json.dumps(chosen))
        children=[]
        for pos in range(start,len(order)-need+1):
            v=order[pos];children.append(visit(chosen+[v],pos+1,score+weights[v]+sum(tuple(sorted((u,v))) in edges for u in chosen)))
        return {'children':children}
    tree=visit([],0,0)
    expected={'pool':pool,'baseline_points':problem['baseline']['points']}
    return {'schema':'amy.weighted.four.addition.bound.v1','input_sha256':hashlib.sha256(canonical(expected)).hexdigest(),'threshold':threshold,'subset_size':4,'ordering':order,'nodes':nodes,'leaves':leaves,'proof':tree,
            'scope':'For four distinct points outside this fixed baseline and inside this pool, sum of base degrees plus induced edges is at most threshold. This is not a claim about arbitrary planar points.'}
