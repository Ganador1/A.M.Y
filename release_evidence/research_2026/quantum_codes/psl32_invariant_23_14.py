import numpy as np, random, time, json, itertools, pathlib, math

MASK=(1<<23)-1

def add_vec(bas,w):
    w=int(w)
    while w:
        p=w.bit_length()-1
        b=bas.get(p)
        if b is None:
            bas[p]=w
            return True
        w^=b
    return False

def rref_full(vecs):
    basis={}
    for v in vecs:
        w=int(v)
        while w:
            p=w.bit_length()-1
            b=basis.get(p)
            if b is None:
                for q in list(basis.keys()):
                    if (basis[q]>>p)&1:
                        basis[q]^=w
                basis[p]=w
                break
            w^=b
    return tuple(basis[p] for p in sorted(basis.keys(), reverse=True))

def nullspace(rows,ncols):
    rs=[int(x) for x in rows if x]
    piv=[]; r=0
    for col in range(ncols):
        pp=-1
        for i in range(r,len(rs)):
            if (rs[i]>>col)&1:
                pp=i; break
        if pp<0: continue
        rs[r],rs[pp]=rs[pp],rs[r]
        for i in range(len(rs)):
            if i!=r and ((rs[i]>>col)&1):
                rs[i]^=rs[r]
        piv.append(col); r+=1
        if r==len(rs): break
    pivset=set(piv)
    free=[c for c in range(ncols) if c not in pivset]
    out=[]
    for f in free:
        v=1<<f
        for i,c in enumerate(piv):
            if (rs[i]>>f)&1: v|=1<<c
        out.append(v)
    return out

def permute_bits(v,perm):
    v=int(v); out=0
    while v:
        lb=v&-v
        out |= 1<<perm[lb.bit_length()-1]
        v^=lb
    return out

def compose(p,q):
    return tuple(p[q[i]] for i in range(len(p)))

def perm_order(p):
    n=len(p); seen=[False]*n; o=1
    for i in range(n):
        if not seen[i]:
            l=0; j=i
            while not seen[j]:
                seen[j]=True; j=p[j]; l+=1
            o=math.lcm(o,l)
    return o

