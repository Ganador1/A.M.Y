import numpy as np, json, time
from itertools import combinations, product

t_start = time.time()

def T7(v):
    return ((v << 1) | (v >> 6)) & 127

def gf2_insert(piv, v):
    while v:
        p = v.bit_length() - 1
        if p in piv:
            v ^= piv[p]
        else:
            piv[p] = v
            return True
    return False

def gf2_in(piv, v):
    while v:
        p = v.bit_length() - 1
        if p in piv:
            v ^= piv[p]
        else:
            return False
    return True

def gf2_rank(rows):
    piv = {}
    for r in rows:
        gf2_insert(piv, r)
    return len(piv)

def gf2_nullspace(rows, nbits):
    piv = {}
    mask = (1 << nbits) - 1
    for r in rows:
        r &= mask
        while r:
            p = r.bit_length() - 1
            if p in piv:
                r ^= piv[p]
            else:
                piv[p] = r
                break
    ps = sorted(piv.keys())
    for p in ps:
        rp = piv[p]
        for q in ps:
            if q > p and ((piv[q] >> p) & 1):
                piv[q] ^= rp
    free = [j for j in range(nbits) if j not in piv]
    out = []
    for f in free:
        v = 1 << f
        for p, row in piv.items():
            if (row >> f) & 1:
                v |= (1 << p)
        out.append(v)
    return out

def apply_poly(v, coeff):
    res = 0
    cur = v
    for c in coeff:
        if c:
            res ^= cur
        cur = T7(cur)
    return res

def kernel_of_poly(coeff):
    cols = [apply_poly(1 << i, coeff) for i in range(7)]
    rows = []
    for r in range(7):
        row = 0
        for i, c in enumerate(cols):
            if (c >> r) & 1:
                row |= (1 << i)
        rows.append(row)
    return gf2_nullspace(rows, 7)

a_basis = kernel_of_poly([1, 1, 0, 1])
b_basis = kernel_of_poly([1, 0, 1, 1])
assert len(a_basis) == 3 and len(b_basis) == 3
basis7 = [127] + a_basis + b_basis
assert gf2_rank(basis7) == 7
coord = [-1] * 128
for mask in range(128):
    v = 0
    for i in range(7):
        if (mask >> i) & 1:
            v ^= basis7[i]
    coord[v] = mask
assert all(c >= 0 for c in coord)

mAcols = []
mBcols = []
for i in range(3):
    cA = coord[T7(a_basis[i])]
    assert (cA & 1) == 0 and ((cA >> 4) & 7) == 0
    mAcols.append((cA >> 1) & 7)
    cB = coord[T7(b_basis[i])]
    assert (cB & 1) == 0 and ((cB >> 1) & 7) == 0
    mBcols.append((cB >> 4) & 7)

def MA(c):
    r = 0
    for i in range(3):
        if (c >> i) & 1:
            r ^= mAcols[i]
    return r

def MB(c):
    r = 0
    for i in range(3):
        if (c >> i) & 1:
            r ^= mBcols[i]
    return r

v0 = None
for cand in range(1, 8):
    if gf2_rank([cand, MA(cand), MA(MA(cand))]) == 3:
        v0 = cand
        break
assert v0 is not None
v1 = MA(v0)
v2 = MA(v1)
v3 = MA(v2)
assert v3 == (v0 ^ v1)

w0 = None
for cand in range(1, 8):
    if gf2_rank([cand, MB(cand), MB(MB(cand))]) == 3:
        w0 = cand
        break
assert w0 is not None
w1 = MB(w0)
w2 = MB(w1)
w3 = MB(w2)
assert w3 == (w0 ^ w2)

convA = [0] * 8
for e in range(8):
    r = 0
    if e & 1:
        r ^= v0
    if e & 2:
        r ^= v1
    if e & 4:
        r ^= v2
    convA[e] = r
patA = [0] * 8
for e in range(8):
    c = convA[e]
    p = 0
    for i in range(3):
        if (c >> i) & 1:
            p ^= a_basis[i]
    patA[e] = p

convB = [0] * 8
for e in range(8):
    r = 0
    if e & 1:
        r ^= w0
    if e & 2:
        r ^= w1
    if e & 4:
        r ^= w2
    convB[e] = r
patB = [0] * 8
for e in range(8):
    c = convB[e]
    p = 0
    for i in range(3):
        if (c >> i) & 1:
            p ^= b_basis[i]
    patB[e] = p

