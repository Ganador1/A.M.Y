"""Finite vertex-cover optimization with an explicit VIPR branch proof.

Exhaustive search is deliberately bounded to eight vertices. This is a proof
producer for an existing problem, not a new algorithm or a SCIP integration.
"""
import hashlib,itertools,json
from pathlib import Path

def normalize(request):
    if not isinstance(request,dict) or set(request)!={'n','edges'}:raise ValueError('Exact graph schema required')
    n=request['n']
    if type(n) is not int or not 1<=n<=8:raise ValueError('n must be integer 1..8')
    if not isinstance(request['edges'],list) or len(request['edges'])>28:raise ValueError('Bounded edge list required')
    edges=[]
    for e in request['edges']:
        if not isinstance(e,list) or len(e)!=2 or any(type(x) is not int or not 0<=x<n for x in e) or e[0]==e[1]:raise ValueError('Simple graph edge required')
        edges.append(tuple(sorted(e)))
    if len(set(edges))!=len(edges):raise ValueError('Duplicate edge')
    return {'n':n,'edges':[list(e) for e in sorted(edges)]}

def produce(request):
    graph=normalize(request);n=graph['n'];edges=graph['edges']
    best=None
    for k in range(n+1):
        for subset in itertools.combinations(range(n),k):
            cover=set(subset)
            if all(u in cover or v in cover for u,v in edges):best=list(subset);break
        if best is not None:break
    objective=' '.join([str(n),*[f'{i} 1' for i in range(n)]])
    constraints=[]
    for i in range(n):constraints.extend([f'lo{i} G 0 1 {i} 1',f'hi{i} L 1 1 {i} 1'])
    constraints.extend(f'e{j} G 1 2 {u} 1 {v} 1' for j,(u,v) in enumerate(edges))
    m=len(constraints);derived=[]
    def add(statement,reason):
        idx=m+len(derived);derived.append(f'd{idx} {statement} {{ {reason} }} -1');return idx
    def branch(depth,bits,assumptions):
        if depth==n:
            violated=next(((j,u,v) for j,(u,v) in enumerate(edges) if not bits[u] and not bits[v]),None)
            if violated is not None:
                j,u,v=violated;reason=f'lin 3 {2*n+j} 1 {assumptions[u]} -1 {assumptions[v]} -1'
            else:
                reason='lin '+str(n)+' '+' '.join(f'{assumptions[i] if bits[i] else 2*i} 1' for i in range(n))
            return add(f'G {k} OBJ',reason)
        lo=add(f'L 0 1 {depth} 1','asm');left=branch(depth+1,bits+[0],assumptions+[lo])
        hi=add(f'G 1 1 {depth} 1','asm');right=branch(depth+1,bits+[1],assumptions+[hi])
        return add(f'G {k} OBJ',f'uns {left} {lo} {right} {hi}')
    branch(0,[],[])
    lines=['% AMY finite vertex-cover instance; Codex proof producer; no novelty claim','VER 1.0',f'VAR {n}',' '.join(f'x{i}' for i in range(n)),
           f'INT {n}',' '.join(map(str,range(n))),'OBJ min',objective,f'CON {m} {2*n}',*constraints,f'RTP range {k} {k}',
           'SOL 1','cover '+str(k)+(' '+' '.join(f'{i} 1' for i in best) if best else ''),f'DER {len(derived)}',*derived]
    raw=('\n'.join(lines)+'\n').encode()
    return {'graph':graph,'minimum_cover_size':k,'cover':best,'proof':raw,'derivations':len(derived),
            'graph_sha256':hashlib.sha256(json.dumps(graph,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