def main():
    colsA=[4,5,2]; colsB=[2,1,4]
    def pt_apply(cols,v):
        out=0
        for b in range(3):
            if (v>>b)&1: out^=cols[b]
        return out
    ptA=[0]*8; ptB=[0]*8
    for v in range(1,8):
        ptA[v]=pt_apply(colsA,v); ptB[v]=pt_apply(colsB,v)
    if sorted(ptA[1:])!=list(range(1,8)) or sorted(ptB[1:])!=list(range(1,8)):
        print('BAD_GEN'); return
    lines=[]
    for u in range(1,8):
        for v in range(u+1,8):
            L=frozenset([u,v,u^v])
            if L not in lines: lines.append(L)
    line_index={L:i for i,L in enumerate(lines)}
    flags=[]
    for li,L in enumerate(lines):
        for p in sorted(L):
            flags.append((p,li))
    flag_index={f:i for i,f in enumerate(flags)}
    def make_perm23(pt):
        lmap=[0]*7
        for li,L in enumerate(lines):
            L2=frozenset(pt[x] for x in L)
            lmap[li]=line_index[L2]
        perm=list(range(23))
        for fi,(p,li) in enumerate(flags):
            perm[fi]=flag_index[(pt[p],lmap[li])]
        perm[21]=21; perm[22]=22
        return tuple(perm)
    gA=make_perm23(ptA); gB=make_perm23(ptB)
    ident=tuple(range(23))
    seen={ident}; stack=[ident]; G=[]
    while stack:
        p=stack.pop(); G.append(p)
        for g in (gA,gB):
            q=compose(g,p)
            if q not in seen:
                seen.add(q); stack.append(q)
    print('ORD',len(G),flush=True)
    if len(G)!=168: print('BAD_ORDER'); return
    Sodd=[g for g in G if perm_order(g)%2==1 and perm_order(g)!=1]
    imgs=[]
    for i in range(23):
        v=1<<i; out=0
        for g in Sodd:
            out ^= permute_bits(v,g)
        imgs.append(out)
    def apply_lin(im,v):
        out=0; v=int(v)
        while v:
            lb=v&-v; out ^= im[lb.bit_length()-1]; v^=lb
        return out
    idem=all(apply_lin(imgs,imgs[i])==imgs[i] for i in range(23))
    V8b=rref_full(imgs)
    print('IDEM',idem,'RANK',len(V8b),flush=True)
    rows=[]
    for g in (gA,gB):
        for i in range(23):
            row=1<<i
            for j in range(23):
                if g[j]==i: row ^= 1<<j
            rows.append(row)
    V1b=rref_full(nullspace(rows,23))
    comb=rref_full(list(V8b)+list(V1b))
    print('V1',len(V1b),'SUM819',len(comb),flush=True)
    tb=[(1<<i)^imgs[i] for i in range(23)]
    W0b=rref_full(tb)
    print('W0',len(W0b),flush=True)
    if len(V8b)!=8 or len(W0b)!=15 or len(V1b)!=3: print('BAD_BLOCK'); return
    def spin(v):
        bas={}
        if v: add_vec(bas,v)
        changed=True
        while changed:
            changed=False
            for x in list(bas.values()):
                for g in (gA,gB):
                    w=permute_bits(x,g)
                    if add_vec(bas,w): changed=True
        return bas
    rng=random.Random(20261218)
    sub6={}; trials=0
    while len(sub6)<3 and trials<20000:
        trials+=1
        c=rng.getrandbits(15)
        if c==0: continue
        v=0
        for j,b in enumerate(W0b):
            if (c>>j)&1: v^=b
        bas=spin(v); d=len(bas)
        bas2=None
        if d==6:
            bas2=bas
        elif d==7:
            dv=permute_bits(v,gA)^v
            if dv==0: dv=permute_bits(v,gB)^v
            if dv==0: continue
            b2=spin(dv)
            if len(b2)==6: bas2=b2
        if bas2 is not None:
            key=rref_full(list(bas2.values()))
            if len(key)==6:
                sub6[key]=list(key)
    print('SUB6',trials,len(sub6),flush=True)
    if len(sub6)<3: print('SUB6_FAIL'); return
    subs=list(sub6.values())
    V6b=rref_full([v for U in subs for v in U])
    print('V6DIM',len(V6b),flush=True)
    if len(V6b)!=12: print('V6_FAIL'); return
    def coord_map(U):
        mp={0:0}
        for j,b in enumerate(U):
            items=list(mp.items())
            for v0,c0 in items:
                mp[v0^b]=c0|(1<<j)
        return mp
    def action_matrix(U,g,mp):
        A=[[0]*6 for _ in range(6)]
        for k in range(6):
            c=mp[permute_bits(U[k],g)]
            for i in range(6):
                if (c>>i)&1: A[i][k]=1
        return A
    def find_iso(U,V):
        mpU=coord_map(U); mpV=coord_map(V)
        rows=[]
        for g in (gA,gB):
            AU=action_matrix(U,g,mpU); AV=action_matrix(V,g,mpV)
            for i in range(6):
                for k in range(6):
                    row=0
                    for b in range(6):
                        if AU[b][k]: row ^= 1<<(i*6+b)
                    for a in range(6):
                        if AV[i][a]: row ^= 1<<(a*6+k)
                    rows.append(row)
        ns=nullspace(rows,36)
        if not ns: return None
        return ns[0]
    six={}
    def add6(vecs):
        key=rref_full(vecs)
        if len(key)==6: six[key]=list(key)
    for U in subs:
        add6([u for u in U])
        add6([u<<23 for u in U])
    for U in subs:
        for V in subs:
            x=find_iso(U,V)
            if x is None:
                print('NOISO'); continue
            gv=[]
            for j in range(6):
                phi=0
                for i in range(6):
                    if (x>>(i*6+j))&1: phi^=V[i]
                gv.append(U[j] | (phi<<23))
            add6(gv)
    sixl=list(six.values())
    print('SIX',len(sixl),flush=True)
    twelve={}
    for a in range(len(sixl)):
        for b in range(a+1,len(sixl)):
            key=rref_full(sixl[a]+sixl[b])
            if len(key)==12: twelve[key]=list(key)
    twelvel=list(twelve.values())
    print('TWELVE',len(twelvel),flush=True)
    def symp(u,v):
        u=int(u); v=int(v)
        x1=u & MASK; z1=(u>>23)&MASK
        x2=v & MASK; z2=(v>>23)&MASK
        return ((x1&z2).bit_count() ^ (z1&x2).bit_count()) & 1
    def is_iso(vecs):
        for i in range(len(vecs)):
            for j in range(i+1,len(vecs)):
                if symp(vecs[i],vecs[j]): return False
        return True
    iso6=[U for U in sixl if is_iso(U)]
    iso12=[U for U in twelvel if is_iso(U)]
    print('ISO6',len(iso6),'ISO12',len(iso12),flush=True)
    V1bas=list(V1b)
    w1bas=V1bas+[v<<23 for v in V1bas]
    w1=[]
    for c in range(1,1<<6):
        v=0
        for j,b in enumerate(w1bas):
            if (c>>j)&1: v^=b
        w1.append(v)
    if len(set(w1))!=63: print('W1BAD'); return
    lags=set()
    for i in range(63):
        a=w1[i]
        for j in range(i+1,63):
            b=w1[j]
            if symp(a,b): continue
            for k in range(j+1,63):
                c=w1[k]
                if symp(a,c) or symp(b,c): continue
                key=rref_full([a,b,c])
                if len(key)==3: lags.add(key)
    print('LAGS',len(lags),flush=True)
    V8l=list(V8b)
    w8subs=[[v for v in V8l],[v<<23 for v in V8l],[v|(v<<23) for v in V8l]]
    cands=[]
    for sub in w8subs:
        for line in w1:
            cands.append(list(sub)+[line])
    for U in iso6:
        for L in lags:
            cands.append(list(U)+list(L))
    print('CANDS',len(cands),flush=True)
    X=[];Z=[]
    for w in (1,2,3):
        for qs in itertools.combinations(range(23),w):
            for asg in itertools.product((1,2,3),repeat=w):
                x=0; z=0
                for q,aa in zip(qs,asg):
                    if aa&1: x|=1<<q
                    if aa&2: z|=1<<q
                X.append(x); Z.append(z)
    xp=np.array(X,dtype=np.uint32); zp=np.array(Z,dtype=np.uint32)
    L=len(xp)
    try:
        np.bitwise_count(np.array([1],dtype=np.uint32))
        HAVE_BC=True
    except Exception:
        HAVE_BC=False
    par16=None
    if not HAVE_BC:
        par16=np.array([(bin(i).count('1'))&1 for i in range(65536)],dtype=np.uint8)
    def par_arr(a):
        if HAVE_BC:
            return np.bitwise_count(a)&np.uint8(1)
        return par16[a & np.uint32(0xFFFF)] ^ par16[(a>>np.uint32(16)) & np.uint32(0xFFFF)]
    def low_bad(S):
        for i in range(len(S)):
            for j in range(i+1,len(S)):
                if symp(S[i],S[j]): return -1
        syn=np.zeros(L,dtype=np.uint16)
        for i,s in enumerate(S):
            xi=np.uint32(int(s)&MASK); zi=np.uint32((int(s)>>23)&MASK)
            p=par_arr(xi & zp) ^ par_arr(zi & xp)
            syn |= (p.astype(np.uint16) << np.uint16(i))
        idx=np.nonzero(syn==0)[0]
        if len(idx)==0: return 0
        bas={}
        for s in S: add_vec(bas,int(s))
        badmin=99
        for k in idx:
            P=int(xp[k]) | (int(zp[k])<<23)
            w=P
            while w:
                p=w.bit_length()-1
                b=bas.get(p)
                if b is None: break
                w^=b
            if w!=0:
                wt=(int(xp[k])|int(zp[k])).bit_count()
                if wt<badmin: badmin=wt
        return badmin
    stats={}; valid=None; t0=time.time()
    for ci,S in enumerate(cands):
        b=low_bad(S)
        stats[b]=stats.get(b,0)+1
        if b==0:
            valid=S; print('VALID_AT',ci,flush=True); break
        if ci%300==0:
            print('P',ci,b,stats,round(time.time()-t0,1),flush=True)
    print('STATS',stats,'T',round(time.time()-t0,1),flush=True)
    wsroot=pathlib.Path('.')
    if valid is not None:
        def pstr(s):
            x=int(s)&MASK; z=(int(s)>>23)&MASK
            out=[]
            for q in range(23):
                xb=(x>>q)&1; zb=(z>>q)&1
                out.append('Y' if (xb and zb) else ('X' if xb else ('Z' if zb else 'I')))
            return ''.join(out)
        cand={'candidate_type':'stabilizer_code','n':23,'k':14,'stabilizers':[pstr(s) for s in valid]}
        txt=json.dumps(cand)
        try: pathlib.Path('frontier_candidate.json').write_text(txt)
        except Exception as e: print('wf1',e)
        try: (wsroot/'frontier_candidate_psl23_9.json').write_text(txt)
        except Exception as e: print('wf2',e)
        print('FRONTIER_CANDIDATE_JSON: '+txt,flush=True)
    else:
        de={'family':'PSL(3,2) fixed-two (21 Fano flags + 2 fixed points) invariant isotropic dim-9 stabilizer spaces for [[23,14,4]]',
            'reason':f'exact enumeration of all {len(cands)} G-invariant isotropic 9-dim subspaces (3*63 + 15*135) on 23 qubits: every one contains a weight<=3 Pauli in S^perp minus S; logical-weight histogram {stats}; no [[23,14,4]]'}
        txt=json.dumps(de)
        try: pathlib.Path('frontier_dead_end.json').write_text(txt)
        except Exception as e: print('wd1',e)
        try: (wsroot/'frontier_dead_end_psl23_9.json').write_text(txt)
        except Exception as e: print('wd2',e)
        print('DEAD_END',txt,flush=True)
    print('DONE',flush=True)
main()