def make_field(mod):
    def mraw(a, b):
        res = 0
        aa = a
        bb = b
        for _ in range(3):
            if bb & 1:
                res ^= aa
            bb >>= 1
            aa <<= 1
            if aa & 8:
                aa ^= mod
        return res & 7
    exp = [0] * 7
    log = [0] * 8
    cur = 1
    for k in range(7):
        exp[k] = cur
        log[cur] = k
        cur = mraw(cur, 2)
    assert len(set(exp)) == 7
    prod = [[0] * 8 for _ in range(8)]
    for a in range(8):
        for b in range(8):
            if a == 0 or b == 0:
                prod[a][b] = 0
            else:
                prod[a][b] = exp[(log[a] + log[b]) % 7]
    return prod

prodA = make_field(0b1011)
prodB = make_field(0b1101)
for e in range(8):
    assert T7(patA[e]) == patA[prodA[2][e]]
    assert T7(patB[e]) == patB[prodB[2][e]]

def build_mulvec(prod):
    tab = [0] * (8 * 4096)
    for s in range(8):
        ps = prod[s]
        base = s * 4096
        for v in range(4096):
            tab[base + v] = ps[v & 7] | (ps[(v >> 3) & 7] << 3) | (ps[(v >> 6) & 7] << 6) | (ps[(v >> 9) & 7] << 9)
    return tab

mulVA = build_mulvec(prodA)
mulVB = build_mulvec(prodB)
TA12 = [mulVA[8192 + v] for v in range(4096)]
T2A12 = [TA12[TA12[v]] for v in range(4096)]
TB12 = [mulVB[8192 + v] for v in range(4096)]
T2B12 = [TB12[TB12[v]] for v in range(4096)]

def build_expand(pat):
    tab = [0] * 4096
    for v in range(4096):
        e0 = v & 7
        e1 = (v >> 3) & 7
        e2 = (v >> 6) & 7
        e3 = (v >> 9) & 7
        x = pat[e0] | (pat[e1] << 7)
        z = pat[e2] | (pat[e3] << 7)
        tab[v] = x | (z << 14)
    return tab

expandA = build_expand(patA)
expandB = build_expand(patB)

def symp(u, v):
    xu = u & 16383
    zu = u >> 14
    xv = v & 16383
    zv = v >> 14
    return (((xu & zv).bit_count() + (zu & xv).bit_count()) & 1)

unitA = []
unitB = []
for j in range(12):
    u = expandA[1 << j]
    row = 0
    for i in range(12):
        if symp(u, expandB[1 << i]):
            row |= (1 << i)
    unitA.append(row)
for i in range(12):
    v = expandB[1 << i]
    row = 0
    for j in range(12):
        if symp(expandA[1 << j], v):
            row |= (1 << j)
    unitB.append(row)
assert gf2_rank(unitA) == 12
rowAtoB = [0] * 4096
for a in range(1, 4096):
    lb = a & -a
    j = lb.bit_length() - 1
    rowAtoB[a] = rowAtoB[a ^ lb] ^ unitA[j]
rowBtoA = [0] * 4096
for b in range(1, 4096):
    lb = b & -b
    i = lb.bit_length() - 1
    rowBtoA[b] = rowBtoA[b ^ lb] ^ unitB[i]

def extract_gf8(Wbasis, Tmap, T2map):
    piv = {}
    g = []
    for w in Wbasis:
        v = w
        while v:
            p = v.bit_length() - 1
            if p in piv:
                v ^= piv[p]
            else:
                break
        if v == 0:
            continue
        vec = v
        g.append(vec)
        for u in (vec, Tmap[vec], T2map[vec]):
            gf2_insert(piv, u)
    return g

def gen_subspaces(d, e):
    for pivots in combinations(range(d), e):
        freepos = []
        for i, p in enumerate(pivots):
            for j in range(p + 1, d):
                if j not in pivots:
                    freepos.append((i, j))
        nf = len(freepos)
        for vals in product(range(8), repeat=nf):
            rows = [[0] * d for _ in range(e)]
            for i, p in enumerate(pivots):
                rows[i][p] = 1
            for (i, j), val in zip(freepos, vals):
                rows[i][j] = val
            yield tuple(tuple(r) for r in rows)

cnts = [sum(1 for _ in gen_subspaces(4, e)) for e in range(4)]
assert cnts == [1, 585, 4745, 585], cnts

