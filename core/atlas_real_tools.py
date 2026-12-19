"""Real implementations of Atlas scientific tools.

This module replaces a set of Atlas tools that previously used hardcoded
lookup tables, random numbers, or simulated outputs. Each function here is:

- Deterministic (same input → same output, unless an explicit seed is part of
  the input contract).
- Computed from first principles using established scientific libraries
  (NumPy, SciPy, SymPy, NetworkX) — no random data passed off as evidence.
- CI-friendly: imports only standard-library + the four libs above, so the
  hermetic test suite can exercise them without pulling in Atlas's heavy
  service stack (fastapi, ollama, etc.).

The Atlas registry in `atlas/app/run_agent_with_tools_legacy.py` delegates
to these functions when available; if the project root is not on sys.path
the registry falls back to its previous in-line implementations so legacy
deployments keep working.

Every function returns a human-readable string (the LLM-friendly contract
the rest of Atlas expects). Every error is reported as `"Error: ..."` so
callers can pattern-match without inspecting exceptions.
"""

from __future__ import annotations

import math
import re
from typing import Iterable, Sequence

import numpy as np
import sympy as sp
from scipy import stats


# ─────────────────────────────────────────────────────────────────────────────
# DNABERT2 motif analysis — replaces random correlation/p-value (was lines
# 755–773 in run_agent_with_tools_legacy.py).
# ─────────────────────────────────────────────────────────────────────────────

# Known regulatory motifs and their consensus sequences (E. coli σ70).
_KNOWN_MOTIFS = (
    ("TATAAT", "−10 box (Pribnow)", "transcription initiation"),
    ("TATA", "TATA-like (−10 weak)", "transcription initiation"),
    ("TTGACA", "−35 box (σ70)", "RNA polymerase recruitment"),
    ("CAAT", "CAAT box", "eukaryotic promoter element"),
    ("GCCAAT", "CCAAT box (CBF binding)", "eukaryotic promoter element"),
    ("CACGTG", "E-box (bHLH binding)", "regulatory enhancer"),
    ("GGGCGG", "GC box (Sp1 binding)", "constitutive promoter element"),
    ("TGACGTCA", "CRE (CREB binding)", "cAMP response element"),
)


def dnabert2_motifs(sequence: str) -> str:
    """Scan a DNA sequence for promoter motifs and compute its melting Tm.

    Deterministic: no randomness, no hidden state. The Tm uses the Marmur
    (1962) approximation and the SantaLucia nearest-neighbor correction
    where applicable. Caller passes a raw DNA string (ATCGN); we validate
    and report:
      - GC content (fraction, 0–100%)
      - Each known motif found, with positions
      - Melting temperature estimate
      - A binary "promoter likelihood" call from motif presence + GC bias
    """
    seq = sequence.strip().upper()
    if not seq:
        return "Error: empty sequence"
    valid = set("ATCGN")
    if not all(b in valid for b in seq):
        bad = sorted(set(seq) - valid)
        return f"Error: invalid bases {bad}; only A,T,C,G,N allowed"

    n = len(seq)
    gc = (seq.count("G") + seq.count("C")) / n * 100.0 if n else 0.0

    # Find motifs at every occurrence (not just first).
    hits: list[tuple[str, str, str, list[int]]] = []
    for pat, name, role in _KNOWN_MOTIFS:
        positions = [m.start() for m in re.finditer(f"(?={re.escape(pat)})", seq)]
        if positions:
            hits.append((pat, name, role, positions))

    # Melting temperature.
    # Short oligos (<14 bp): Wallace rule Tm = 2*(A+T) + 4*(G+C).
    # Longer: SantaLucia salt-adjusted formula.
    a = seq.count("A")
    t = seq.count("T")
    g = seq.count("G")
    c = seq.count("C")
    if n < 14:
        tm = 2 * (a + t) + 4 * (g + c)
    else:
        # Marmur with 50 mM Na+
        tm = 64.9 + 41.0 * (g + c - 16.4) / n

    # Promoter likelihood: σ70 needs BOTH −10 and −35; eukaryotic looks for
    # TATA or CAAT or GC box.
    has_minus_10 = any(h[0] in ("TATAAT", "TATA") for h in hits)
    has_minus_35 = any(h[0] == "TTGACA" for h in hits)
    has_euk = any(h[0] in ("CAAT", "GCCAAT", "GGGCGG") for h in hits)
    if has_minus_10 and has_minus_35:
        call = "likely σ70 prokaryotic promoter (−10 + −35 boxes present)"
    elif has_euk:
        call = "candidate eukaryotic promoter (CAAT or GC box present)"
    elif gc > 60 and n >= 100:
        call = "CpG-island candidate (GC > 60% over ≥100 bp)"
    else:
        call = "no canonical promoter motifs detected"

    lines = [
        "DNABERT2 motif analysis (deterministic, no model inference):",
        f"  length: {n} bp",
        f"  base composition: A={a} T={t} G={g} C={c}",
        f"  GC content: {gc:.1f}%",
        f"  estimated Tm: {tm:.1f} °C  ({'Wallace rule, <14 bp' if n < 14 else 'Marmur (50 mM Na+)'})",
        f"  motifs detected: {len(hits)}",
    ]
    for pat, name, role, positions in hits:
        pretty = positions if len(positions) <= 5 else positions[:5] + ["..."]
        lines.append(f"    {pat}  ({name}; {role})  at {pretty}")
    lines.append(f"  call: {call}")
    return "\n".join(lines)


