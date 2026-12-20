import numpy as np, sympy as sp, json, time
from collections import Counter
t0=time.time()
n=23; MASK=(1<<n)-1; XN1=(1<<n)|1

def pmul(a,b):
    r=0
    while b:
        if b&1: r^=a
        b>>=1; a<<=1
    return r

def pdivmod(a,b):
    q=0; db=b.bit_length()-1
    while a and a.bit_length()-1>=db:
        s=a.bit_length()-1-db
        q^=1<<s; a^=b<<s
    return q,a

def pmod(a,m): return pdivmod(a,m)[1]

def pinv(a,m):
    r0,r1=m,pmod(a,m); t0,t1=0,1
    while r1:
        q,r=pdivmod(r0,r1)
        r0,r1=r1,r
        t0,t1=t1,t0^pmul(q,t1)
    return pmod(t0,m)

x=sp.symbols('x')
fl=sp.factor_list(x**23-1, modulus=2)
facs=[]
for f,e in fl[1]:
    p=sp.Poly(f,x,modulus=2)
    cs=[int(c)&1 for c in p.all_coeffs()]
    d=len(cs)-1
    mm=0
    for i,c in enumerate(cs):
        if c: mm|=1<<(d-i)
    facs.append(mm)
print('factor_degs',sorted(f.bit_length()-1 for f in facs))

idems=[]
for f in facs:
    h,rem=pdivmod(XN1,f)
    assert rem==0
    inv=pinv(h,f)
    e=pmod(pmul(h,inv),XN1)
    assert pmod(e,f)==1
    idems.append(e)

def T(v):
    x0=v&MASK; z0=(v>>n)&MASK
    x0=((x0<<1)&MASK)|(x0>>(n-1))
    z0=((z0<<1)&MASK)|(z0>>(n-1))
    return x0|(z0<<n)

def apply_poly(p,v):
    r=0; w=v; pp=p
    while pp:
        if pp&1: r^=w
        pp>>=1
        if pp: w=T(w)
    return r

def rref_basis(vecs):
    basis={}
    for v in vecs:
        while v:
            p=v.bit_length()-1
            b=basis.get(p)
            if b is None:
                basis[p]=v; break
            v^=b
    for p in sorted(basis):
        bp=basis[p]
        for q in basis:
            if q!=p and ((basis[q]>>p)&1):
                basis[q]^=bp
    return basis

def rkey(vecs):
    return tuple(sorted(rref_basis(vecs).values()))

def block_basis(e):
    vs=[apply_poly(e,1<<j) for j in range(2*n)]
    vs=[v for v in vs if v]
    return list(rkey(vs))

blocks=[block_basis(e) for e in idems]
print('block_dims',[len(b) for b in blocks])
o=sorted(range(3),key=lambda i:len(blocks[i]))
B0,B1,B2=blocks[o[0]],blocks[o[1]],blocks[o[2]]
assert len(B0)==2 and len(B1)==22 and len(B2)==22

def symp(v,w):
    sw=((w&MASK)<<n)|(w>>n)
    return ((v&sw).bit_count())&1

def gram_zero(B):
    for i in range(len(B)):
        bi=B[i]
        for j in range(i,len(B)):
            if symp(bi,B[j]): return False
    return True

print('B0_pair',symp(B0[0],B0[1]),'B1_iso',gram_zero(B1),'B2_iso',gram_zero(B2))
rows12=[sum(symp(b,B2[j])<<j for j in range(22)) for b in B1]
print('B12_rank',len(rref_basis(rows12)))
print('B0_orth_blocks',all(symp(b0,b)==0 for b0 in B0 for b in B1+B2))

def nullspace_coeffs(rows,nvars):
    rb=rref_basis(rows)
    piv=set(rb.keys())
    free=[i for i in range(nvars) if i not in piv]
    sols=[]
    for f in free:
        xv=1<<f
        for p in sorted(rb):
            if (rb[p]&xv).bit_count()&1:
                xv|=1<<p
        sols.append(xv)
    return sols

def combine(c,basis):
    v=0; j=0
    while c:
        if c&1: v^=basis[j]
        c>>=1; j+=1
    return v

def enumerate_lines(W):
    Wb=list(rkey(W))
    v1=Wb[0]
    orb1=[]; w=v1
    for _ in range(11):
        orb1.append(w); w=T(w)
    assert len(rref_basis(orb1))==11
    v2=None
    for b in Wb:
        if len(rref_basis(orb1+[b]))>11:
            v2=b; break
    assert v2 is not None
    T2=[]; w=v2
    for _ in range(11):
        T2.append(w); w=T(w)
    keys=[]; idx={}
    def add(seed):
        orb=[]; w=seed
        for _ in range(11):
            orb.append(w); w=T(w)
        key=rkey(orb)
        assert len(key)==11
        assert key not in idx
        idx[key]=len(keys); keys.append(key)
    for c in range(2048):
        w=v1; cc=c; j=0
        while cc:
            if cc&1: w^=T2[j]
            cc>>=1; j+=1
        add(w)
    add(v2)
    assert len(keys)==2049
    return keys, idx

