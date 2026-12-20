"""Host-side exact verifiers for the 2026-12-18 combinatorial batch.

Families: sorting networks (size / depth), (k,g)-cages, LABS energies, covering arrays,
exact matrix-multiplication schemes (tensor rank), binary linear codes [n,k,d]_2 and
qubit stabilizer codes [[n,k,d]].

Every verifier takes the JSON payload of a ``frontier_candidate.json`` and recomputes the
claimed value from the witness alone; the payload's own claims are ignored. Each returns
``{"valid": True, "target", "kind", "value", "statement", "sha256", "witness"}`` or
``{"valid": False, "errors": [...]}``. ``kind`` is "upper_bound" for minimisation targets
(smaller is better) and "lower_bound" for maximisation targets (minimum distance).

Cost guards keep every check well under a minute; a witness above a guard is rejected with
a message instead of being checked for a long time.
"""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from math import comb
from typing import Any, Callable

import numpy as np

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _sha256(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _fail(ctype: str, *errors: str) -> dict:
    return {"candidate_type": ctype, "valid": False, "errors": list(errors)}


def _is_int(x: Any) -> bool:
    return isinstance(x, (int, np.integer)) and not isinstance(x, bool)


def _int_param(payload: dict, key: str, lo: int, hi: int) -> int | str:
    v = payload.get(key)
    if not _is_int(v):
        return f"'{key}' must be an integer"
    if not lo <= int(v) <= hi:
        return f"'{key}'={v} outside the supported range [{lo}, {hi}]"
    return int(v)


def _bits(row: Any, n: int, what: str) -> list[int] | str:
    """A 0/1 row given as a list of 0/1 ints or a string of '0'/'1'."""
    if isinstance(row, str):
        row = row.replace(" ", "")
        if len(row) != n or any(c not in "01" for c in row):
            return f"{what}: expected a string of {n} characters in '01'"
        return [1 if c == "1" else 0 for c in row]
    if not isinstance(row, list) or len(row) != n or any(not _is_int(b) or int(b) not in (0, 1) for b in row):
        return f"{what}: expected a list of {n} entries in {{0,1}}"
    return [int(b) for b in row]


def _popcount(a: np.ndarray) -> np.ndarray:
    return np.bitwise_count(a)


def _gf2_rank(rows: list[int]) -> int:
    """Rank over GF(2) of integer bit-rows."""
    basis: list[int] = []
    for r in rows:
        for b in basis:
            r = min(r, r ^ b)
        if r:
            basis.append(r)
    return len(basis)


def _span_min_weight(gens: list[int], weight_fn: Callable[[np.ndarray], np.ndarray],
                     exclude_first: int = 0, chunk_bits: int = 22) -> int:
    """Minimum weight over all XOR-combinations of ``gens`` outside span(gens[:exclude_first]).

    With exclude_first=0 this is the minimum over all nonzero combinations (gens must be
    independent). Exact: inner generators gens[:c] form a numpy table of 2**c words, the
    outer generators gens[c:] are enumerated in a Python loop.
    """
    m = len(gens)
    E = exclude_first
    c = min(m, chunk_bits)
    inner, outer = gens[:c], gens[c:]
    table = np.zeros(1, dtype=np.uint64)
    for g in inner:
        table = np.concatenate([table, table ^ np.uint64(g)])
    idx_hi_zero = None
    if E < c:
        idx = np.arange(table.size, dtype=np.uint64)
        idx_hi_zero = (idx >> np.uint64(E)) == 0  # inner combos using only excluded gens (incl. zero)
    best = 1 << 30
    for oi in range(1 << len(outer)):
        if E >= c and (oi >> (E - c)) == 0:
            continue  # every combo in this block lies in the excluded span
        acc = 0
        for j in range(len(outer)):
            if oi >> j & 1:
                acc ^= outer[j]
        vals = table ^ np.uint64(acc) if acc else table
        w = weight_fn(vals)
        if E < c and oi == 0:
            w = w[~idx_hi_zero]
        if w.size:
            best = min(best, int(w.min()))
    return best


# ---------------------------------------------------------------------------
# 1. sorting networks
# ---------------------------------------------------------------------------

SORTNET_MAX_N = 24
SORTNET_MAX_COMPARATORS = 4000


def verify_sorting_network(payload: dict) -> dict:
    """Comparator network on n wires; checked on all 2**n 0/1 inputs (0-1 principle).

    payload: {"candidate_type": "sorting_network", "n": 17, "objective": "size"|"depth",
              "comparators": [[i, j], ...]}  (0-based wires, i != j; min goes to min(i,j)).
    Layers may be given instead as "layers": [[[i,j],...], ...]; they are flattened in order.
    """
    ctype = "sorting_network"
    n = _int_param(payload, "n", 2, SORTNET_MAX_N)
    if isinstance(n, str):
        return _fail(ctype, n)
    objective = payload.get("objective")
    if objective not in (None, "size", "depth"):
        return _fail(ctype, "'objective' must be 'size' or 'depth' (or omitted)")
    comps_raw = payload.get("comparators")
    if comps_raw is None and isinstance(payload.get("layers"), list):
        comps_raw = [c for layer in payload["layers"] if isinstance(layer, list) for c in layer]
    if not isinstance(comps_raw, list) or not comps_raw:
        return _fail(ctype, "'comparators' must be a non-empty list of [i, j] pairs")
    if len(comps_raw) > SORTNET_MAX_COMPARATORS:
        return _fail(ctype, f"more than {SORTNET_MAX_COMPARATORS} comparators")
    comps: list[tuple[int, int]] = []
    for c in comps_raw:
        if not (isinstance(c, (list, tuple)) and len(c) == 2 and all(_is_int(x) for x in c)):
            return _fail(ctype, f"bad comparator {str(c)[:40]}")
        a, b = int(c[0]), int(c[1])
        if not (0 <= a < n and 0 <= b < n) or a == b:
            return _fail(ctype, f"comparator {c} out of range for n={n}")
        comps.append((min(a, b), max(a, b)))
    # wires as bitsets over all 2**n inputs: input x has bit w of x on wire w
    total = 1 << n
    if n >= 6:
        words = total // 64
        base = np.arange(words, dtype=np.uint64)
        wires = []
        pattern64 = [0] * 6
        for w in range(6):
            p = 0
            for x in range(64):
                if x >> w & 1:
                    p |= 1 << x
            pattern64[w] = p
        for w in range(n):
            if w < 6:
                wires.append(np.full(words, np.uint64(pattern64[w]), dtype=np.uint64))
            else:
                on = ((base >> np.uint64(w - 6)) & np.uint64(1)).astype(bool)
                wires.append(np.where(on, np.uint64(0xFFFFFFFFFFFFFFFF), np.uint64(0)).astype(np.uint64))
    else:
        wires = [np.array([sum(1 << x for x in range(total) if x >> w & 1)], dtype=np.uint64) for w in range(n)]
    for a, b in comps:
        lo = wires[a] & wires[b]
        hi = wires[a] | wires[b]
        wires[a], wires[b] = lo, hi
    for w in range(n - 1):
        # sorted ascending: wire w must be <= wire w+1, i.e. no input with 1 on w and 0 on w+1
        bad = wires[w] & ~wires[w + 1]
        if n < 6:
            bad &= np.uint64((1 << total) - 1)
        if np.any(bad):
            return _fail(ctype, f"network does not sort: some 0/1 input leaves wire {w} > wire {w + 1}")
    # depth = longest dependency chain when comparators are scheduled as early as possible
    ready = [0] * n
    for a, b in comps:
        layer = max(ready[a], ready[b]) + 1
        ready[a] = ready[b] = layer
    depth = max(ready)
    size = len(comps)
    # one network answers two questions; report it against the record it beats (or matches) best,
    # whatever 'objective' says, so a depth record submitted as 'size' (or vice versa) is not lost
    scores = {}
    for obj, val in (("size", size), ("depth", depth)):
        ref = V2_SOTA_BASELINES.get(f"sortnet_{obj}(n={n})")
        if ref and "upper" in ref:
            scores[obj] = val - ref["upper"]
    if scores and min(scores.values()) < 0:
        objective = min(scores, key=scores.get)
    elif objective is None:
        objective = "depth" if scores.get("depth", 1) <= 0 and scores.get("size", 1) > 0 else "size"
    value = size if objective == "size" else depth
    target = f"sortnet_{objective}(n={n})"
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "upper_bound", "value": value,
        "n": n, "size": size, "depth": depth,
        "statement": f"a {n}-input sorting network with {size} comparators and depth {depth}, so {target} <= {value}",
        "sha256": _sha256({"n": n, "comparators": comps}), "witness": {"n": n, "comparators": [list(c) for c in comps]},
    }


