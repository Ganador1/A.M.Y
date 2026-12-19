import itertools, json
M4=[[0,0,0,0],[0,1,2,3],[0,2,3,1],[0,3,1,2]]
CJ=[0,1,3,2]
def m4(a,b): return M4[a][b]
def find_gf64():
    for p in range(65,128,2):
        def mul(a,b,p=p):
            res=0; aa=a
            while b:
                if b&1: res^=aa
                b>>=1; aa<<=1
            for k in range(10,5,-1):
                if (res>>k)&1: res ^= p<<(k-6)
            return res&63
        x=1; ok=False
        for i in range(1,64):
            x=mul(x,2)
            if x==1:
                if i==63: ok=True
                break
        if ok: return mul
    raise RuntimeError('no primitive poly')
mul64=find_gf64()
powt=[0]*64; powt[0]=1
for i in range(1,64): powt[i]=mul64(powt[i-1],2)
E=[0,1,powt[21],powt[42]]
INV={v:i for i,v in enumerate(E)}
Zroot=[powt[(3*j)%63] for j in range(21)]
def pmul(a,b):
    r=[0]*(len(a)+len(b)-1)
    for i,x in enumerate(a):
        if x:
            for j,y in enumerate(b):
                if y: r[i+j]^=mul64(x,y)
    return r
cosets=[]; seen=set()
for s in range(21):
    if s in seen: continue
    orb=[]; x=s
    while x not in orb:
        orb.append(x); x=(4*x)%21
    seen.update(orb); cosets.append(orb)
print('cosets', [len(c) for c in cosets], cosets)
sel=[]
for r in range(len(cosets)+1):
    for idxs in itertools.combinations(range(len(cosets)), r):
        if sum(len(cosets[i]) for i in idxs)==15: sel.append(idxs)
print('cyclic_21_6_count',len(sel))
def make_G(Z):
    g=[1]
    for j in Z: g=pmul(g,[Zroot[j],1])
    g4=[INV[v] for v in g]
    G=[]
    for k in range(6):
        row=[0]*21
        for t,val in enumerate(g4): row[k+t]=val
        G.append(row)
    return G
def hermitian_iso(G):
    for r in range(6):
        for s in range(r,6):
            acc=0
            for i in range(21): acc ^= m4(G[r][i],CJ[G[s][i]])
            if acc: return False
    return True
def make_code_set(G):
    scaled=[[0]*4 for _ in range(6)]
    for r in range(6):
        for c in range(4):
            packed=0
            for i,v in enumerate(G[r]):
                s=m4(c,v)
                packed |= s<<(2*i)
            scaled[r][c]=packed
    cs=set()
    for coeffs in itertools.product(range(4),repeat=6):
        v=0
        for r,c in enumerate(coeffs):
            if c: v ^= scaled[r][c]
        cs.add(v)
    return cs
def min_viol(G,code_set):
    contrib=[[0]*4 for _ in range(21)]
    for i in range(21):
        for a in (1,2,3):
            s=0; ca=CJ[a]
            for r in range(6): s |= m4(G[r][i],ca)<<(2*r)
            contrib[i][a]=s
    for i in range(21):
        for a in (1,2,3):
            if contrib[i][a]==0 and (a<<(2*i)) not in code_set: return 1
    for i in range(21):
        for j in range(i+1,21):
            for a in (1,2,3):
                va=contrib[i][a]
                for b in (1,2,3):
                    if va^contrib[j][b]==0:
                        x=(a<<(2*i))|(b<<(2*j))
                        if x not in code_set: return 2
    for i,j,k in itertools.combinations(range(21),3):
        ci=contrib[i]; cj=contrib[j]; ck=contrib[k]
        for a in (1,2,3):
            v1=ci[a]
            for b in (1,2,3):
                v2=v1^cj[b]
                for c in (1,2,3):
                    if v2^ck[c]==0:
                        x=(a<<(2*i))|(b<<(2*j))|(c<<(2*k))
                        if x not in code_set: return 3
    for i,j,k,l in itertools.combinations(range(21),4):
        ci=contrib[i]; cj=contrib[j]; ck=contrib[k]; cl=contrib[l]
        for a in (1,2,3):
            v1=ci[a]
            for b in (1,2,3):
                v2=v1^cj[b]
                for c in (1,2,3):
                    v3=v2^ck[c]
                    for d in (1,2,3):
                        if v3^cl[d]==0:
                            x=(a<<(2*i))|(b<<(2*j))|(c<<(2*k))|(d<<(2*l))
                            if x not in code_set: return 4
    return 5
PSTR='IXZY'
best=0; iso_count=0; found=False
for idxs in sel:
    Z=[]
    for i in idxs: Z+=cosets[i]
    G=make_G(Z)
    if not hermitian_iso(G): continue
    iso_count+=1
    cs=make_code_set(G)
    d=min_viol(G,cs)
    if d>best: best=d
    print('iso_code zeros',sorted(Z),'d',d)
    if d>=5:
        stabs=[]
        for row in G:
            stabs.append(''.join(PSTR[v] for v in row))
            om=[m4(2,v) for v in row]
            stabs.append(''.join(PSTR[v] for v in om))
        cand={'candidate_type':'stabilizer_code','n':21,'k':9,'stabilizers':stabs}
        print('FRONTIER_CANDIDATE_JSON: '+json.dumps(cand))
        try: json.dump(cand,open('frontier_candidate.json','w'))
        except Exception as e: print('wfail',e)
        found=True
        break
print('SUMMARY iso_count',iso_count,'best_d',best,'found',found)
if not found and best<5:
    try:
        json.dump({'family':'cyclic GF(4)-linear Hermitian self-orthogonal [21,6] codes','reason':'exhaustive over all 21 cyclic [21,6] codes over GF(4): %d Hermitian self-orthogonal, max quotient distance %d; no [[21,9,5]]'%(iso_count,best)},open('frontier_dead_end.json','w'))
    except Exception as e: print('dewfail',e)
