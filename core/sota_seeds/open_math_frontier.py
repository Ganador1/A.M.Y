"""Host-side exact verifiers and external baselines for ten open finite-witness math problems.

Each verifier takes the JSON payload a sandbox experiment wrote to
``frontier_candidate.json`` (or printed as ``FRONTIER_CANDIDATE_JSON:``) and
re-checks the witness from scratch with plain Python. Nothing here trusts the
generating script: a candidate becomes a frontier record only if the verifier
returns ``valid=True``.

Baselines are the best published values found by a literature check on
2026-12-16 (sources in ``OPEN_MATH_SOTA_BASELINES``). A strict advance over a
baseline is a CANDIDATE that still needs a human priority check against the
literature before anyone calls it a record.
"""
from __future__ import annotations

import hashlib
import json
from itertools import combinations
from typing import Any, Callable

BASELINE_CHECKED_UTC = "2026-12-16"

# target -> external published bounds. "lower" = the best published witness shows value >= lower.
OPEN_MATH_SOTA_BASELINES: dict[str, dict[str, Any]] = {
    "R(4,6)": {"lower": 36, "upper": 41, "source": "lower: Exoo 2012 (EJC 19(1) P66); upper 41: Radziszowski dynamic survey", "checked_utc": BASELINE_CHECKED_UTC},
    "R(3,10)": {"lower": 40, "upper": 41, "source": "lower: Exoo 1989; upper: Angeltveit, EJC 32(4) P30 (2025)", "checked_utc": BASELINE_CHECKED_UTC},
    "R(5,5)": {"lower": 43, "upper": 46, "source": "lower: Exoo 1989; upper: Angeltveit-McKay arXiv:2409.15709", "checked_utc": BASELINE_CHECKED_UTC},
    "R(3,3,3,3)": {"lower": 51, "upper": 62, "source": "lower: Chung 1973; upper 62: Fettes-Kramer-Radziszowski 2004 (preprint arXiv:2610.36648 claims 60)", "checked_utc": BASELINE_CHECKED_UTC},
    "S(6)": {"lower": 537, "source": "Chen et al. 2026 preprint arXiv:2610.31362 (previous 536: Fredricksen-Sweet 2000)", "checked_utc": BASELINE_CHECKED_UTC},
    "WS(6)": {"lower": 646, "source": "arXiv:2112.03175 (2021; previous 642, Rowley 2020); single source, verify", "checked_utc": BASELINE_CHECKED_UTC},
    "snake_Q9": {"lower": 191, "source": "arXiv:2607.15270 (2026; previous 190, Wynn 2012)", "checked_utc": BASELINE_CHECKED_UTC},
    "W(2,7)": {"lower": 3704, "source": "Rabung-Lotts 2012: a 2-colouring of [1,3703] without monochromatic 7-AP, i.e. W(2,7) >= 3704", "checked_utc": BASELINE_CHECKED_UTC},
    "cap_AG(8,3)": {"lower": 512, "source": "Romera-Paredes et al. (FunSearch), Nature 2024", "checked_utc": BASELINE_CHECKED_UTC},
    "Costas_exists_order_32": {"lower": 0, "source": "No Costas array of order 32 is known (Drakakis et al.; status checked 2026-12-16)", "checked_utc": BASELINE_CHECKED_UTC},
    "Costas_exists_order_33": {"lower": 0, "source": "No Costas array of order 33 is known (status checked 2026-12-16)", "checked_utc": BASELINE_CHECKED_UTC},
}

MAX_VERTICES = 4096
MAX_LENGTH = 200_000
# Problem-specific size caps: anything larger cannot be a valid witness (it meets or exceeds a
# proven upper bound) or is far beyond the target, and would only waste verifier time.
MAX_N = {
    "R(4,6)": 40, "R(3,10)": 40, "R(5,5)": 45, "R(3,3,3,3)": 61,
    "S(6)": 1836, "WS(6)": 4000, "W(2,7)": 12000, "cap_AG(8,3)": 2000, "Costas": 64,
}