# ---------------------------------------------------------------------------
# 2. (k,g)-cages
# ---------------------------------------------------------------------------

CAGE_MAX_VERTICES = 5000


def verify_cage_graph(payload: dict) -> dict:
    """k-regular simple graph of girth >= g; value = number of vertices (upper bound on n(k,g)).

    Since n(k,g) is strictly increasing in g, a k-regular graph of girth >= g on n vertices
    shows n(k,g) <= n. payload: {"candidate_type": "cage_graph", "k": 3, "g": 13, "n": 272,
    "edges": [[u, v], ...]} or "adjacency_lists": [[...], ...] (0-based vertices).
    """
    ctype = "cage_graph"
    k = _int_param(payload, "k", 3, 20)
    g = _int_param(payload, "g", 3, 40)
    n = _int_param(payload, "n", 1, CAGE_MAX_VERTICES)
    for p in (k, g, n):
        if isinstance(p, str):
            return _fail(ctype, p)
    adj: list[set[int]] = [set() for _ in range(n)]
    if isinstance(payload.get("edges"), list):
        edges_raw = payload["edges"]
        if len(edges_raw) > n * k:
            return _fail(ctype, "too many edges")
        for e in edges_raw:
            if not (isinstance(e, (list, tuple)) and len(e) == 2 and all(_is_int(x) for x in e)):
                return _fail(ctype, f"bad edge {str(e)[:40]}")
            u, v = int(e[0]), int(e[1])
            if not (0 <= u < n and 0 <= v < n) or u == v:
                return _fail(ctype, f"edge {e} out of range or a loop")
            if v in adj[u]:
                return _fail(ctype, f"repeated edge {e}")
            adj[u].add(v)
            adj[v].add(u)
    elif isinstance(payload.get("adjacency_lists"), list) and len(payload["adjacency_lists"]) == n:
        for u, nb in enumerate(payload["adjacency_lists"]):
            if not isinstance(nb, list) or not all(_is_int(x) and 0 <= int(x) < n and int(x) != u for x in nb):
                return _fail(ctype, f"bad adjacency list for vertex {u}")
            if len(set(int(x) for x in nb)) != len(nb):
                return _fail(ctype, f"repeated neighbour at vertex {u}")
            adj[u] = set(int(x) for x in nb)
        for u in range(n):
            for v in adj[u]:
                if u not in adj[v]:
                    return _fail(ctype, f"adjacency not symmetric at ({u},{v})")
    else:
        return _fail(ctype, "give 'edges' or 'adjacency_lists' (length n)")
    bad = [u for u in range(n) if len(adj[u]) != k]
    if bad:
        return _fail(ctype, f"not {k}-regular: vertex {bad[0]} has degree {len(adj[bad[0]])}")
    # girth by BFS from every vertex, stopped once a cycle shorter than g is impossible to miss
    girth = 1 << 30
    half = g // 2 + 1
    nbrs = [sorted(a) for a in adj]
    for s in range(n):
        dist = {s: 0}
        parent = {s: -1}
        frontier = [s]
        d = 0
        while frontier and d < half:
            nxt = []
            for u in frontier:
                for v in nbrs[u]:
                    if v == parent[u]:
                        continue
                    if v in dist:
                        girth = min(girth, dist[u] + dist[v] + 1)
                    else:
                        dist[v] = d + 1
                        parent[v] = u
                        nxt.append(v)
            frontier = nxt
            d += 1
        if girth < g:
            return _fail(ctype, f"graph has a cycle of length {girth} < g={g} (through vertex {s})")
    edges = sorted((u, v) for u in range(n) for v in adj[u] if u < v)
    target = f"cage({k},{g})"
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "upper_bound", "value": n,
        "girth_at_least": g, "girth_exact": girth if girth < (1 << 30) else None,
        "statement": f"{k}-regular graph on {n} vertices with girth >= {g}, so n({k},{g}) <= {n}",
        "sha256": _sha256({"n": n, "edges": edges}), "witness": {"n": n, "edges": [list(e) for e in edges]},
    }