def enc4(row):
    return row[0] | (row[1] << 3) | (row[2] << 6) | (row[3] << 9)

SA_entries = [[] for _ in range(4)]
for eA in range(4):
    lst = []
    for coeff_rows in gen_subspaces(4, eA):
        basis12 = [enc4(r) for r in coeff_rows]
        gens12 = []
        for v in basis12:
            gens12.extend([v, TA12[v], T2A12[v]])
        assert gf2_rank(gens12) == 3 * eA
        gens28 = [expandA[g] for g in gens12]
        piv = {}
        for g in gens12:
            gf2_insert(piv, g)
        rows = [rowAtoB[g] for g in gens12]
        W = gf2_nullspace(rows, 12)
        NB = extract_gf8(W, TB12, T2B12)
        assert len(NB) == 4 - eA, (eA, len(NB))
        chk = []
        for w in NB:
            chk.extend([w, TB12[w], T2B12[w]])
        assert gf2_rank(chk) == 3 * (4 - eA)
        lst.append((basis12, gens12, gens28, piv, list(NB)))
    SA_entries[eA] = lst
print('module_ok', cnts, [len(SA_entries[e]) for e in range(4)], round(time.time() - t_start, 2), flush=True)

def pair4(u, v):
    x1 = u & 1
    x2 = (u >> 1) & 1
    z1 = (u >> 2) & 1
    z2 = (u >> 3) & 1
    y1 = v & 1
    y2 = (v >> 1) & 1
    w1 = (v >> 2) & 1
    w2 = (v >> 3) & 1
    return (x1 * w1 + z1 * y1 + x2 * w2 + z2 * y2) & 1

lags = []
seen = set()
for u in range(1, 16):
    for v in range(u + 1, 16):
        if pair4(u, v) == 0:
            key = tuple(sorted((0, u, v, u ^ v)))
            if key not in seen:
                seen.add(key)
                lags.append((u, v))
assert len(lags) == 15, len(lags)

def exp4(t):
    r = 0
    if t & 1:
        r ^= 127
    if t & 2:
        r ^= (127 << 7)
    if t & 4:
        r ^= (127 << 14)
    if t & 8:
        r ^= (127 << 21)
    return r

s0_rows = [(exp4(u), exp4(v)) for u, v in lags]
for r0, r1 in s0_rows:
    assert r0 and r1 and r0 != r1 and symp(r0, r1) == 0

def pauli_vectors_weight(w):
    if w == 0:
        return [0]
    out = []
    for qs in combinations(range(14), w):
        for ls in product((0, 1, 2), repeat=w):
            v = 0
            for q, l in zip(qs, ls):
                if l == 0:
                    v |= (1 << q)
                elif l == 1:
                    v |= (1 << (14 + q))
                else:
                    v |= (1 << q) | (1 << (14 + q))
            out.append(v)
    return out

P862 = [0] + pauli_vectors_weight(1) + pauli_vectors_weight(2)
assert len(P862) == 862

def build_slots(vectors, nslots):
    N = len(vectors)
    arr = np.full((nslots, N), 28, dtype=np.int32)
    for k, p in enumerate(vectors):
        s = 0
        x = p
        while x:
            lb = x & -x
            arr[s, k] = lb.bit_length() - 1
            s += 1
            x ^= lb
        assert s <= nslots
    return [arr[i] for i in range(nslots)]

slots862 = build_slots(P862, 4)
Parr = np.array(P862, dtype=np.uint32)
XP = Parr & np.uint32(16383)
ZP = Parr >> np.uint32(14)
t6_list = []
for r0, r1 in s0_rows:
    x0 = r0 & 16383
    z0 = r0 >> 14
    x1 = r1 & 16383
    z1 = r1 >> 14
    b0 = (np.bitwise_count((XP & np.uint32(z0)) ^ (ZP & np.uint32(x0))) & 1).astype(np.uint32)
    b1 = (np.bitwise_count((XP & np.uint32(z1)) ^ (ZP & np.uint32(x1))) & 1).astype(np.uint32)
    t = (b0 | (b1 << np.uint32(1))) << np.uint32(6)
    t6_list.append(t)

wslots = {}
wvecs = {}
for w in range(1, 5):
    vs = pauli_vectors_weight(w)
    wvecs[w] = vs
    wslots[w] = build_slots(vs, 2 * w)
print('precomp_w', [len(wvecs[w]) for w in range(1, 5)], round(time.time() - t_start, 2), flush=True)