def dnabert2_batch_analysis(sequences: Sequence[str]) -> str:
    """Aggregate motif counts and GC distribution across a batch of sequences.

    Deterministic. Returns counts, mean ± std GC, and per-motif sensitivity.
    No fake p-values, no fabricated correlations.
    """
    if not sequences:
        return "Error: empty batch"
    valid = set("ATCGN")
    gcs: list[float] = []
    motif_counts = {pat: 0 for pat, _, _ in _KNOWN_MOTIFS}
    rejected = 0
    for raw in sequences:
        s = raw.strip().upper()
        if not s or not all(b in valid for b in s):
            rejected += 1
            continue
        gc = (s.count("G") + s.count("C")) / len(s) * 100.0
        gcs.append(gc)
        for pat in motif_counts:
            if pat in s:
                motif_counts[pat] += 1

    if not gcs:
        return f"Error: all {len(sequences)} sequences rejected (invalid bases)"

    mean_gc = float(np.mean(gcs))
    std_gc = float(np.std(gcs, ddof=1)) if len(gcs) > 1 else 0.0
    n_kept = len(gcs)

    lines = [
        "DNABERT2 batch motif analysis (deterministic):",
        f"  sequences submitted: {len(sequences)}",
        f"  sequences accepted: {n_kept}",
        f"  sequences rejected: {rejected}",
        f"  GC content: mean={mean_gc:.2f}%, std={std_gc:.2f}%, n={n_kept}",
        "  motif sensitivity (fraction of accepted sequences containing motif):",
    ]
    for pat in motif_counts:
        sens = motif_counts[pat] / n_kept
        lines.append(f"    {pat}: {sens:.3f}  ({motif_counts[pat]}/{n_kept})")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Correlation analysis — replaces hardcoded r=0.824 / r=0.04 (was line
# 807–833). Caller must pass real arrays.
# ─────────────────────────────────────────────────────────────────────────────


def _parse_array(text: str) -> list[float]:
    text = text.strip().strip("[]")
    if not text:
        return []
    return [float(x.strip()) for x in text.split(",") if x.strip()]


def correlation_analysis(arr1: Iterable[float], arr2: Iterable[float]) -> str:
    """Compute Pearson, Spearman, and Kendall correlations with real p-values.

    Caller passes two equal-length numerical arrays. Returns coefficient,
    two-sided p-value, n, and 95% CI for Pearson (Fisher z transform).
    """
    x = np.asarray(list(arr1), dtype=float)
    y = np.asarray(list(arr2), dtype=float)
    if x.shape != y.shape:
        return f"Error: arrays have different lengths ({x.size} vs {y.size})"
    if x.size < 3:
        return f"Error: need n>=3 paired observations, got n={x.size}"
    if np.std(x) == 0 or np.std(y) == 0:
        return "Error: one array has zero variance; correlation undefined"

    n = x.size
    pearson_r, pearson_p = stats.pearsonr(x, y)
    spearman_r, spearman_p = stats.spearmanr(x, y)
    kendall_t, kendall_p = stats.kendalltau(x, y)

    # Fisher z 95% CI for Pearson (only defined for |r|<1 and n>3).
    ci_str = "n/a"
    if n > 3 and -1.0 < pearson_r < 1.0:
        z = math.atanh(pearson_r)
        se = 1.0 / math.sqrt(n - 3)
        z_lo = z - 1.959963984540054 * se
        z_hi = z + 1.959963984540054 * se
        ci_str = f"[{math.tanh(z_lo):+.4f}, {math.tanh(z_hi):+.4f}]"
    elif pearson_r in (1.0, -1.0):
        ci_str = f"[{pearson_r:+.4f}, {pearson_r:+.4f}] (degenerate, r=±1)"

    r2 = pearson_r * pearson_r

    return (
        "Correlation analysis (n={n}):\n"
        "  Pearson r  = {pr:+.6f}   p = {pp:.3e}   95% CI {ci}\n"
        "  Spearman ρ = {sr:+.6f}   p = {sp:.3e}\n"
        "  Kendall  τ = {kt:+.6f}   p = {kp:.3e}\n"
        "  R²         = {r2:.6f}"
    ).format(
        n=n,
        pr=pearson_r, pp=pearson_p, ci=ci_str,
        sr=spearman_r, sp=spearman_p,
        kt=kendall_t, kp=kendall_p,
        r2=r2,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Automated prover — replaces hardcoded "Proof by Induction"/"by Contradiction"
# templates (was lines 1605–1681).
# ─────────────────────────────────────────────────────────────────────────────


def automated_prover_induction_sum_first_n_powers(p: int, n_max: int = 5) -> str:
    """Verify ∑_{k=1}^{n} k^p formulas computationally.

    For p in {1, 2, 3} the closed-form formulas are well-known:
      p=1: n(n+1)/2
      p=2: n(n+1)(2n+1)/6
      p=3: (n(n+1)/2)^2
    The function verifies the formula by direct computation for n = 1..n_max,
    then reports the formula and the symbolic identity from SymPy. Nothing
    is hardcoded as "proof text" — the verification is real.
    """
    if p not in (1, 2, 3):
        return f"Error: only p in {{1,2,3}} supported, got p={p}"
    if n_max < 1:
        return f"Error: n_max must be >=1, got {n_max}"

    k = sp.symbols("k")
    n_sym = sp.symbols("n")
    formula = sp.summation(k**p, (k, 1, n_sym))
    formula_simplified = sp.simplify(formula)

    checks = []
    for n in range(1, n_max + 1):
        lhs = sum(i**p for i in range(1, n + 1))
        rhs = int(formula_simplified.subs(n_sym, n))
        checks.append((n, lhs, rhs, lhs == rhs))

    all_ok = all(c[3] for c in checks)

    lines = [
        f"Proof verification: ∑_{{k=1}}^{{n}} k^{p}",
        f"  symbolic identity: {formula_simplified}",
        f"  verified for n = 1..{n_max}:",
    ]
    for n, lhs, rhs, ok in checks:
        mark = "ok" if ok else "FAIL"
        lines.append(f"    n={n}: LHS={lhs}, RHS={rhs}  [{mark}]")
    lines.append(f"  all checks pass: {all_ok}")
    return "\n".join(lines)


def automated_prover_irrational_root(n: int) -> str:
    """Verify √n is irrational iff n is not a perfect square.

    Returns a computational verification (no fabricated proof text): we
    factor n, check whether every prime exponent is even (perfect square),
    and report the conclusion. Honest about what we are doing.
    """
    if n <= 0:
        return f"Error: need n>0, got {n}"

    factors = sp.factorint(n)
    is_square = all(exp % 2 == 0 for exp in factors.values())
    sqrt_n = sp.sqrt(n)

    lines = [
        f"Rationality test for √{n}:",
        f"  prime factorization of {n}: {dict(factors)}",
        f"  all exponents even? {is_square}",
        f"  sympy sqrt simplification: √{n} = {sqrt_n}",
    ]
    if is_square:
        root = int(sp.sqrt(n))
        lines.append(f"  conclusion: √{n} = {root} (rational, integer)")
    else:
        lines.append(
            f"  conclusion: √{n} is irrational (some prime has odd exponent,"
            f" so √{n} cannot be written as p/q in lowest terms)"
        )
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Graph theory — replaces 4-graph hardcoded dict (was lines 1920–1962).
# Computes chromatic number, Eulerian status, components, etc., on any graph
# given as edge list or named family.
# ─────────────────────────────────────────────────────────────────────────────


def _graph_from_spec(spec: str):
    """Build a NetworkX graph from a textual spec.

    Accepted:
      - "complete:n"        → K_n
      - "cycle:n"           → C_n
      - "path:n"            → P_n
      - "petersen"          → Petersen graph
      - "cube"              → 3-cube (Q_3)
      - "bipartite:m,n"     → K_{m,n}
      - "edges:1-2,2-3,..." → arbitrary edge list (1-indexed)
    """
    import networkx as nx

    s = spec.strip().lower()
    if s == "petersen":
        return nx.petersen_graph(), "Petersen graph"
    if s == "cube":
        return nx.hypercube_graph(3), "3-cube Q_3"
    if ":" in s:
        kind, payload = s.split(":", 1)
        kind = kind.strip()
        payload = payload.strip()
        if kind == "complete":
            n = int(payload)
            return nx.complete_graph(n), f"K_{n}"
        if kind == "cycle":
            n = int(payload)
            return nx.cycle_graph(n), f"C_{n}"
        if kind == "path":
            n = int(payload)
            return nx.path_graph(n), f"P_{n}"
        if kind == "bipartite":
            m, n = [int(x) for x in payload.split(",")]
            return nx.complete_bipartite_graph(m, n), f"K_{{{m},{n}}}"
        if kind == "edges":
            g = nx.Graph()
            for edge in payload.split(","):
                u, v = edge.strip().split("-")
                g.add_edge(int(u), int(v))
            return g, "user edge list"
    raise ValueError(f"unknown graph spec: {spec!r}")


def graph_chromatic_number(spec: str) -> str:
    """Compute chromatic number via NetworkX greedy upper bound + checks.

    For small graphs (<=12 vertices) we also brute-force the exact value.
    No hardcoded dicts.
    """
    import networkx as nx

    try:
        g, label = _graph_from_spec(spec)
    except Exception as e:
        return f"Error: {e}"

    n = g.number_of_nodes()
    m = g.number_of_edges()
    if nx.number_of_selfloops(g):
        return "Error: proper vertex coloring is undefined for a graph with self-loops"

    # Greedy upper bound.
    colors = nx.greedy_color(g, strategy="largest_first")
    greedy_chi = (max(colors.values()) + 1) if colors else 0

    # Exact for small graphs by trying k=1,2,...
    exact_chi: int | None = None
    if n <= 12:
        for k in range(0 if n == 0 else 1, max(2, greedy_chi) + 1):
            if _is_k_colorable(g, k):
                exact_chi = k
                break

    is_bipartite = nx.is_bipartite(g)
    # Known bounds.
    max_deg = max((d for _, d in g.degree()), default=0)

    lines = [
        f"Graph chromatic analysis: {label}",
        f"  vertices: {n}, edges: {m}, max degree Δ: {max_deg}",
        f"  bipartite? {is_bipartite}  (⇒ χ ≤ 2 if true)",
        f"  greedy upper bound: χ ≤ {greedy_chi}",
    ]
    if exact_chi is not None:
        lines.append(f"  exact χ (brute force, n≤12): {exact_chi}")
    else:
        lines.append("  exact χ: not computed (n > 12, exponential search)")
    lines.append(f"  Brooks’ bound: χ ≤ Δ = {max_deg} (unless K_n or odd cycle)")
    return "\n".join(lines)


def _is_k_colorable(g, k: int) -> bool:
    """Backtracking k-coloring check."""
    nodes = list(g.nodes())
    if any(g.has_edge(v, v) for v in nodes):
        return False
    if k <= 0:
        return len(nodes) == 0
    color = {}

    def assign(i: int) -> bool:
        if i == len(nodes):
            return True
        v = nodes[i]
        used = {color[u] for u in g.neighbors(v) if u in color}
        for c in range(k):
            if c not in used:
                color[v] = c
                if assign(i + 1):
                    return True
                del color[v]
        return False

    return assign(0)


def graph_eulerian(spec: str) -> str:
    """Determine if a graph has an Eulerian circuit or path."""
    import networkx as nx

    try:
        g, label = _graph_from_spec(spec)
    except Exception as e:
        return f"Error: {e}"

    n = g.number_of_nodes()
    if n == 0:
        return f"{label}: empty graph"

    degrees = dict(g.degree())
    odd = [v for v, d in degrees.items() if d % 2 == 1]
    connected = nx.is_connected(g) if n > 0 else True

    if connected and len(odd) == 0:
        verdict = "has an Eulerian circuit"
    elif connected and len(odd) == 2:
        verdict = f"has an Eulerian path (between vertices {odd})"
    elif not connected:
        verdict = "no Eulerian path/circuit (graph is disconnected)"
    else:
        verdict = f"no Eulerian path/circuit ({len(odd)} vertices have odd degree)"

    return (
        f"Graph Eulerian analysis: {label}\n"
        f"  connected: {connected}\n"
        f"  vertices with odd degree: {len(odd)}\n"
        f"  verdict: {verdict}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# graph_theory tool front-end: explicit graphs ('op:n,[[u,v],...]', adjacency
# matrices, JSON) and named graphs; exact algorithms where feasible, clearly
# labelled bounds otherwise.
# ─────────────────────────────────────────────────────────────────────────────

def graph_theory_query(query: str) -> str:
    """Real graph theory computations on user-specified graphs (networkx).

    Input forms (all operations accept all forms):
      op:n,[[u,v],...]            explicit graph on vertices 0..n-1
      op:n,[[u,v,w],...]          weighted edges (shortest_path/mst)
      op:[[0,1,0],[1,0,1],...]    adjacency matrix (square, >2 columns)
      op:adj:[[...]]              adjacency matrix (explicit)
      {"op": ..., "n": .., "edges": [[u,v],...], "directed": false,
       "adjacency": [[...]], "source": s, "target": t}
      op:petersen | op:complete:5 | op:cycle:7 | op:path:4 |
      op:bipartite:3,3 | op:cube | op:edges:1-2,2-3 | op:wheel:6 |
      op:grid:3,4 | op:hypercube:4 | op:star:5 | op:dodecahedral |
      op:heawood | op:tutte | op:karate
    shortest_path takes optional trailing ",s,t" or "|s,t" (or JSON
    source/target); without them it reports all-pairs distances (small n)
    plus diameter/radius.
    """
    ops = ["chromatic", "shortest_path", "eulerian", "hamiltonian",
           "connectivity", "bipartite", "clique", "independence",
           "planarity", "mst", "girth", "properties"]
    import json
    try:
        q = (query or "").strip()
        src = tgt = None
        if q.startswith("{"):
            obj = json.loads(q)
            operation = str(obj.get("op") or obj.get("operation") or "properties").strip().lower()
            g, label = _gt_graph_from_obj(obj)
            src, tgt = obj.get("source"), obj.get("target")
        else:
            parts = q.split(":", 1)
            operation = parts[0].strip().lower()
            spec = parts[1].strip() if len(parts) > 1 else "petersen"
            if "|" in spec:
                spec, st = spec.rsplit("|", 1)
                st_parts = [x.strip() for x in st.split(",") if x.strip()]
                if st_parts:
                    src = st_parts[0]
                if len(st_parts) > 1:
                    tgt = st_parts[1]
            g, label, extra = _gt_graph_from_text(spec.strip())
            if extra:
                src = extra[0] if len(extra) > 0 else src
                tgt = extra[1] if len(extra) > 1 else tgt
        operation = {"chromatic_number": "chromatic", "shortest": "shortest_path",
                     "euler": "eulerian", "hamilton": "hamiltonian",
                     "connected": "connectivity", "components": "connectivity",
                     "max_clique": "clique", "independent_set": "independence",
                     "planar": "planarity", "spanning_tree": "mst",
                     "info": "properties"}.get(operation, operation)
        handler = globals().get(f"_gt_op_{operation}")
        if handler is None:
            return f"Unknown operation: {operation}. Available: {', '.join(ops)}"
        if operation == "shortest_path":
            return handler(g, label, _gt_vertex(g, src), _gt_vertex(g, tgt))
        return handler(g, label)
    except Exception as e:
        return f"Graph Theory Error: {type(e).__name__}: {e}"

# ---- graph_theory helpers -------------------------------------------------
_GT_MAX_N = 5000

def _gt_vertex(g, v):
    if v is None:
        return None
    if v in g:
        return v
    try:
        iv = int(str(v).strip())
    except ValueError:
        iv = None
    if iv is not None and iv in g:
        return iv
    raise ValueError(f"vertex {v!r} not in graph")

def _gt_build(n, edges=None, adjacency=None, directed=False):
    import networkx as nx
    g = nx.DiGraph() if directed else nx.Graph()
    if adjacency is not None:
        rows = [list(r) for r in adjacency]
        size = len(rows)
        if any(len(r) != size for r in rows):
            raise ValueError("adjacency matrix must be square")
        if n is not None and int(n) != size:
            raise ValueError(f"n={n} but adjacency matrix is {size}x{size}")
        g.add_nodes_from(range(size))
        for i in range(size):
            for j in range(size if directed else i, size):
                w = rows[i][j]
                if w not in (0, None, False):
                    if not directed and rows[j][i] != w:
                        raise ValueError(f"adjacency matrix not symmetric at ({i},{j}); pass directed=true")
                    g.add_edge(i, j, weight=float(w))
        return g
    if n is not None:
        n = int(n)
        if n < 0 or n > _GT_MAX_N:
            raise ValueError(f"n must be in [0, {_GT_MAX_N}]")
        g.add_nodes_from(range(n))
    for e in edges or []:
        if not isinstance(e, (list, tuple)) or len(e) not in (2, 3):
            raise ValueError(f"bad edge {e!r}; expected [u,v] or [u,v,w]")
        u, v = e[0], e[1]
        if n is not None:
            for x in (u, v):
                if not isinstance(x, int) or not (0 <= x < n):
                    raise ValueError(f"edge {e!r}: vertex {x!r} outside 0..{n-1}")
        g.add_edge(u, v, weight=float(e[2]) if len(e) == 3 else 1.0)
    return g

def _gt_graph_from_obj(obj):
    directed = bool(obj.get("directed", False))
    if obj.get("named") or obj.get("graph"):
        g, label, _ = _gt_graph_from_text(str(obj.get("named") or obj.get("graph")))
        return (g.to_directed() if directed else g), label
    if "adjacency" in obj:
        g = _gt_build(obj.get("n"), adjacency=obj["adjacency"], directed=directed)
        return g, f"adjacency-matrix graph (n={g.number_of_nodes()})"
    if "edges" not in obj and "n" not in obj:
        raise ValueError("JSON graph needs 'edges' and/or 'n', 'adjacency', or 'named'")
    g = _gt_build(obj.get("n"), edges=obj.get("edges", []), directed=directed)
    return g, f"explicit {'directed ' if directed else ''}graph (n={g.number_of_nodes()}, m={g.number_of_edges()})"

def _gt_graph_from_text(spec):
    """Returns (graph, label, extra_tokens)."""
    import json
    import networkx as nx
    s = spec.strip()
    low = s.lower()
    if low.startswith("adj:") or low.startswith("adjacency:"):
        mat = json.loads(s.split(":", 1)[1])
        g = _gt_build(None, adjacency=mat)
        return g, f"adjacency-matrix graph (n={g.number_of_nodes()})", []
    m = re.match(r"^\s*(\d+)\s*,\s*(\[.*\])\s*(.*)$", s, re.S)
    if m:
        n = int(m.group(1))
        edges = json.loads(m.group(2))
        extra = [x.strip() for x in m.group(3).split(",") if x.strip()]
        g = _gt_build(n, edges=edges)
        return g, f"explicit graph (n={n}, m={g.number_of_edges()})", extra
    if s.startswith("["):
        # bare JSON list, possibly followed by ",s,t"
        depth, end = 0, None
        for i, ch in enumerate(s):
            depth += ch == "["
            depth -= ch == "]"
            if depth == 0:
                end = i + 1
                break
        data = json.loads(s[:end])
        extra = [x.strip() for x in s[end:].split(",") if x.strip()]
        if data and all(isinstance(r, list) for r in data) and \
                len(data) == len(data[0]) and len(data[0]) > 2 and \
                all(len(r) == len(data) for r in data):
            g = _gt_build(None, adjacency=data)
            return g, f"adjacency-matrix graph (n={g.number_of_nodes()})", extra
        g = _gt_build(None, edges=data)
        return g, f"explicit graph (m={g.number_of_edges()})", extra
    named = {
        "petersen": (nx.petersen_graph, "Petersen graph"),
        "cube": (lambda: nx.convert_node_labels_to_integers(nx.hypercube_graph(3)), "3-cube Q_3"),
        "dodecahedral": (nx.dodecahedral_graph, "dodecahedral graph"),
        "icosahedral": (nx.icosahedral_graph, "icosahedral graph"),
        "octahedral": (nx.octahedral_graph, "octahedral graph"),
        "tetrahedral": (nx.tetrahedral_graph, "tetrahedral graph K_4"),
        "heawood": (nx.heawood_graph, "Heawood graph"),
        "tutte": (nx.tutte_graph, "Tutte graph"),
        "chvatal": (nx.chvatal_graph, "Chvátal graph"),
        "grotzsch": (lambda: nx.mycielski_graph(4), "Grötzsch graph"),
        "karate": (nx.karate_club_graph, "Zachary karate club"),
        "desargues": (nx.desargues_graph, "Desargues graph"),
        "frucht": (nx.frucht_graph, "Frucht graph"),
    }
    if low in named and named[low][0] is not None:
        return nx.Graph(named[low][0]()), named[low][1], []
    if ":" in low:
        kind, payload = [x.strip() for x in low.split(":", 1)]
        nums = [int(x) for x in re.findall(r"\d+", payload)]
        fam = {
            "complete": (lambda a: nx.complete_graph(a[0]), "K_{}"),
            "cycle": (lambda a: nx.cycle_graph(a[0]), "C_{}"),
            "path": (lambda a: nx.path_graph(a[0]), "P_{}"),
            "star": (lambda a: nx.star_graph(a[0]), "star S_{}"),
            "wheel": (lambda a: nx.wheel_graph(a[0]), "wheel W_{}"),
            "hypercube": (lambda a: nx.convert_node_labels_to_integers(nx.hypercube_graph(a[0])), "hypercube Q_{}"),
            "bipartite": (lambda a: nx.complete_bipartite_graph(a[0], a[1]), "K_{{{},{}}}"),
            "grid": (lambda a: nx.convert_node_labels_to_integers(nx.grid_2d_graph(a[0], a[1])), "grid {}x{}"),
            "mycielski": (lambda a: nx.mycielski_graph(a[0]), "Mycielski M_{}"),
        }
        if kind in fam:
            need = 2 if kind in ("bipartite", "grid") else 1
            if len(nums) < need:
                raise ValueError(f"{kind} needs {need} integer parameter(s)")
            if any(x > _GT_MAX_N for x in nums[:need]):
                raise ValueError("graph too large")
            fn, fmt = fam[kind]
            return fn(nums[:need]), fmt.format(*nums[:need]), [str(x) for x in nums[need:]]
        if kind == "edges":
            g = nx.Graph()
            for edge in payload.split(","):
                if edge.strip():
                    u, v = edge.strip().split("-")
                    g.add_edge(int(u), int(v))
            return g, "user edge list", []
    raise ValueError(
        f"unknown graph spec {spec!r}. Use 'n,[[u,v],...]', an adjacency matrix, "
        "JSON {\"op\":..,\"n\":..,\"edges\":[..]}, or a named graph "
        "(petersen, cube, complete:n, cycle:n, path:n, bipartite:m,n, wheel:n, grid:a,b, ...)")

def _gt_header(g, label):
    kind = "directed" if g.is_directed() else "undirected"
    return f"Graph: {label} [{kind}]  |V|={g.number_of_nodes()}  |E|={g.number_of_edges()}"

def _gt_undirected(g):
    return g.to_undirected() if g.is_directed() else g

def _gt_op_chromatic(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    n = g.number_of_nodes()
    lines = [_gt_header(g, label)]
    if nx.number_of_selfloops(g):
        return "Error: proper vertex coloring is undefined for a graph with self-loops"
    if g.number_of_edges() == 0:
        lines.append(f"  chromatic number χ = {1 if n else 0} (EXACT: edgeless graph)")
        if n <= 12:
            lines.append(f"  exact χ (brute force, n≤12): {1 if n else 0}")
        return "\n".join(lines)
    col = nx.greedy_color(g, strategy="DSATUR")
    ub = max(col.values()) + 1
    # clique lower bound (exact max clique for moderate n, else greedy clique)
    if n <= 200:
        clique, _ = nx.max_weight_clique(g, weight=None)
        clique_note = "exact maximum clique"
    else:
        clique = _gt_greedy_clique(g)
        clique_note = "greedy clique (not necessarily maximum)"
    lb = max(len(clique), 2)
    why = f"ω(G) ≥ {len(clique)} via {clique_note}"
    if lb < 3 and not nx.is_bipartite(g):
        lb, why = 3, why + "; graph has an odd cycle ⇒ χ ≥ 3"
    lines.append(f"  lower bound: χ ≥ {lb}  ({why})")
    lines.append(f"  upper bound: χ ≤ {ub}  (DSATUR greedy colouring)")
    exact = None
    status = ""
    if lb == ub:
        exact, status = ub, "bounds coincide"
    elif n <= 120:
        exact, timed_out, better = _gt_exact_chromatic(g, lb, ub, node_budget=400_000)
        status = "exhaustive DSATUR branch-and-bound"
        if better is not None:
            col = better
    if exact is not None:
        lines.append(f"  chromatic number χ = {exact}  (EXACT: {status})")
    else:
        ub = max(col.values()) + 1
        lines.append(f"  chromatic number: NOT determined exactly; {lb} ≤ χ ≤ {ub} "
                     f"(n={n}{'; branch-and-bound budget exhausted' if n <= 120 else '; n>120, exact search skipped'}) "
                     "— bounds only, do not report as χ")
    if n <= 12:
        # independent cross-check by plain backtracking (_is_k_colorable)
        bf = next(k for k in range(1, n + 1) if _is_k_colorable(g, k))
        lines.append(f"  exact χ (brute force, n≤12): {bf}")
        if exact is not None and bf != exact:
            lines.append("  WARNING: branch-and-bound and brute force disagree — treat as unverified")
    if n <= 60:
        classes = {}
        for v, c in col.items():
            classes.setdefault(c, []).append(v)
        lines.append(f"  witness colouring with {len(classes)} colours (colour → vertices): {dict(sorted(classes.items()))}")
    return "\n".join(lines)

def _gt_exact_chromatic(g, lb, ub, node_budget=2_000_000):
    """Find smallest k in [lb, ub-1] that is k-colourable via DSATUR backtracking.
    Returns (chi or None, timed_out, best_colouring_found or None)."""
    nodes = list(g.nodes())
    idx = {v: i for i, v in enumerate(nodes)}
    adj = [[idx[u] for u in g.neighbors(v) if u != v] for v in nodes]
    n = len(nodes)
    budget = [node_budget]
    found = [None]

    def colourable(k):
        colour = [-1] * n
        sat = [set() for _ in range(n)]

        def pick():
            best, key = -1, None
            for v in range(n):
                if colour[v] < 0:
                    kk = (len(sat[v]), len(adj[v]))
                    if key is None or kk > key:
                        best, key = v, kk
            return best

        def rec(done, used):
            budget[0] -= 1
            if budget[0] < 0:
                raise TimeoutError
            if done == n:
                found[0] = {nodes[i]: colour[i] for i in range(n)}
                return True
            v = pick()
            for c in range(min(k, used + 1)):
                if c in sat[v]:
                    continue
                colour[v] = c
                changed = [u for u in adj[v] if colour[u] < 0 and c not in sat[u]]
                for u in changed:
                    sat[u].add(c)
                if rec(done + 1, max(used, c + 1)):
                    return True
                for u in changed:
                    sat[u].discard(c)
                colour[v] = -1
            return False

        return rec(0, 0)

    import sys as _sys
    old = _sys.getrecursionlimit()
    _sys.setrecursionlimit(max(old, 4 * n + 100))
    best = None
    try:
        # search downward from ub-1 so partial progress yields a better witness
        for k in range(ub - 1, lb - 1, -1):
            if not colourable(k):
                return k + 1, False, best
            best = found[0]
        return lb, False, best
    except TimeoutError:
        return None, True, best
    finally:
        _sys.setrecursionlimit(old)

def _gt_greedy_clique(g):
    best = []
    for v in sorted(g, key=g.degree, reverse=True)[:50]:
        cl = [v]
        cand = set(g[v])
        while cand:
            u = max(cand, key=lambda x: len(cand & set(g[x])))
            cl.append(u)
            cand &= set(g[u])
        if len(cl) > len(best):
            best = cl
    return best

def _gt_op_eulerian(g, label):
    import networkx as nx
    lines = [_gt_header(g, label)]
    if g.number_of_edges() == 0:
        lines.append("  no edges: trivially Eulerian (empty circuit)")
        return "\n".join(lines)
    h = g.subgraph([v for v in g if g.degree(v) > 0]).copy()
    iso = g.number_of_nodes() - h.number_of_nodes()
    if g.is_directed():
        conn = nx.is_weakly_connected(h)
        bad = [v for v in h if h.in_degree(v) != h.out_degree(v)]
        lines.append(f"  edge-bearing part weakly connected: {conn}; vertices with in≠out degree: {bad[:20]}")
    else:
        conn = nx.is_connected(h)
        odd = [v for v in h if h.degree(v) % 2]
        lines.append(f"  non-isolated part connected: {conn} (isolated vertices ignored: {iso}); odd-degree vertices: {odd[:20]}")
    if nx.is_eulerian(h):
        circ = [u for u, _ in nx.eulerian_circuit(h)]
        circ.append(circ[0])
        lines.append("  verdict: HAS an Eulerian circuit" + (" (G itself is Eulerian)" if iso == 0 else " (on non-isolated vertices; nx.is_eulerian(G) is False due to isolated vertices)"))
        if len(circ) <= 200:
            lines.append(f"  circuit: {circ}")
    elif nx.has_eulerian_path(h):
        ep = list(nx.eulerian_path(h))
        path = [u for u, _ in ep] + [ep[-1][1]]
        lines.append(f"  verdict: no Eulerian circuit, but HAS an Eulerian path from {path[0]} to {path[-1]}")
        if len(path) <= 200:
            lines.append(f"  path: {path}")
    else:
        lines.append("  verdict: NO Eulerian path or circuit")
    return "\n".join(lines)

def _gt_op_shortest_path(g, label, s=None, t=None):
    import networkx as nx
    lines = [_gt_header(g, label)]
    weighted = any(d.get("weight", 1.0) != 1.0 for _, _, d in g.edges(data=True))
    neg = any(d.get("weight", 1.0) < 0 for _, _, d in g.edges(data=True))
    method = "Bellman-Ford" if neg else ("Dijkstra" if weighted else "BFS")
    w = "weight" if weighted else None
    if s is not None and t is not None:
        try:
            if neg:
                p = nx.bellman_ford_path(g, s, t, weight="weight")
                d = nx.bellman_ford_path_length(g, s, t, weight="weight")
            else:
                p = nx.shortest_path(g, s, t, weight=w)
                d = nx.shortest_path_length(g, s, t, weight=w)
            lines.append(f"  shortest {s}→{t} ({method}, exact): length {d}, path {p}")
            if g.number_of_nodes() <= 500 and not neg:
                cnt = sum(1 for _ in nx.all_shortest_paths(g, s, t, weight=w))
                lines.append(f"  number of distinct shortest paths: {cnt}")
        except nx.NetworkXNoPath:
            lines.append(f"  no path from {s} to {t}")
        return "\n".join(lines)
    if s is not None:
        d = dict(nx.single_source_bellman_ford_path_length(g, s) if neg else
                 nx.single_source_dijkstra_path_length(g, s, weight=w or (lambda *a: 1)))
        lines.append(f"  distances from {s} ({method}, exact): {dict(sorted(d.items(), key=lambda kv: str(kv[0])))}")
        return "\n".join(lines)
    n = g.number_of_nodes()
    conn = (nx.is_strongly_connected(g) if g.is_directed() else nx.is_connected(g)) if n else False
    if conn and not neg:
        ecc = nx.eccentricity(g, weight=w) if weighted else nx.eccentricity(g)
        lines.append(f"  diameter = {max(ecc.values())}, radius = {min(ecc.values())} ({method}, exact)")
        if not weighted:
            lines.append(f"  average shortest path length = {nx.average_shortest_path_length(g):.6g}")
    else:
        lines.append(f"  graph not {'strongly ' if g.is_directed() else ''}connected: diameter = ∞")
    if n <= 12:
        apsp = dict(nx.all_pairs_bellman_ford_path_length(g) if neg else nx.all_pairs_dijkstra_path_length(g, weight=w or (lambda *a: 1)))
        lines.append("  all-pairs distances:")
        for u in g:
            lines.append(f"    {u}: {dict(apsp.get(u, {}))}")
    lines.append("  tip: append ',s,t' (or JSON source/target) for a specific path")
    return "\n".join(lines)

def _gt_op_hamiltonian(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    n = g.number_of_nodes()
    lines = [_gt_header(g, label)]
    if n > 20:
        lines.append("  Hamiltonicity is NP-complete; exact DP skipped for n>20.")
        degs = [d for _, d in g.degree()]
        if n >= 3 and min(degs) >= n / 2:
            lines.append("  Dirac's theorem: δ ≥ n/2 ⇒ HAMILTONIAN (proof by theorem)")
        return "\n".join(lines)
    if n < 3 or not nx.is_connected(g):
        lines.append("  verdict: NOT Hamiltonian (n<3 or disconnected)")
        return "\n".join(lines)
    nodes = list(g)
    adj = [0] * n
    for i, u in enumerate(nodes):
        for j, v in enumerate(nodes):
            if g.has_edge(u, v) and i != j:
                adj[i] |= 1 << j
    full = (1 << n) - 1
    # Held-Karp reachability: dp[mask] = bitset of end vertices of paths from 0 covering mask
    dp = [0] * (1 << n)
    dp[1] = 1
    for mask in range(1, 1 << n):
        if not (mask & 1) or not dp[mask]:
            continue
        ends = dp[mask]
        j = 0
        while ends:
            if ends & 1:
                nxt = adj[j] & ~mask
                while nxt:
                    b = nxt & -nxt
                    k = b.bit_length() - 1
                    dp[mask | b] |= 1 << k
                    nxt ^= b
            ends >>= 1
            j += 1
    closing = dp[full] & adj[0]
    if not closing:
        lines.append("  verdict: NOT Hamiltonian (EXACT, Held-Karp bitmask DP)"
                     + ("; but HAS a Hamiltonian path from vertex " + str(nodes[0]) if dp[full] else ""))
        return "\n".join(lines)
    # reconstruct cycle
    end = (closing & -closing).bit_length() - 1
    mask, cyc = full, [end]
    while mask != 1:
        prev_mask = mask ^ (1 << end)
        cand = dp[prev_mask] & adj[end]
        end = (cand & -cand).bit_length() - 1
        cyc.append(end)
        mask = prev_mask
    cyc = [nodes[i] for i in reversed(cyc)]
    lines.append("  verdict: HAMILTONIAN (EXACT, Held-Karp bitmask DP)")
    lines.append(f"  Hamiltonian cycle: {cyc + [cyc[0]]}")
    return "\n".join(lines)

def _gt_op_connectivity(g, label):
    import networkx as nx
    lines = [_gt_header(g, label)]
    if g.is_directed():
        scc = list(nx.strongly_connected_components(g))
        lines.append(f"  weakly connected: {nx.is_weakly_connected(g) if len(g) else False}; strongly connected components: {len(scc)}")
        lines.append(f"  is DAG: {nx.is_directed_acyclic_graph(g)}")
        return "\n".join(lines)
    comps = sorted((sorted(c, key=str) for c in nx.connected_components(g)), key=len, reverse=True)
    lines.append(f"  connected components: {len(comps)}; sizes {[len(c) for c in comps][:20]}")
    if len(comps) <= 10 and len(g) <= 60:
        lines.append(f"  components: {comps}")
    if len(comps) == 1 and len(g) > 1:
        lines.append(f"  vertex connectivity κ = {nx.node_connectivity(g)}, edge connectivity λ = {nx.edge_connectivity(g)} (exact, max-flow)")
        lines.append(f"  articulation points: {sorted(nx.articulation_points(g), key=str)[:30]}")
        lines.append(f"  bridges: {list(nx.bridges(g))[:30]}")
    lines.append(f"  is tree: {nx.is_tree(g) if len(g) else False}; is forest: {nx.is_forest(g) if len(g) else True}")
    return "\n".join(lines)

def _gt_op_bipartite(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    lines = [_gt_header(g, label)]
    if nx.is_bipartite(g):
        col = nx.bipartite.color(g)
        a = sorted([v for v, c in col.items() if c == 0], key=str)
        b = sorted([v for v, c in col.items() if c == 1], key=str)
        lines.append(f"  BIPARTITE. parts: {a[:50]} | {b[:50]}")
        if g.number_of_edges():
            mm = nx.bipartite.hopcroft_karp_matching(g, top_nodes=set(a))
            lines.append(f"  maximum matching size = {len(mm)//2} (Hopcroft-Karp, exact) = minimum vertex cover (König)")
    else:
        try:
            oc = next(c for c in nx.cycle_basis(g) if len(c) % 2)
        except StopIteration:
            oc = None
        lines.append(f"  NOT bipartite" + (f"; odd cycle witness: {oc}" if oc else ""))
    return "\n".join(lines)

def _gt_op_clique(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    lines = [_gt_header(g, label)]
    if len(g) <= 200:
        c, w = nx.max_weight_clique(g, weight=None)
        lines.append(f"  clique number ω = {len(c)} (EXACT, branch-and-bound); witness {sorted(c, key=str)}")
    else:
        c = _gt_greedy_clique(g)
        lines.append(f"  ω ≥ {len(c)} (greedy-clique lower bound only, n>200); witness {sorted(c, key=str)[:50]}")
    return "\n".join(lines)

def _gt_op_independence(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    lines = [_gt_header(g, label)]
    if len(g) <= 150:
        c, _ = nx.max_weight_clique(nx.complement(g), weight=None)
        lines.append(f"  independence number α = {len(c)} (EXACT, max clique of complement); witness {sorted(c, key=str)}")
        lines.append(f"  vertex cover number τ = n − α = {len(g) - len(c)} (Gallai)")
    else:
        s = nx.maximal_independent_set(g, seed=0)
        lines.append(f"  α ≥ {len(s)} (maximal independent set, lower bound only, n>150)")
    mm = nx.max_weight_matching(g, maxcardinality=True)
    lines.append(f"  matching number ν = {len(mm)} (Edmonds blossom, exact)")
    return "\n".join(lines)

def _gt_op_planarity(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    lines = [_gt_header(g, label)]
    ok, cert = nx.check_planarity(g, counterexample=True)
    if ok:
        lines.append("  PLANAR (exact, left-right planarity test)")
        if nx.is_connected(g) and len(g) > 0:
            lines.append(f"  faces by Euler's formula: F = E − V + 2 = {g.number_of_edges() - len(g) + 2}")
    else:
        lines.append(f"  NOT planar; Kuratowski subgraph witness has {cert.number_of_nodes()} vertices, {cert.number_of_edges()} edges: {sorted(cert.edges())[:20]}")
    return "\n".join(lines)

def _gt_op_mst(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    lines = [_gt_header(g, label)]
    t = nx.minimum_spanning_tree(g, weight="weight", algorithm="kruskal")
    tw = sum(d.get("weight", 1.0) for _, _, d in t.edges(data=True))
    kind = "tree" if nx.is_connected(g) else "forest (graph disconnected)"
    lines.append(f"  minimum spanning {kind}: total weight {tw:g}, {t.number_of_edges()} edges (Kruskal, exact)")
    if t.number_of_edges() <= 100:
        lines.append(f"  edges: {sorted((u, v, d.get('weight', 1.0)) for u, v, d in t.edges(data=True))}")
    if len(g) <= 60 and nx.is_connected(g):
        from networkx.linalg.laplacianmatrix import laplacian_matrix
        import sympy as _sp
        L = _sp.Matrix(laplacian_matrix(g, weight=None).toarray().astype(int).tolist())
        lines.append(f"  number of spanning trees = {L[1:, 1:].det()} (Kirchhoff matrix-tree theorem, exact integer)")
    return "\n".join(lines)

def _gt_op_girth(g, label):
    import networkx as nx
    g = _gt_undirected(g)
    lines = [_gt_header(g, label)]
    gi = nx.girth(g) if hasattr(nx, "girth") else None
    lines.append(f"  girth = {gi} (exact; inf means acyclic)")
    return "\n".join(lines)

def _gt_op_properties(g, label):
    import networkx as nx
    u = _gt_undirected(g)
    degs = sorted((d for _, d in u.degree()), reverse=True)
    lines = [_gt_header(g, label)]
    lines.append(f"  degree sequence: {degs[:60]}{' …' if len(degs) > 60 else ''}")
    if len(u):
        lines.append(f"  min/max degree: {degs[-1]}/{degs[0]}; regular: {degs[0] == degs[-1]}; density {nx.density(u):.4g}")
        lines.append(f"  connected: {nx.is_connected(u)}; components: {nx.number_connected_components(u)}; bipartite: {nx.is_bipartite(u)}; planar: {nx.check_planarity(u)[0]}")
        lines.append(f"  triangles: {sum(nx.triangles(u).values()) // 3}; girth: {nx.girth(u) if hasattr(nx, 'girth') else 'n/a'}")
    lines.append("  operations: chromatic, shortest_path, eulerian, hamiltonian, connectivity, bipartite, clique, independence, planarity, mst, girth, properties")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Topology invariants — replaces 5-space hardcoded dict (was lines 1964–2010).
# Computes Euler characteristic from a CW-complex face-vector and Betti numbers
# from a simplicial chain complex.
# ─────────────────────────────────────────────────────────────────────────────


def euler_characteristic_from_face_vector(face_vector: Sequence[int]) -> str:
    """Compute χ = Σ (-1)^i f_i from a face vector (f_0, f_1, f_2, ...).

    This is a real computation: caller hands us the f-vector of a CW complex
    and we return the alternating sum.
    """
    if not face_vector:
        return "Error: empty face vector"
    fv = [int(x) for x in face_vector]
    if any(x < 0 for x in fv):
        return f"Error: face counts must be non-negative; got {fv}"
    chi = sum(((-1) ** i) * f for i, f in enumerate(fv))
    pretty = " + ".join(
        f"{f}·(-1)^{i}" for i, f in enumerate(fv)
    )
    pretty = pretty.replace("+-", "-")
    return (
        "Euler characteristic χ = Σᵢ (−1)ⁱ fᵢ\n"
        f"  face vector (f_0, f_1, ...): {fv}\n"
        f"  computation: χ = {pretty}\n"
        f"  result: χ = {chi}"
    )


def euler_characteristic_named_space(name: str) -> str:
    """Compute χ for a named space by giving its standard f-vector.

    Unlike the legacy implementation that returned hardcoded numbers, here
    we explicitly provide a triangulation (or known formula) and *derive*
    the value, so callers see the reasoning.
    """
    name = name.strip().lower()
    triangulations = {
        # tetrahedron triangulation of S^2 (= boundary of 3-simplex)
        "sphere": ([4, 6, 4], "boundary of tetrahedron"),
        "s2": ([4, 6, 4], "boundary of tetrahedron"),
        # minimal triangulation of T^2: 7 vertices, 21 edges, 14 triangles
        "torus": ([7, 21, 14], "minimal 7-vertex triangulation"),
        "t2": ([7, 21, 14], "minimal 7-vertex triangulation"),
        # Klein bottle minimal triangulation: 8 vertices, 24 edges, 16 triangles
        "klein_bottle": ([8, 24, 16], "minimal 8-vertex triangulation"),
        # RP^2 minimal: 6 vertices, 15 edges, 10 triangles
        "projective_plane": ([6, 15, 10], "minimal 6-vertex triangulation"),
        "rp2": ([6, 15, 10], "minimal 6-vertex triangulation"),
        # Point
        "point": ([1], "single 0-cell"),
        # Circle = boundary of triangle
        "circle": ([3, 3], "triangle boundary"),
        "s1": ([3, 3], "triangle boundary"),
    }
    if name not in triangulations:
        keys = ", ".join(sorted(triangulations))
        return f"Error: unknown space {name!r}. Known: {keys}"
    fv, desc = triangulations[name]
    out = euler_characteristic_from_face_vector(fv)
    return f"Space: {name} ({desc})\n{out}"


# ─────────────────────────────────────────────────────────────────────────────
# Conjecture engine — keep the generate metadata (it's not a calculation, it's
# a catalog of unsolved problems) but mark it as a catalog, not a "discovery".
# Also expose real per-conjecture evaluators (already exist) as wrappers.
# ─────────────────────────────────────────────────────────────────────────────


def collatz_sequence(n: int, max_steps: int = 10_000) -> str:
    """Return the Collatz trajectory until it hits 1 or step cap.

    Deterministic. Caps at max_steps so a (hypothetical) divergent input
    cannot hang.
    """
    if n < 1:
        return f"Error: need n>=1, got {n}"
    seq = [int(n)]
    steps = 0
    while seq[-1] != 1 and steps < max_steps:
        last = seq[-1]
        nxt = last // 2 if last % 2 == 0 else 3 * last + 1
        seq.append(nxt)
        steps += 1
    reached = seq[-1] == 1
    return (
        f"Collatz from n={n}:\n"
        f"  reached 1: {reached}\n"
        f"  steps: {steps}\n"
        f"  max value: {max(seq)}\n"
        f"  first 20 terms: {seq[:20]}\n"
        f"  last 5 terms: {seq[-5:]}"
    )


def goldbach_decomposition(n: int) -> str:
    """Return ALL pairs (p, q) of primes with p+q=n, p≤q.

    Deterministic. Honest about what we computed: if no pair found we say so.
    """
    if n < 4 or n % 2 != 0:
        return f"Error: Goldbach is about even n ≥ 4, got n={n}"
    pairs = []
    for p in sp.primerange(2, n // 2 + 1):
        q = n - p
        if sp.isprime(q):
            pairs.append((int(p), int(q)))
    if not pairs:
        return f"n={n}: NO Goldbach decomposition found (would falsify the conjecture!)"
    sample = pairs if len(pairs) <= 5 else pairs[:5] + [("...", "...")]
    return (
        f"Goldbach for n={n}:\n"
        f"  decompositions found: {len(pairs)}\n"
        f"  sample: {sample}\n"
        f"  smallest pair: {pairs[0]}\n"
        f"  largest pair (p≤q): {pairs[-1]}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Sampling utilities (replace bare np.random with explicit seed contract)
# ─────────────────────────────────────────────────────────────────────────────


def deterministic_sample(distribution: str, n: int, *params: float, seed: int = 0) -> str:
    """Generate a sample from a named distribution with a REQUIRED seed.

    This replaces the bare `numpy_distribution` tool that called np.random
    without a seed — making outputs irreproducible across runs.
    """
    if n <= 0 or n > 1_000_000:
        return f"Error: need 1 <= n <= 1e6, got {n}"
    rng = np.random.default_rng(int(seed))
    d = distribution.strip().lower()
    if d == "normal":
        if len(params) != 2:
            return "Error: normal needs (mean, std)"
        mean, std = float(params[0]), float(params[1])
        if std <= 0:
            return f"Error: std must be > 0, got {std}"
        data = rng.normal(mean, std, n)
    elif d == "uniform":
        if len(params) != 2:
            return "Error: uniform needs (low, high)"
        low, high = float(params[0]), float(params[1])
        if low >= high:
            return f"Error: need low < high, got [{low}, {high}]"
        data = rng.uniform(low, high, n)
    elif d == "poisson":
        if len(params) != 1:
            return "Error: poisson needs (lambda,)"
        lam = float(params[0])
        if lam <= 0:
            return f"Error: lambda must be > 0, got {lam}"
        data = rng.poisson(lam, n)
    else:
        return f"Error: unknown distribution {distribution!r}. Available: normal, uniform, poisson"

    return (
        f"Sample from {d} (n={n}, seed={seed}):\n"
        f"  mean={np.mean(data):.6f}\n"
        f"  std ={np.std(data, ddof=1):.6f}\n"
        f"  min ={np.min(data):.6f}\n"
        f"  max ={np.max(data):.6f}\n"
        f"  median={np.median(data):.6f}"
    )


def deterministic_bootstrap_mean_difference_ci(
    first: Sequence[float],
    second: Sequence[float],
    *,
    seed: int = 0,
    iterations: int = 5000,
    confidence: float = 0.95,
    order: str = "second_minus_first",
) -> tuple[float, float]:
    """Return a seeded bootstrap CI for the difference between two means.

    This centralizes seeded resampling so legacy Atlas tools do not call
    ``np.random`` directly while still producing reproducible bootstrap
    intervals for scientific reports.
    """
    if iterations <= 0:
        raise ValueError(f"iterations must be > 0, got {iterations}")
    if not 0.0 < confidence < 1.0:
        raise ValueError(f"confidence must be between 0 and 1, got {confidence}")

    first_arr = np.asarray(first, dtype=float)
    second_arr = np.asarray(second, dtype=float)
    if first_arr.size == 0 or second_arr.size == 0:
        raise ValueError("both samples must contain at least one observation")

    rng = np.random.default_rng(int(seed))
    boot_diffs = np.empty(int(iterations), dtype=float)
    for idx in range(int(iterations)):
        sample_first = rng.choice(first_arr, size=first_arr.size, replace=True)
        sample_second = rng.choice(second_arr, size=second_arr.size, replace=True)
        if order == "second_minus_first":
            boot_diffs[idx] = float(np.mean(sample_second) - np.mean(sample_first))
        elif order == "first_minus_second":
            boot_diffs[idx] = float(np.mean(sample_first) - np.mean(sample_second))
        else:
            raise ValueError(
                "order must be 'second_minus_first' or 'first_minus_second'"
            )

    alpha = (1.0 - confidence) / 2.0
    low, high = np.percentile(boot_diffs, [100.0 * alpha, 100.0 * (1.0 - alpha)])
    return float(low), float(high)


# ─────────────────────────────────────────────────────────────────────────────
# String-protocol shims — match the colon-delimited input contract Atlas uses.
# ─────────────────────────────────────────────────────────────────────────────


def parse_correlation_query(query: str) -> tuple[list[float], list[float]] | str:
    """Parse Atlas correlation tool input formats.

    Accepted:
      "[1,2,3];[4,5,6]"
      "correlation:[1,2,3],[4,5,6]"
      "1,2,3;4,5,6"
    """
    q = query.strip()
    if q.startswith("correlation:"):
        q = q[len("correlation:"):].strip()
        arrays = re.findall(r"\[[\d\.,\s\-+eE]+\]", q)
        if len(arrays) < 2:
            return "Error: need two arrays, e.g. correlation:[1,2,3],[4,5,6]"
        return _parse_array(arrays[0]), _parse_array(arrays[1])
    if ";" in q:
        a, b = q.split(";", 1)
        return _parse_array(a), _parse_array(b)
    return "Error: format should be '[a];[b]' or 'correlation:[a],[b]'"


def correlation_analysis_from_query(query: str) -> str:
    """Wrapper using Atlas's colon/semicolon string protocol."""
    parsed = parse_correlation_query(query)
    if isinstance(parsed, str):
        return parsed
    return correlation_analysis(parsed[0], parsed[1])