# ---------------------------------------------------------------------------
# 3. LABS
# ---------------------------------------------------------------------------

LABS_MAX_N = 2000


def verify_labs_sequence(payload: dict) -> dict:
    """Binary sequence of length N; value = E(s) = sum_{k=1}^{N-1} C_k^2 (smaller is better).

    payload: {"candidate_type": "labs_sequence", "N": 107, "sequence": "+-+--..." or "0110..."
              or [1,-1,...]}
    """
    ctype = "labs_sequence"
    N = _int_param(payload, "N", 3, LABS_MAX_N)
    if isinstance(N, str):
        return _fail(ctype, N)
    seq = payload.get("sequence")
    if isinstance(seq, str):
        s = seq.replace(" ", "")
        if set(s) <= {"+", "-"}:
            vals = [1 if c == "+" else -1 for c in s]
        elif set(s) <= {"0", "1"}:
            vals = [1 if c == "1" else -1 for c in s]
        else:
            return _fail(ctype, "sequence string must use only '+-' or only '01'")
    elif isinstance(seq, list) and all(_is_int(x) and int(x) in (1, -1) for x in seq):
        vals = [int(x) for x in seq]
    elif isinstance(seq, list) and all(_is_int(x) and int(x) in (0, 1) for x in seq):
        vals = [1 if int(x) == 1 else -1 for x in seq]
    else:
        return _fail(ctype, "'sequence' must be a '+-' or '01' string or a list of +-1 / 0-1")
    if len(vals) != N:
        return _fail(ctype, f"sequence length {len(vals)} != N={N}")
    a = np.array(vals, dtype=np.int64)
    corr = np.correlate(a, a, mode="full")[N:]  # C_1 .. C_{N-1}
    energy = int(np.sum(corr * corr))
    norm = "".join("+" if v == 1 else "-" for v in vals)
    target = f"LABS_E(N={N})"
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "upper_bound", "value": energy,
        "merit_factor": N * N / (2 * energy) if energy else None,
        "statement": f"a +-1 sequence of length {N} with sidelobe energy {energy}, so min E_{N} <= {energy}",
        "sha256": _sha256({"N": N, "sequence": norm}), "witness": {"N": N, "sequence": norm},
    }