def _sha256(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _fail(ctype: str, *errors: str) -> dict:
    return {"candidate_type": ctype, "valid": False, "errors": list(errors)}


def _is_int(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


# ---------------------------------------------------------------------------
# Graph helpers (bitset based)
# ---------------------------------------------------------------------------

def _parse_graph(payload: dict) -> tuple[int, list[int]] | str:
    """Return (n, adjacency bitsets) from 'adjacency' (0/1 rows or strings) or 'n' + 'edges'."""
    adj_rows = payload.get("adjacency")
    if adj_rows is not None:
        if not isinstance(adj_rows, list) or not adj_rows:
            return "adjacency must be a non-empty list of rows"
        n = len(adj_rows)
        if n > MAX_VERTICES:
            return "too many vertices"
        rows: list[list[int]] = []
        for r in adj_rows:
            if isinstance(r, str):
                if any(ch not in "01" for ch in r):
                    return "adjacency strings must contain only 0/1"
                rows.append([1 if ch == "1" else 0 for ch in r])
            elif isinstance(r, list) and all(_is_int(v) and v in (0, 1) for v in r):
                rows.append(list(r))
            else:
                return "adjacency rows must be 0/1 lists or strings"
        if any(len(r) != n for r in rows):
            return "adjacency matrix must be square"
        for i in range(n):
            if rows[i][i] != 0:
                return f"self-loop at vertex {i}"
            for j in range(i + 1, n):
                if rows[i][j] != rows[j][i]:
                    return f"adjacency not symmetric at ({i},{j})"
        bits = [sum(1 << j for j in range(n) if rows[i][j]) for i in range(n)]
        return n, bits
    n = payload.get("n")
    edges = payload.get("edges")
    if not _is_int(n) or n <= 0 or n > MAX_VERTICES or not isinstance(edges, list):
        return "provide 'adjacency' or integer 'n' with list 'edges'"
    bits = [0] * n
    seen = set()
    for e in edges:
        if not (isinstance(e, list) and len(e) == 2 and all(_is_int(v) for v in e)):
            return "edges must be [u, v] integer pairs"
        u, v = e
        if not (0 <= u < n and 0 <= v < n) or u == v:
            return f"invalid edge {e}"
        key = (min(u, v), max(u, v))
        if key in seen:
            return f"duplicate edge {e}"
        seen.add(key)
        bits[u] |= 1 << v
        bits[v] |= 1 << u
    return n, bits


def _find_clique(adj: list[int], k: int) -> list[int] | None:
    """Return a k-clique (vertex list) if one exists, else None. Exact branch search on bitsets."""
    n = len(adj)
    if k <= 0:
        return []
    if n == 0:
        return None

    def rec(cand: int, need: int, chosen: list[int]) -> list[int] | None:
        if need == 0:
            return chosen
        while cand:
            if cand.bit_count() < need:
                return None
            v = cand.bit_length() - 1
            cand &= ~(1 << v)
            # restrict to neighbours of v with smaller index: each clique is visited once
            res = rec(cand & adj[v], need - 1, chosen + [v])
            if res is not None:
                return res
        return None

    return rec((1 << n) - 1, k, [])


def _complement(adj: list[int]) -> list[int]:
    n = len(adj)
    full = (1 << n) - 1
    return [(full & ~adj[i]) & ~(1 << i) for i in range(n)]


def _verify_ramsey_two_color(payload: dict, ctype: str, s: int, t: int, target: str) -> dict:
    n_hint = payload.get("n")
    adj_hint = payload.get("adjacency")
    size = len(adj_hint) if isinstance(adj_hint, list) else n_hint if _is_int(n_hint) else 0
    cap = MAX_N.get(target, MAX_VERTICES)
    if size > cap:
        return _fail(ctype, f"n={size} exceeds {cap}: no valid witness of that size can exist for {target}")
    parsed = _parse_graph(payload)
    if isinstance(parsed, str):
        return _fail(ctype, parsed)
    n, adj = parsed
    clique = _find_clique(adj, s)
    if clique is not None:
        return _fail(ctype, f"graph contains a K_{s}: {sorted(clique)}")
    ind = _find_clique(_complement(adj), t)
    if ind is not None:
        return _fail(ctype, f"graph contains an independent set of size {t}: {sorted(ind)}")
    edges = sorted((i, j) for i in range(n) for j in range(i + 1, n) if adj[i] >> j & 1)
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "lower_bound",
        "value": n + 1, "n": n, "edge_count": len(edges),
        "statement": f"graph on {n} vertices with no K_{s} and no independent set of size {t}, so {target} >= {n + 1}",
        "sha256": _sha256({"n": n, "edges": edges}), "witness": {"n": n, "edges": [list(e) for e in edges]},
    }


def verify_ramsey_r46(payload: dict) -> dict:
    return _verify_ramsey_two_color(payload, "ramsey_r46_graph", 4, 6, "R(4,6)")


def verify_ramsey_r3_10(payload: dict) -> dict:
    return _verify_ramsey_two_color(payload, "ramsey_r3_10_graph", 3, 10, "R(3,10)")


def verify_ramsey_r55(payload: dict) -> dict:
    return _verify_ramsey_two_color(payload, "ramsey_r55_graph", 5, 5, "R(5,5)")


def verify_ramsey_r3333(payload: dict) -> dict:
    """4-colouring of the edges of K_n with no monochromatic triangle -> R(3,3,3,3) >= n+1."""
    ctype = "ramsey_r3333_coloring"
    rows = payload.get("coloring")
    if not isinstance(rows, list) or not rows:
        return _fail(ctype, "provide 'coloring': n x n symmetric matrix, colours 0..3 off the diagonal")
    n = len(rows)
    if n > MAX_N["R(3,3,3,3)"]:
        return _fail(ctype, f"n={n} exceeds {MAX_N['R(3,3,3,3)']}: no valid colouring of that size can exist")
    if any(not isinstance(r, list) or len(r) != n for r in rows):
        return _fail(ctype, "coloring must be a square matrix")
    adj = [[0] * n for _ in range(4)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            c = rows[i][j]
            if not _is_int(c) or not 0 <= c <= 3:
                return _fail(ctype, f"colour at ({i},{j}) must be an integer 0..3")
            if rows[j][i] != c:
                return _fail(ctype, f"coloring not symmetric at ({i},{j})")
            adj[c][i] |= 1 << j
    for c in range(4):
        a = adj[c]
        for i in range(n):
            nb = a[i]
            while nb:
                j = nb.bit_length() - 1
                nb &= ~(1 << j)
                common = a[i] & a[j]
                if common:
                    k = common.bit_length() - 1
                    return _fail(ctype, f"monochromatic triangle in colour {c}: {sorted([i, j, k])}")
    canon = [[rows[i][j] for j in range(i + 1, n)] for i in range(n)]
    full = [[0 if i == j else rows[i][j] for j in range(n)] for i in range(n)]
    return {
        "candidate_type": ctype, "valid": True, "target": "R(3,3,3,3)", "kind": "lower_bound",
        "value": n + 1, "n": n,
        "statement": f"4-colouring of K_{n} with no monochromatic triangle, so R(3,3,3,3) >= {n + 1}",
        "sha256": _sha256({"n": n, "upper": canon}), "witness": {"coloring": full},
    }


# ---------------------------------------------------------------------------
# Integer partitions / colourings
# ---------------------------------------------------------------------------

def _parse_colors(payload: dict, ctype: str, k: int, cap: int = MAX_LENGTH) -> list[int] | dict:
    colors = payload.get("colors")
    if not isinstance(colors, list) or not colors:
        return _fail(ctype, "provide 'colors': list where colors[i-1] is the class of integer i")
    if len(colors) > cap:
        return _fail(ctype, f"length {len(colors)} exceeds the cap {cap} for this problem")
    if any(not _is_int(c) or not 0 <= c < k for c in colors):
        return _fail(ctype, f"every colour must be an integer in 0..{k - 1}")
    return colors


def _verify_schur(payload: dict, ctype: str, k: int, weak: bool, target: str) -> dict:
    colors = _parse_colors(payload, ctype, k, MAX_N.get(target, MAX_LENGTH))
    if isinstance(colors, dict):
        return colors
    n = len(colors)
    col = [None] + list(colors)  # 1-indexed: col[i] is the class of integer i
    for x in range(1, n + 1):
        cx = col[x]
        y_start = x + 1 if weak else x
        for y in range(y_start, n - x + 1):  # need x + y <= n
            if col[y] == cx and col[x + y] == cx:
                rel = "x < y" if weak else "x <= y"
                return _fail(ctype, f"class {cx} contains {x} + {y} = {x + y} ({rel})")
    return {
        "candidate_type": ctype, "valid": True, "target": target, "kind": "lower_bound", "value": n, "n": n,
        "statement": f"partition of [1,{n}] into {k} {'weakly ' if weak else ''}sum-free classes, so {target} >= {n}",
        "sha256": _sha256(colors), "witness": {"colors": colors},
    }


def verify_schur_s6(payload: dict) -> dict:
    return _verify_schur(payload, "schur_s6_partition", 6, False, "S(6)")


def verify_weak_schur_ws6(payload: dict) -> dict:
    return _verify_schur(payload, "weak_schur_ws6_partition", 6, True, "WS(6)")


def verify_vdw_w27(payload: dict) -> dict:
    """2-colouring of [1,N] with no monochromatic 7-term AP -> W(2,7) >= N+1."""
    ctype = "vdw_w27_coloring"
    colors = _parse_colors(payload, ctype, 2, MAX_N["W(2,7)"])
    if isinstance(colors, dict):
        return colors
    n = len(colors)
    k = 7
    for d in range(1, (n - 1) // (k - 1) + 1):
        for a in range(0, n - (k - 1) * d):
            c = colors[a]
            if all(colors[a + i * d] == c for i in range(1, k)):
                return _fail(ctype, f"monochromatic 7-AP: start {a + 1}, difference {d}, colour {c}")
    return {
        "candidate_type": ctype, "valid": True, "target": "W(2,7)", "kind": "lower_bound", "value": n + 1, "n": n,
        "statement": f"2-colouring of [1,{n}] without monochromatic 7-term AP, so W(2,7) >= {n + 1}",
        "sha256": _sha256(colors), "witness": {"colors": colors},
    }


# ---------------------------------------------------------------------------
# Snake in the box, cap sets, Costas arrays
# ---------------------------------------------------------------------------

def verify_snake_q9(payload: dict) -> dict:
    """Induced path in the 9-cube, given as a vertex sequence; value = number of edges."""
    ctype = "snake_q9_path"
    dim = payload.get("dim", 9)
    verts = payload.get("vertices")
    if dim != 9:
        return _fail(ctype, "dim must be 9")
    if not isinstance(verts, list) or len(verts) < 2 or any(not _is_int(v) or not 0 <= v < 512 for v in verts):
        return _fail(ctype, "provide 'vertices': list of integers in [0, 511] (bitmasks)")
    if len(set(verts)) != len(verts):
        return _fail(ctype, "vertices repeat")
    for i in range(len(verts) - 1):
        if (verts[i] ^ verts[i + 1]).bit_count() != 1:
            return _fail(ctype, f"vertices {i} and {i + 1} are not adjacent")
    for i in range(len(verts)):
        for j in range(i + 2, len(verts)):
            if (verts[i] ^ verts[j]).bit_count() == 1:
                return _fail(ctype, f"chord between path positions {i} and {j}: path is not induced")
    length = len(verts) - 1
    return {
        "candidate_type": ctype, "valid": True, "target": "snake_Q9", "kind": "lower_bound", "value": length,
        "statement": f"induced path with {length} edges in Q_9",
        "sha256": _sha256(verts), "witness": {"vertices": verts},
    }


def verify_capset_ag83(payload: dict) -> dict:
    ctype = "capset_ag83"
    pts = payload.get("points")
    dim = 8
    if not isinstance(pts, list) or not pts:
        return _fail(ctype, "provide 'points': list of length-8 vectors over {0,1,2} or integers in [0, 3^8)")
    if len(pts) > MAX_N["cap_AG(8,3)"]:
        return _fail(ctype, f"{len(pts)} points exceeds the cap {MAX_N['cap_AG(8,3)']}")
    vecs: list[tuple[int, ...]] = []
    for p in pts:
        if _is_int(p) and 0 <= p < 3 ** dim:
            v, x = [], p
            for _ in range(dim):
                v.append(x % 3)
                x //= 3
            vecs.append(tuple(v))
        elif isinstance(p, list) and len(p) == dim and all(_is_int(c) and 0 <= c <= 2 for c in p):
            vecs.append(tuple(p))
        else:
            return _fail(ctype, f"bad point {p!r}")
    s = set(vecs)
    if len(s) != len(vecs):
        return _fail(ctype, "points repeat")
    for a, b in combinations(vecs, 2):
        c = tuple((-(x + y)) % 3 for x, y in zip(a, b))
        if c in s:  # for a != b, c is distinct from both
            return _fail(ctype, f"three collinear points: {list(a)}, {list(b)}, {list(c)}")
    canon = sorted(vecs)
    return {
        "candidate_type": ctype, "valid": True, "target": "cap_AG(8,3)", "kind": "lower_bound", "value": len(vecs),
        "statement": f"cap set of size {len(vecs)} in AG(8,3)",
        "sha256": _sha256(canon), "witness": {"points": [list(v) for v in canon]},
    }


def verify_costas(payload: dict) -> dict:
    """Costas permutation: all displacement vectors distinct. Orders 32 and 33 are open."""
    ctype = "costas_array"
    perm = payload.get("permutation")
    if not isinstance(perm, list) or not perm or any(not _is_int(x) for x in perm):
        return _fail(ctype, "provide 'permutation': list of integers (0-based or 1-based)")
    n = len(perm)
    if n > MAX_N["Costas"]:
        return _fail(ctype, f"order {n} exceeds the cap {MAX_N['Costas']} (only orders 32 and 33 are open)")
    base = min(perm)
    if base not in (0, 1) or sorted(perm) != list(range(base, base + n)):
        return _fail(ctype, "not a permutation of 0..n-1 or 1..n")
    p = [x - base for x in perm]
    for d in range(1, n):  # vectors with the same horizontal gap d must have distinct vertical gaps
        diffs = [p[i + d] - p[i] for i in range(n - d)]
        if len(set(diffs)) != len(diffs):
            dup = next(x for x in diffs if diffs.count(x) > 1)
            return _fail(ctype, f"repeated displacement vector {(d, dup)}")
    return {
        "candidate_type": ctype, "valid": True, "target": f"Costas_exists_order_{n}", "kind": "lower_bound",
        "value": 1, "n": n, "statement": f"Costas array of order {n}",
        "sha256": _sha256(p), "witness": {"permutation": p},
    }


OPEN_MATH_VERIFIERS: dict[str, Callable[[dict], dict]] = {
    "ramsey_r46_graph": verify_ramsey_r46,
    "ramsey_r3_10_graph": verify_ramsey_r3_10,
    "ramsey_r55_graph": verify_ramsey_r55,
    "ramsey_r3333_coloring": verify_ramsey_r3333,
    "schur_s6_partition": verify_schur_s6,
    "weak_schur_ws6_partition": verify_weak_schur_ws6,
    "vdw_w27_coloring": verify_vdw_w27,
    "snake_q9_path": verify_snake_q9,
    "capset_ag83": verify_capset_ag83,
    "costas_array": verify_costas,
}


def verify_open_math_candidate(payload: dict) -> dict:
    ctype = payload.get("candidate_type") if isinstance(payload, dict) else None
    if not isinstance(ctype, str) or ctype not in OPEN_MATH_VERIFIERS:
        return _fail(str(ctype)[:80], f"unknown candidate_type; known: {sorted(OPEN_MATH_VERIFIERS)}")
    try:
        return OPEN_MATH_VERIFIERS[ctype](payload)
    except Exception as exc:  # a malformed payload must never crash the heartbeat
        return _fail(str(ctype), f"verifier exception: {type(exc).__name__}: {exc}")


# 2026-12-18 combinatorial batch (sorting networks, cages, LABS, covering arrays, matrix multiplication
# schemes, binary linear codes, qubit stabilizer codes): same dispatch, separate module.
try:
    from core.sota_seeds.combinatorial_frontier_v2 import V2_SOTA_BASELINES, V2_VERIFIERS

    OPEN_MATH_VERIFIERS.update(V2_VERIFIERS)
    OPEN_MATH_SOTA_BASELINES.update(V2_SOTA_BASELINES)
except ImportError:  # numpy missing: the original ten verifiers keep working
    pass
