"""Independent strict VIPR/graph binding and maximum-independent-set oracle.

Does not import the producer. Proof semantics are checked by external VIPR;
this module checks the complete supported syntax, original MILP and claim.
"""
import hashlib,json,re
from fractions import Fraction as F

def graph_input(g):
    if type(g) is not dict or set(g)!={'n','edges'} or type(g['n']) is not int or not 1<=g['n']<=8:raise ValueError('Invalid expected graph')
    n=g['n'];seen=set()
    if type(g['edges']) is not list:raise ValueError('Edge list required')
    for e in g['edges']:
        if type(e) is not list or len(e)!=2 or any(type(v) is not int or v<0 or v>=n for v in e) or e[0]==e[1]:raise ValueError('Invalid edge')
        pair=(min(e),max(e))
        if pair in seen:raise ValueError('Duplicate edge')
        seen.add(pair)
    return {'n':n,'edges':[list(e) for e in sorted(seen)]}

def bind(raw,expected_graph):
    graph=graph_input(expected_graph);n=graph['n']
    if type(raw) is not bytes or len(raw)>1024*1024:raise ValueError('Bounded proof bytes required')
    text=raw.decode('ascii');tokens='\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('%')).split();pos=0
    def take():
        nonlocal pos
        if pos>=len(tokens):raise ValueError('Truncated certificate')
        t=tokens[pos];pos+=1;return t
    def want(t):
        if take()!=t:raise ValueError('Unexpected certificate token: '+t)
    def integer(lo=0,hi=10000):
        t=take()
        if not re.fullmatch(r'0|[1-9][0-9]*',t) or not lo<=int(t)<=hi:raise ValueError('Bounded canonical integer required')
        return int(t)
    def rational():
        t=take()
        if len(t)>80 or not re.fullmatch(r'-?(0|[1-9][0-9]*)(/[1-9][0-9]*)?',t):raise ValueError('Canonical rational required')
        v=F(t)
        if str(v)!=t:raise ValueError('Noncanonical rational')
        return v
    def vector(allow_obj=False):
        nonlocal pos
        if allow_obj and pos<len(tokens) and tokens[pos]=='OBJ':pos+=1;return {i:F(1) for i in range(n)}
        k=integer(0,n);d={}
        for _ in range(k):
            i=integer(0,n-1);v=rational()
            if i in d or not v:raise ValueError('Duplicate/zero sparse entry')
            d[i]=v
        return d
    names=set()
    def row():
        name=take()
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',name) or name in names:raise ValueError('Unique row label required')
        names.add(name);sense=take()
        if sense not in ('G','L','E'):raise ValueError('Invalid sense')
        rhs=rational();vec=vector(True);return sense,rhs,vec
    want('VER');want('1.0');want('VAR')
    if integer()!=n:raise ValueError('Variable count differs')
    if [take() for _ in range(n)]!=[f'x{i}' for i in range(n)]:raise ValueError('Variable identity/order differs')
    want('INT')
    if integer()!=n or [integer() for _ in range(n)]!=list(range(n)):raise ValueError('Integrality differs')
    want('OBJ');want('min')
    if vector()!={i:F(1) for i in range(n)}:raise ValueError('Objective differs')
    want('CON');m=integer();bounds=integer()
    expected=[]
    for i in range(n):expected.extend([('G',F(0),{i:F(1)}),('L',F(1),{i:F(1)})])
    expected += [('G',F(1),{u:F(1),v:F(1)}) for u,v in graph['edges']]
    if m!=len(expected) or bounds!=2*n:raise ValueError('Constraint/bound count differs')
    if [row() for _ in range(m)]!=expected:raise ValueError('Original MILP differs from requested graph')
    want('RTP');want('range');lower=rational();upper=rational()
    if lower!=upper or lower.denominator!=1 or not 0<=lower<=n:raise ValueError('Exact optimum claim required')
    want('SOL');want('1');want('cover');sol=vector()
    if any(v!=1 for v in sol.values()) or len(sol)!=lower or any(u not in sol and v not in sol for u,v in graph['edges']):raise ValueError('Primal cover differs from claim')
    want('DER');count=integer(1,4096)
    for j in range(count):
        row();want('{');reason=take()
        if reason=='lin':
            k=integer(1,m+j);refs=set()
            for _ in range(k):
                idx=integer(0,m+j-1);rational()
                if idx in refs:raise ValueError('Duplicate proof antecedent')
                refs.add(idx)
        elif reason=='uns':
            for _ in range(4):integer(0,m+j-1)
        elif reason!='asm':raise ValueError('Unsupported proof reason in this profile')
        want('}');want('-1')
    if pos!=len(tokens):raise ValueError('Trailing certificate material')
    # Independent dual formulation: the complement of a cover is independent.
    maximum=0
    for mask in range(1<<n):
        if all(not (mask>>u&1 and mask>>v&1) for u,v in graph['edges']):maximum=max(maximum,mask.bit_count())
    if n-maximum!=lower:raise ValueError('Independent-set oracle disagrees')
    return {'input_bound':True,'minimum_cover_size':int(lower),'maximum_independent_set_size':maximum,'cover':sorted(sol),'derivations':count,
            'graph_sha256':hashlib.sha256(json.dumps(graph,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
            'scope':'Exact minimum vertex cover for this finite labeled graph; external VIPR must separately validate all proof derivations. No general geometric graph or novelty claim.'}