# ---------------------------------------------------------------------------
# 4. covering arrays
# ---------------------------------------------------------------------------

CA_MAX_TUPLES = 400_000
CA_MAX_ROWS = 5000


def verify_covering_array(payload: dict) -> dict:
    """N x k array over {0..v-1} in which every t columns show all v**t tuples; value = N.

    payload: {"candidate_type": "covering_array", "t": 3, "k": 12, "v": 3, "rows": [[...], ...]}
    """
    ctype = "covering_array"
    t = _int_param(payload, "t", 2, 6)
    v = _int_param(payload, "v", 2, 10)
    k = _int_param(payload, "k", 2, 200)
    for p in (t, v, k):
        if isinstance(p, str):
            return _fail(ctype, p)
    if t > k:
        return _fail(ctype, "t > k")
    if comb(k, t) > CA_MAX_TUPLES:
        return _fail(ctype, f"C(k,t)={comb(k, t)} column sets exceed the verifier budget {CA_MAX_TUPLES}")
    rows = payload.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) > CA_MAX_ROWS:
        return _fail(ctype, f"'rows' must be a non-empty list of at most {CA_MAX_ROWS} rows")
    for i, r in enumerate(rows):
        if not isinstance(r, list) or len(r) != k or not all(_is_int(x) and 0 <= int(x) < v for x in r):
            return _fail(ctype, f"row {i} must be a list of {k} integers in [0,{v})")
    A = np.array(rows, dtype=np.int64)
    N = A.shape[0]
    need = v ** t
    if N < need:
        return _fail(ctype, f"N={N} < v^t={need}: impossible")
    from itertools import combinations
    weights = np.array([v ** (t - 1 - i) for i in range(t)], dtype=np.int64)
    for cols in combinations(range(k), t):
        codes = A[:, cols] @ weights
        if np.unique(codes).size != need:
            return _fail(ctype, f"columns {list(cols)} miss {need - np.unique(codes).size} of the {need} tuples")
    target = f"CAN({t},{k},{v})"
    canon = sorted(tuple(int(x) for x in r) for r in rows)
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "upper_bound", "value": N,
        "statement": f"a covering array CA({N};{t},{k},{v}), so {target} <= {N}",
        "sha256": _sha256({"t": t, "k": k, "v": v, "rows": canon}), "witness": {"t": t, "k": k, "v": v, "rows": [list(r) for r in canon]},
    }


# ---------------------------------------------------------------------------
# 5. matrix multiplication schemes
# ---------------------------------------------------------------------------

MM_MAX_DIM = 8
MM_MAX_RANK = 400


MM_MAX_ABS = 10 ** 12
MM_MAX_SCALE_BITS = 256
_RATIONAL_RE = __import__("re").compile(r"^-?\d{1,13}(/\d{1,13})?$")


def _parse_rational(x: Any) -> Fraction | None:
    """Integer or 'p/q' string with |p|, q <= 10**12 (no exponent/decimal notation: bounded cost)."""
    if _is_int(x):
        v = int(x)
        return Fraction(v) if abs(v) <= MM_MAX_ABS else None
    if isinstance(x, str) and _RATIONAL_RE.match(x.strip()):
        try:
            f = Fraction(x.strip())
        except (ValueError, ZeroDivisionError):
            return None
        if abs(f.numerator) <= MM_MAX_ABS and f.denominator <= MM_MAX_ABS:
            return f
    return None