bitpos = np.array([(i + 14 if i < 14 else i - 14) for i in range(28)], dtype=np.uint32)

def rows_to_C(rows):
    arr = np.array(rows, dtype=np.uint32)
    n = len(rows)
    bits = ((arr[:, None] >> bitpos[None, :]) & np.uint32(1)).astype(np.uint32)
    wts = np.array([1 << i for i in range(n)], dtype=np.uint32)[:, None]
    C28 = (bits * wts).sum(axis=0, dtype=np.uint32)
    C = np.zeros(29, dtype=np.uint32)
    C[:28] = C28
    return C

def get_keys(C, slots):
    k = C[slots[0]]
    for s in slots[1:]:
        k = k ^ C[s]
    return k

def build_pair(SA_gens28, SA_piv, NB_basis, coeff_sub):
    SB_basis = []
    for row in coeff_sub:
        vec = 0
        for ci, bv in zip(row, NB_basis):
            if ci:
                vec ^= mulVB[ci * 4096 + bv]
        SB_basis.append(vec)
    SB_gens12 = []
    for v in SB_basis:
        SB_gens12.extend([v, TB12[v], T2B12[v]])
    SB_gens28 = [expandB[g] for g in SB_gens12]
    SB_piv = {}
    for g in SB_gens12:
        gf2_insert(SB_piv, g)
    bstar = None
    for w in NB_basis:
        if not gf2_in(SB_piv, w):
            bstar = w
            break
    assert bstar is not None
    rows = [rowBtoA[g] for g in SB_gens12]
    W = gf2_nullspace(rows, 12)
    NA = extract_gf8(W, TA12, T2A12)
    astar = None
    for w in NA:
        if not gf2_in(SA_piv, w):
            astar = w
            break
    assert astar is not None
    compA = [expandA[astar], expandA[TA12[astar]], expandA[T2A12[astar]]]
    compB = [expandB[bstar], expandB[TB12[bstar]], expandB[T2B12[bstar]]]
    return SA_gens28, SB_gens28, compA, compB

def fast_good_from_rows17(rows17):
    C = rows_to_C(rows17)
    k = get_keys(C, slots862)
    sig = k & np.uint32(2047)
    m = k >> np.uint32(11)
    q = (sig << np.uint32(6)) | m
    q.sort()
    bad = np.any(((q[1:] >> np.uint32(6)) == (q[:-1] >> np.uint32(6))) & (q[1:] != q[:-1]))
    return not bad

def brute_min_d(rows17, maxw=4):
    C = rows_to_C(rows17)
    for w in range(1, maxw + 1):
        k = get_keys(C, wslots[w])
        bad = np.any(((k & np.uint32(2047)) == 0) & ((k >> np.uint32(11)) != 0))
        if bad:
            return w
    return 99

col_check_done = False
for eA in range(4):
    eB = 3 - eA
    dcoef = 4 - eA
    SA = SA_entries[eA][0]
    basis12, gens12, SA_gens28, SA_piv, NB_basis = SA
    cnt = 0
    for coeff_sub in gen_subspaces(dcoef, eB):
        for s0i in (0, 7):
            SA_g, SB_g, compA, compB = build_pair(SA_gens28, SA_piv, NB_basis, coeff_sub)
            rows15 = SA_g + SB_g + compA + compB
            rows17 = [s0_rows[s0i][0], s0_rows[s0i][1]] + rows15
            gens = rows17[:11]
            assert len(gens) == 11 and gf2_rank(gens) == 11
            for i in range(11):
                for j in range(i + 1, 11):
                    assert symp(gens[i], gens[j]) == 0
            assert gf2_rank(rows17) == 17
            fg = fast_good_from_rows17(rows17)
            dm = brute_min_d(rows17, 4)
            assert fg == (dm == 99), (eA, s0i, fg, dm)
            C15 = rows_to_C(rows15)
            k15 = get_keys(C15, slots862)
            bq = ((k15 & np.uint32(511)) << np.uint32(8)) | (k15 >> np.uint32(9))
            q2 = bq | t6_list[s0i]
            q2.sort()
            good2 = not np.any(((q2[1:] >> np.uint32(6)) == (q2[:-1] >> np.uint32(6))) & (q2[1:] != q2[:-1]))
            assert good2 == fg
            if not col_check_done:
                Cchk = rows_to_C(rows17)
                for ii in range(0, len(wvecs[4]), 1600):
                    p = wvecs[4][ii]
                    kc = 0
                    xx = p
                    while xx:
                        lb = xx & -xx
                        kc ^= int(Cchk[lb.bit_length() - 1])
                        xx ^= lb
                    kd = 0
                    for j, row in enumerate(rows17):
                        if symp(p, row):
                            kd |= (1 << j)
                    assert kc == kd
                col_check_done = True
        cnt += 1
        if cnt >= 2:
            break
    print('val_eA', eA, 'cases', cnt, round(time.time() - t_start, 2), flush=True)