lines1,map1=enumerate_lines(B1)
lines2,map2=enumerate_lines(B2)
cand=[]
for key1 in lines1:
    rows=[]
    for l in key1:
        row=0
        for j,b in enumerate(B2):
            if symp(l,b): row|=1<<j
        rows.append(row)
    sols=nullspace_coeffs(rows,22)
    assert len(sols)==11
    L2=[combine(c,B2) for c in sols]
    key2=rkey(L2)
    assert len(key2)==11 and key2 in map2
    S=rkey(list(key1)+list(key2))
    assert len(S)==22
    for i in range(22):
        for j in range(i+1,22):
            assert symp(S[i],S[j])==0
    cand.append(S)
for B in (B1,B2):
    S=rkey(B)
    for i in range(22):
        for j in range(i+1,22):
            assert symp(S[i],S[j])==0
    cand.append(S)
print('candidates',len(cand),'unique',len(set(cand)))
assert len(cand)==2051 and len(set(cand))==2051

units=list(range(1,23))
tabs={}
for a in units:
    lo=[0]*4096; hi=[0]*2048
    for u in range(4096):
        r=0
        for i in range(12):
            if (u>>i)&1: r|=1<<((a*i)%23)
        lo[u]=r
    for u in range(2048):
        r=0
        for i in range(11):
            if (u>>i)&1: r|=1<<((a*(i+12))%23)
        hi[u]=r
    tabs[a]=(lo,hi)

def perm23(u,a):
    lo,hi=tabs[a]
    return lo[u&4095]|hi[u>>12]

def perm_vec(v,a):
    return perm23(v&MASK,a)|(perm23((v>>n)&MASK,a)<<n)

def canon_key(basis):
    best=None
    for a in units:
        key=rkey([perm_vec(v,a) for v in basis])
        if best is None or key<best: best=key
    return best

classes={}
for idx,c in enumerate(cand):
    classes.setdefault(canon_key(c),[]).append(idx)
print('classes',len(classes),'size_hist',dict(Counter(len(v) for v in classes.values())))

use_bc=hasattr(np,'bitwise_count')
if not use_bc:
    TAB=np.array([i.bit_count() for i in range(65536)],dtype=np.uint8)

def combos(basis):
    arr=[0]
    for b in basis:
        arr += [v^b for v in arr]
    return arr

b0nz=[B0[0],B0[1],B0[0]^B0[1]]
def wt(v): return ((v&MASK)|(v>>n)).bit_count()
assert sorted(wt(v) for v in b0nz)==[23,23,23]

def dist(Sbasis):
    A=np.array(combos(list(Sbasis[:12])),dtype=np.uint64)
    Bb=np.array(combos(list(Sbasis[12:])),dtype=np.uint64)
    mask64=np.uint64(MASK); sh=np.uint64(n)
    best=99
    for a in b0nz:
        arr=(Bb^np.uint64(a))[:,None]^A[None,:]
        w=(arr|(arr>>sh))&mask64
        if use_bc:
            cnt=np.bitwise_count(w)
        else:
            cnt=TAB[(w&np.uint64(0xFFFF)).astype(np.int64)]+TAB[((w>>np.uint64(16))&np.uint64(0xFFFF)).astype(np.int64)]
        m=int(cnt.min())
        if m<best: best=m
    return best

class_d={}
for k,members in classes.items():
    class_d[k]=dist(cand[members[0]])

chk=0
for k,members in classes.items():
    if len(members)>1 and chk<2:
        assert dist(cand[members[1]])==class_d[k]
        chk+=1
print('equiv_check',chk)

hm=Counter(); hc=Counter()
for k,members in classes.items():
    hm[class_d[k]]+=len(members); hc[class_d[k]]+=1
print('dist_members',dict(sorted(hm.items())))
print('dist_classes',dict(sorted(hc.items())))
maxd=max(hm)
print('max_d',maxd)
for i,B in enumerate((B1,B2)):
    print('typeA_dist',i,dist(rkey(B)))

if maxd>=8:
    for k,members in classes.items():
        if class_d[k]>=8:
            Sb=list(cand[members[0]])
            stabs=[]
            for v in Sb:
                s=''.join('IZXY'[(((v>>i)&1)<<1)|((v>>(i+23))&1)] for i in range(23))
                stabs.append(s)
            candj={'candidate_type':'stabilizer_code','n':23,'k':1,'stabilizers':stabs}
            json.dump(candj,open('frontier_candidate.json','w'))
            print('FRONTIER_CANDIDATE_JSON:',json.dumps(candj))
            break
else:
    dead={'family':'cyclic (C_23-invariant) qubit stabilizer codes [[23,1,d]]','reason':'exhaustive enumeration of all 2051 C_23-invariant additive stabilizer subspaces of dim 22 (2 GF(4)-linear + 2049 non-GF4-linear) gives max d=%d; no [[23,1,8]]/[[23,1,9]] in this family'%maxd}
    json.dump(dead,open('frontier_dead_end.json','w'))
    print('DEAD_END:',json.dumps(dead))
print('elapsed',round(time.time()-t0,1))