def verify_matmul_scheme(payload: dict) -> dict:
    """Bilinear algorithm for <m,k,n> (A is m x k, B is k x n) with r products.

    payload: {"candidate_type": "matmul_scheme", "m":3, "k":3, "n":4, "field": "Z"|"Q"|"F2",
              "U": r rows of m*k, "V": r rows of k*n, "W": r rows of m*n}
    Product t is (sum_ij U[t][i*k+j] A[i][j]) * (sum_jl V[t][j*n+l] B[j][l]) and
    C[i][l] = sum_t W[t][i*n+l] * product_t. Checked exactly against the matrix product tensor
    (over Z / Q in exact rational arithmetic; over F2 mod 2). Entries: integers, or for Q also
    strings like "1/2". value = r (number of rows).
    """
    ctype = "matmul_scheme"
    dims = []
    for key in ("m", "k", "n"):
        p = _int_param(payload, key, 1, MM_MAX_DIM)
        if isinstance(p, str):
            return _fail(ctype, p)
        dims.append(p)
    m, kk, n = dims
    field = payload.get("field", "Z")
    if field not in ("Z", "Q", "F2"):
        return _fail(ctype, "'field' must be 'Z', 'Q' or 'F2'")
    mats = {}
    r = None
    for name, width in (("U", m * kk), ("V", kk * n), ("W", m * n)):
        M = payload.get(name)
        if not isinstance(M, list) or not M or len(M) > MM_MAX_RANK:
            return _fail(ctype, f"'{name}' must be a list of 1..{MM_MAX_RANK} rows")
        if r is None:
            r = len(M)
        elif len(M) != r:
            return _fail(ctype, f"U, V, W must have the same number of rows (got {r} and {len(M)})")
        rows = []
        for t, row in enumerate(M):
            if not isinstance(row, list) or len(row) != width:
                return _fail(ctype, f"{name}[{t}] must have {width} entries")
            parsed = [_parse_rational(x) for x in row]
            if any(x is None for x in parsed):
                return _fail(ctype, f"{name}[{t}] has an entry that is not an integer or 'p/q' with |p|, q <= 10**12")
            if field in ("Z", "F2") and any(x.denominator != 1 for x in parsed):
                return _fail(ctype, f"{name}[{t}] has a non-integer entry but field={field}")
            rows.append(parsed)
        mats[name] = rows
    # scale to integers: each matrix by the lcm of its denominators (exact)
    from math import lcm
    ints = {}
    scale = 1
    for name, rows in mats.items():
        L = 1
        for row in rows:
            for x in row:
                L = lcm(L, x.denominator)
        if L.bit_length() > MM_MAX_SCALE_BITS:
            return _fail(ctype, f"common denominator of {name} exceeds 2**{MM_MAX_SCALE_BITS}")
        scale *= L
        arr = [[int(x * L) for x in row] for row in rows]
        if field == "F2":
            arr = [[x % 2 for x in row] for row in arr]
        ints[name] = np.array(arr, dtype=object)
    U, V, W = ints["U"], ints["V"], ints["W"]
    # T[a, b, c] = sum_t U[t,a] V[t,b] W[t,c]
    T = np.einsum("ta,tb,tc->abc", U, V, W)
    target_T = np.zeros((m * kk, kk * n, m * n), dtype=object)
    for i in range(m):
        for j in range(kk):
            for l in range(n):
                target_T[i * kk + j, j * n + l, i * n + l] = scale
    if field == "F2":
        ok = np.all((T - target_T) % 2 == 0)
    else:
        ok = np.all(T == target_T)
    if not ok:
        diff = np.argwhere(((T - target_T) % 2 != 0) if field == "F2" else (T != target_T))
        a, b, c = (int(x) for x in diff[0])
        return _fail(ctype, f"scheme does not reproduce the <{m},{kk},{n}> tensor; first wrong entry at "
                            f"A-index {a}, B-index {b}, C-index {c} ({len(diff)} wrong entries)")
    a, b, c = sorted((m, kk, n))  # rank is invariant under permutations of the format
    target = f"matmul_rank<{a},{b},{c}>[{field}]"
    canon = {name: [[str(x) for x in row] for row in mats[name]] for name in ("U", "V", "W")}
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "upper_bound", "value": int(r),
        "statement": f"an exact bilinear algorithm for <{m},{kk},{n}> over {field} with {r} multiplications, "
                     f"so the rank of <{a},{b},{c}> (any order) over {field} is <= {r}",
        "sha256": _sha256({"m": m, "k": kk, "n": n, "field": field, **canon}),
        "witness": {"m": m, "k": kk, "n": n, "field": field, **canon},
    }


# ---------------------------------------------------------------------------
# 6. binary linear codes
# ---------------------------------------------------------------------------

CODE_MAX_N = 64
CODE_MAX_ENUM_BITS = 34


def verify_binary_linear_code(payload: dict) -> dict:
    """[n,k,d]_2 code from a k x n generator matrix; value = exact minimum distance d.

    payload: {"candidate_type": "binary_linear_code", "n": 40, "k": 20,
              "generator": [k rows, each a '0101..' string or list of 0/1]}
    """
    ctype = "binary_linear_code"
    n = _int_param(payload, "n", 2, CODE_MAX_N)
    k = _int_param(payload, "k", 1, CODE_MAX_N)
    for p in (n, k):
        if isinstance(p, str):
            return _fail(ctype, p)
    if k > n:
        return _fail(ctype, "k > n")
    G = payload.get("generator")
    if not isinstance(G, list) or len(G) != k:
        return _fail(ctype, f"'generator' must have exactly k={k} rows")
    rows = []
    for i, row in enumerate(G):
        b = _bits(row, n, f"generator row {i}")
        if isinstance(b, str):
            return _fail(ctype, b)
        rows.append(sum(bit << j for j, bit in enumerate(b)))
    if _gf2_rank(rows) != k:
        return _fail(ctype, f"generator rows are linearly dependent (rank {_gf2_rank(rows)} < k={k})")
    if k > CODE_MAX_ENUM_BITS:
        return _fail(ctype, f"k={k} > {CODE_MAX_ENUM_BITS}: exact minimum distance by enumeration is too costly here")
    d = _span_min_weight(rows, _popcount)
    canon = ["".join(str(r >> j & 1) for j in range(n)) for r in rows]
    target = f"BLC_d[n={n},k={k}]"
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "lower_bound", "value": d,
        "statement": f"a binary linear [{n},{k},{d}] code, so the largest d for [{n},{k}]_2 is >= {d}",
        "sha256": _sha256({"n": n, "k": k, "generator": canon}), "witness": {"n": n, "k": k, "generator": canon},
    }