print('val_done', flush=True)

found = None
stop_flag = False
checked_pairs = 0
t_scan = time.time()
for eA in range(4):
    if stop_flag:
        break
    eB = 3 - eA
    dcoef = 4 - eA
    for SA in SA_entries[eA]:
        if stop_flag:
            break
        basis12, gens12, SA_gens28, SA_piv, NB_basis = SA
        for coeff_sub in gen_subspaces(dcoef, eB):
            if stop_flag:
                break
            SA_g, SB_g, compA, compB = build_pair(SA_gens28, SA_piv, NB_basis, coeff_sub)
            rows15 = SA_g + SB_g + compA + compB
            assert len(rows15) == 15
            C = rows_to_C(rows15)
            keys = get_keys(C, slots862)
            baseQ = ((keys & np.uint32(511)) << np.uint32(8)) | (keys >> np.uint32(9))
            for s0i in range(15):
                q = baseQ | t6_list[s0i]
                q.sort()
                if not np.any(((q[1:] >> np.uint32(6)) == (q[:-1] >> np.uint32(6))) & (q[1:] != q[:-1])):
                    gens = [s0_rows[s0i][0], s0_rows[s0i][1]] + SA_g + SB_g
                    found = (s0i, gens, SA_g, SB_g, compA, compB)
                    stop_flag = True
                    break
            if stop_flag:
                break
            checked_pairs += 1
            if checked_pairs % 5000 == 0:
                print('P', checked_pairs, 't', round(time.time() - t_scan, 1), 'el', round(time.time() - t_start, 1), flush=True)
            if time.time() - t_start > 830:
                print('TIMEOUT_PARTIAL', checked_pairs, flush=True)
                stop_flag = True
                break

if found is not None:
    s0i, gens, SA_g, SB_g, compA, compB = found
    assert len(gens) == 11 and gf2_rank(gens) == 11
    for i in range(11):
        for j in range(i + 1, 11):
            assert symp(gens[i], gens[j]) == 0
    rows17 = [s0_rows[s0i][0], s0_rows[s0i][1]] + SA_g + SB_g + compA + compB
    assert gf2_rank(rows17) == 17
    dm = brute_min_d(rows17, 4)
    print('CAND_VALIDATE', dm, 'pairs_checked', checked_pairs, 'el', round(time.time() - t_start, 1), flush=True)
    assert dm == 99
    def tostr(v):
        out = []
        for q in range(14):
            xb = (v >> q) & 1
            zb = (v >> (14 + q)) & 1
            if not xb and not zb:
                out.append('I')
            elif xb and not zb:
                out.append('X')
            elif zb and not xb:
                out.append('Z')
            else:
                out.append('Y')
        return ''.join(out)
    strs = [tostr(v) for v in gens]
    cand = {'candidate_type': 'stabilizer_code', 'n': 14, 'k': 3, 'stabilizers': strs}
    print('FRONTIER_CANDIDATE_JSON: ' + json.dumps(cand), flush=True)
    with open('frontier_candidate.json', 'w') as f:
        json.dump(cand, f)
    try:
        with open('frontier_candidate_c7_145.json', 'w') as f:
            json.dump(cand, f)
    except Exception as ex:
        print('wf', ex, flush=True)
else:
    print('SCAN_END pairs', checked_pairs, 'el', round(time.time() - t_start, 1), flush=True)
    if checked_pairs == 86580:
        dead = {'family': 'C7 fixed-point-free (7+7) additive (non-GF4-linear) [[14,3,d]] qubit stabilizer codes', 'reason': 'exhaustive enumeration of all 1,298,700 C7-invariant additive stabilizer subspaces of dim 11 (15 trivial Lagrangians x 86,580 orthogonal A/B pairs): every code has a logical Pauli of weight <=4; no [[14,3,5]] in this family'}
        with open('frontier_dead_end.json', 'w') as f:
            json.dump(dead, f)
        print('DEAD_END_WRITTEN', flush=True)