# ---------------------------------------------------------------------------
# 7. qubit stabilizer codes
# ---------------------------------------------------------------------------

QECC_MAX_N = 32
QECC_MAX_ENUM_BITS = 34


def _parse_pauli(s: Any, n: int, what: str) -> tuple[int, int] | str:
    """'XIZY..' (optional leading sign) -> (x_bits, z_bits)."""
    if not isinstance(s, str):
        return f"{what}: expected a Pauli string"
    s = s.strip().lstrip("+-").lstrip("i").upper()
    if len(s) != n or any(c not in "IXYZ" for c in s):
        return f"{what}: expected {n} characters in 'IXYZ'"
    x = z = 0
    for j, c in enumerate(s):
        if c in "XY":
            x |= 1 << j
        if c in "ZY":
            z |= 1 << j
    return x, z


def verify_stabilizer_code(payload: dict) -> dict:
    """[[n,k,d]] qubit stabilizer code from n-k commuting independent Pauli generators.

    value = exact d = min weight of N(S) \\ S (k >= 1), computed by enumerating N(S).
    payload: {"candidate_type": "stabilizer_code", "n": 20, "k": 2,
              "stabilizers": ["XZZXI...", ...]}   (n-k strings over IXYZ)
    """
    ctype = "stabilizer_code"
    n = _int_param(payload, "n", 2, QECC_MAX_N)
    k = _int_param(payload, "k", 1, QECC_MAX_N)
    for p in (n, k):
        if isinstance(p, str):
            return _fail(ctype, p)
    if k >= n:
        return _fail(ctype, "need 1 <= k < n")
    S = payload.get("stabilizers")
    if not isinstance(S, list) or len(S) != n - k:
        return _fail(ctype, f"'stabilizers' must list exactly n-k={n - k} Pauli strings")
    gens = []
    for i, s in enumerate(S):
        p = _parse_pauli(s, n, f"stabilizer {i}")
        if isinstance(p, str):
            return _fail(ctype, p)
        gens.append(p)

    def sympl(a: tuple[int, int], b: tuple[int, int]) -> int:
        return (bin(a[0] & b[1]).count("1") + bin(a[1] & b[0]).count("1")) & 1

    for i in range(len(gens)):
        for j in range(i + 1, len(gens)):
            if sympl(gens[i], gens[j]):
                return _fail(ctype, f"stabilizers {i} and {j} anticommute")
    packed = [x | (z << n) for x, z in gens]
    if _gf2_rank(packed) != n - k:
        return _fail(ctype, f"stabilizers are not independent (rank {_gf2_rank(packed)} < n-k={n - k})")
    # N(S) = {p : sympl(p, s) = 0 for all s}. Solve the linear system over GF(2) on 2n bits.
    # row for generator s: coefficient of p's x_j is s.z_j, of p's z_j is s.x_j.
    eqs = [z | (x << n) for x, z in gens]  # acts on packed p = x | z<<n
    # nullspace basis of eqs (as bit-vectors of length 2n)
    pivots: dict[int, int] = {}
    reduced = []
    for e in eqs:
        for pc, row in pivots.items():
            if e >> pc & 1:
                e ^= row
        if e:
            pc = e.bit_length() - 1
            for key in list(pivots):
                if pivots[key] >> pc & 1:
                    pivots[key] ^= e
            pivots[pc] = e
            reduced.append(e)
    free = [c for c in range(2 * n) if c not in pivots]
    null = []
    for f in free:
        vec = 1 << f
        for pc, row in pivots.items():
            if row >> f & 1:
                vec |= 1 << pc
        null.append(vec)
    if len(null) != n + k:
        return _fail(ctype, f"internal: normalizer dimension {len(null)} != n+k={n + k}")
    # order basis as [stabilizer generators | complement] so combos using only the first n-k are in S
    basis = list(packed)
    span_rank = _gf2_rank(basis)
    for vct in null:
        if _gf2_rank(basis + [vct]) > span_rank:
            basis.append(vct)
            span_rank += 1
    if len(basis) != n + k:
        return _fail(ctype, "internal: could not extend S to a basis of N(S)")
    mask = np.uint64((1 << n) - 1)

    def pauli_weight(vals: np.ndarray) -> np.ndarray:
        return _popcount((vals & mask) | (vals >> np.uint64(n)))

    if n + k <= QECC_MAX_ENUM_BITS:
        d = _span_min_weight(basis, pauli_weight, exclude_first=n - k)
    else:
        d = _qecc_distance_by_weight(n, gens, packed)
        if isinstance(d, str):
            return _fail(ctype, d)
    canon = []
    for x, z in gens:
        canon.append("".join("Y" if (x >> j & 1 and z >> j & 1) else "X" if x >> j & 1 else "Z" if z >> j & 1 else "I"
                             for j in range(n)))
    target = f"QECC_d[[n={n},k={k}]]"
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "lower_bound", "value": d,
        "statement": f"a [[{n},{k},{d}]] qubit stabilizer code, so the largest d for [[{n},{k}]] is >= {d}",
        "sha256": _sha256({"n": n, "k": k, "stabilizers": sorted(canon)}),
        "witness": {"n": n, "k": k, "stabilizers": canon},
    }


QECC_LOW_WEIGHT_BUDGET = 60_000_000


def _qecc_distance_by_weight(n: int, gens: list[tuple[int, int]], packed: list[int]) -> int | str:
    """Exact distance by testing all Paulis of weight 1, 2, ... until one lies in N(S) \\ S.

    Used when 2**(n+k) is too large but the distance is small (cost sum_w C(n,w) 3**w).
    """
    from itertools import combinations, product

    # S membership: reduce against an echelon basis of the packed stabilizers
    ech: dict[int, int] = {}
    for v in packed:
        for pc in sorted(ech, reverse=True):
            if v >> pc & 1:
                v ^= ech[pc]
        if v:
            ech[v.bit_length() - 1] = v

    def in_span(v: int) -> bool:
        for pc in sorted(ech, reverse=True):
            if v >> pc & 1:
                v ^= ech[pc]
        return v == 0

    gx = np.array([x for x, _ in gens], dtype=np.uint64)
    gz = np.array([z for _, z in gens], dtype=np.uint64)
    spent = 0
    for w in range(1, n + 1):
        patterns = list(product((1, 2, 3), repeat=w))  # 1=X, 2=Z, 3=Y
        spent += comb(n, w) * len(patterns)
        if spent > QECC_LOW_WEIGHT_BUDGET:
            return (f"exact distance needs more than {QECC_LOW_WEIGHT_BUDGET} weight-<= {w} checks and 2**(n+k) "
                    f"exceeds 2**{QECC_MAX_ENUM_BITS}: too costly for the host verifier")
        pat = np.array(patterns, dtype=np.uint8)
        for support in combinations(range(n), w):
            bits = np.array([1 << q for q in support], dtype=np.uint64)
            xs = np.bitwise_or.reduce(np.where((pat & 1) == 1, bits, np.uint64(0)), axis=1)
            zs = np.bitwise_or.reduce(np.where((pat & 2) == 2, bits, np.uint64(0)), axis=1)
            # symplectic product with every generator must be 0
            sp = (_popcount(xs[:, None] & gz[None, :]) + _popcount(zs[:, None] & gx[None, :])) & 1
            ok = ~np.any(sp, axis=1)
            for i in np.nonzero(ok)[0]:
                if not in_span(int(xs[i]) | (int(zs[i]) << n)):
                    return w
    return "internal: no logical operator found"


V2_VERIFIERS: dict[str, Callable[[dict], dict]] = {
    "sorting_network": verify_sorting_network,
    "cage_graph": verify_cage_graph,
    "labs_sequence": verify_labs_sequence,
    "covering_array": verify_covering_array,
    "matmul_scheme": verify_matmul_scheme,
    "binary_linear_code": verify_binary_linear_code,
    "stabilizer_code": verify_stabilizer_code,
}

# From the 2026-12-18 literature check (5 research agents + 1 adversarial re-check; one stale value
# corrected: cage(3,14) 384 -> 372). Keys are the "target" strings the verifiers emit. "upper" targets
# are minimisation records (a strictly smaller witness value is an advance); "lower" are maximisation.
V2_SOTA_BASELINES: dict[str, dict[str, Any]] = {
    'sortnet_size(n=14)': {'upper': 51, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 47},
    'sortnet_size(n=15)': {'upper': 56, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 51},
    'sortnet_size(n=17)': {'upper': 71, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 60},
    'sortnet_size(n=18)': {'upper': 77, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 65},
    'sortnet_size(n=19)': {'upper': 85, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 70},
    'sortnet_size(n=20)': {'upper': 91, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 75},
    'sortnet_depth(n=18)': {'upper': 11, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 10},
    'sortnet_depth(n=19)': {'upper': 11, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 10},
    'sortnet_depth(n=20)': {'upper': 11, 'source': "Dobbelaere sorting_networks.html (updated 2026-12-12); lower bounds after the 2026-11-20 revert; Tomar's Zenodo S(N) claims not accepted there", 'checked_utc': '2026-12-18', 'proven_lower': 10},
    'cage(3,13)': {'upper': 272, 'source': 'arXiv:2511.07247v3 Table 2 (27 Nov 2026, EJC 33(3) P3.48); House of Graphs cage directory', 'checked_utc': '2026-12-18', 'proven_lower': 202},
    'cage(3,14)': {'upper': 372, 'source': 'Exoo-Kolokolnikov arXiv:2611.09000 (Nov 2026; previous 384)', 'checked_utc': '2026-12-18', 'proven_lower': 258},
    'cage(4,9)': {'upper': 270, 'source': 'arXiv:2511.07247v3 Table 2 (27 Nov 2026, EJC 33(3) P3.48); House of Graphs cage directory', 'checked_utc': '2026-12-18', 'proven_lower': 162},
    'cage(4,10)': {'upper': 320, 'source': 'arXiv:2511.07247v3 Table 2 (27 Nov 2026, EJC 33(3) P3.48); House of Graphs cage directory', 'checked_utc': '2026-12-18', 'proven_lower': 243},
    'cage(5,7)': {'upper': 152, 'source': 'arXiv:2511.07247v3 Table 2 (27 Nov 2026, EJC 33(3) P3.48); House of Graphs cage directory', 'checked_utc': '2026-12-18', 'proven_lower': 108},
    'cage(6,7)': {'upper': 294, 'source': 'arXiv:2511.07247v3 Table 2 (27 Nov 2026, EJC 33(3) P3.48); House of Graphs cage directory', 'checked_utc': '2026-12-18', 'proven_lower': 188},
    'LABS_E(N=67)': {'upper': 241, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'LABS_E(N=70)': {'upper': 295, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'LABS_E(N=74)': {'upper': 341, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'LABS_E(N=75)': {'upper': 329, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'LABS_E(N=84)': {'upper': 430, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'LABS_E(N=85)': {'upper': 414, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'LABS_E(N=92)': {'upper': 498, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'LABS_E(N=100)': {'upper': 578, 'source': 'QOBLIB 02-labs best known (Knauer 2004 via Boskovic git_labs; README 2026-10-19); optima proven only for N<=66', 'checked_utc': '2026-12-18'},
    'CAN(3,17,3)': {'upper': 58, 'source': 'coveringarraytools.org (Colbourn tables; changes up to 2026-12-15)', 'checked_utc': '2026-12-18'},
    'CAN(3,22,3)': {'upper': 66, 'source': 'coveringarraytools.org (Colbourn tables; changes up to 2026-12-15)', 'checked_utc': '2026-12-18'},
    'CAN(3,15,4)': {'upper': 124, 'source': 'coveringarraytools.org (Colbourn tables; changes up to 2026-12-15)', 'checked_utc': '2026-12-18'},
    'CAN(4,20,3)': {'upper': 271, 'source': 'coveringarraytools.org (Colbourn tables; changes up to 2026-12-15)', 'checked_utc': '2026-12-18'},
    'matmul_rank<2,4,5>[Z]': {'upper': 33, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<2,4,5>[Q]': {'upper': 32, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<3,3,6>[Z]': {'upper': 42, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<3,3,6>[Q]': {'upper': 40, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<4,5,5>[Z]': {'upper': 76, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<4,5,5>[Q]': {'upper': 76, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<4,5,5>[F2]': {'upper': 73, 'source': 'Arai-Ichikawa-Hukushima arXiv:2312.16960', 'checked_utc': '2026-12-18'},
    'matmul_rank<4,4,5>[Z]': {'upper': 61, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<4,4,5>[Q]': {'upper': 61, 'source': 'Perminov FastMatrixMultiplication ranks.md (2026-12-12); Lille FMM catalogue', 'checked_utc': '2026-12-18'},
    'matmul_rank<4,4,5>[F2]': {'upper': 60, 'source': 'Kauers-Moosbauer flip graphs (F2)', 'checked_utc': '2026-12-18'},
    'QECC_d[[n=14,k=3]]': {'lower': 4, 'source': 'codetables.de QECC (q=4) table; no qubit changes since 2024-08-28; 2026 Zenodo/OpenRSI claims checked', 'checked_utc': '2026-12-18', 'proven_upper': 5},
    'QECC_d[[n=21,k=9]]': {'lower': 4, 'source': 'codetables.de QECC (q=4) table; no qubit changes since 2024-08-28; 2026 Zenodo/OpenRSI claims checked', 'checked_utc': '2026-12-18', 'proven_upper': 5},
    'QECC_d[[n=23,k=1]]': {'lower': 7, 'source': 'codetables.de QECC (q=4) table; no qubit changes since 2024-08-28; 2026 Zenodo/OpenRSI claims checked', 'checked_utc': '2026-12-18', 'proven_upper': 9},
    'QECC_d[[n=23,k=14]]': {'lower': 3, 'source': 'codetables.de QECC (q=4) table; no qubit changes since 2024-08-28; 2026 Zenodo/OpenRSI claims checked', 'checked_utc': '2026-12-18', 'proven_upper': 4},
}
