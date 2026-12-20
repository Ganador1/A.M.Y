#!/usr/bin/env python3
"""Exact combinatorial solver back end for the Atlas math solver tools.

Runs in A.M.Y's main virtualenv (which has ortools, python-sat, z3, networkx, scipy),
reads one JSON request on stdin and writes one JSON result on stdout. Every solution a
solver returns is re-checked here against the original constraints before it is
reported, so the caller can tell "solver claims X" from "X verified".

Files are only read or written inside directories named ``workspace`` under
``<repo>/output`` (the per-cell workspaces created by the campaign launcher).
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = (ROOT / "output").resolve()
MAX_TIME = 240.0           # foreground solves must finish inside the Atlas worker's 300 s budget
MAX_JOB_SECONDS = 4 * 3600  # background jobs
MAX_INLINE_LITERALS = 2_000_000
MAX_LIST_RETURN = 2000
MAX_JOBS_PER_WORKSPACE = 2

sys.path.insert(0, str(ROOT))


class ToolError(Exception):
    pass


# ---------------------------------------------------------------------------
# paths
# ---------------------------------------------------------------------------

def _safe_path(p: str, *, must_exist: bool = False) -> Path:
    if not isinstance(p, str) or not p.strip():
        raise ToolError("path must be a non-empty string")
    path = Path(p).expanduser().resolve()
    try:
        rel = path.relative_to(OUTPUT_ROOT)
    except ValueError:
        raise ToolError(f"path must be inside a workspace under {OUTPUT_ROOT}: {p}")
    if "workspace" not in rel.parts:
        raise ToolError(f"path must be inside a directory named 'workspace': {p}")
    if must_exist and not path.exists():
        raise ToolError(f"file not found: {p}")
    return path


def _workspace_of(p: str) -> Path:
    path = _safe_path(p)
    parts = path.relative_to(OUTPUT_ROOT).parts
    idx = parts.index("workspace")
    return OUTPUT_ROOT.joinpath(*parts[: idx + 1])


def _load_json_arg(req: dict, inline_key: str, path_key: str):
    if req.get(inline_key) is not None:
        return req[inline_key]
    if req.get(path_key):
        path = _safe_path(req[path_key], must_exist=True)
        return json.loads(path.read_text(encoding="utf-8"))
    raise ToolError(f"provide '{inline_key}' or '{path_key}'")


def _maybe_write(req: dict, obj) -> str | None:
    out = req.get("output_path")
    if not out:
        return None
    path = _safe_path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    os.replace(tmp, path)
    return str(path)


def _time_limit(req: dict, default: float = 60.0) -> float:
    t = req.get("time_limit", default)
    if not isinstance(t, (int, float)) or t <= 0:
        raise ToolError("time_limit must be a positive number of seconds")
    return float(min(t, MAX_TIME))


# ---------------------------------------------------------------------------
# SAT
# ---------------------------------------------------------------------------

def _parse_dimacs(text: str) -> tuple[list[list[int]], int]:
    clauses, cur, nv = [], [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "c%":
            continue
        if line.startswith("p"):
            parts = line.split()
            if len(parts) >= 3:
                nv = int(parts[2])
            continue
        for tok in line.split():
            v = int(tok)
            if v == 0:
                clauses.append(cur)
                cur = []
            else:
                cur.append(v)
    if cur:
        clauses.append(cur)
    return clauses, nv


def _solve_forked(Solver, name, clauses, assumptions, max_models, nv, time_limit):
    """Run the SAT search in a child process; return (models, status, timed_out)."""
    import select
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:  # child
        os.close(r)
        import resource as _resource, math as _math
        _lim = int(_math.ceil(float(time_limit))) + 5
        signal.alarm(_lim)  # the child enforces its own limit even if the parent is killed
        try:
            _soft, _hard = _resource.getrlimit(_resource.RLIMIT_CPU)
            _new = _lim if _soft == _resource.RLIM_INFINITY else min(_soft, _lim)
            _resource.setrlimit(_resource.RLIMIT_CPU, (_new, _hard))
        except (ValueError, OSError):
            pass
        try:
            with os.fdopen(w, "w") as out:
              try:
                with Solver(name=name, bootstrap_with=clauses) as s:
                    found = 0
                    while found < max_models:
                        res = s.solve(assumptions=assumptions)
                        if res is True:
                            model = s.get_model()
                            out.write(json.dumps({"model": model}) + "\n")
                            out.flush()
                            found += 1
                            s.add_clause([-lit for lit in model if abs(lit) <= nv])
                        else:
                            out.write(json.dumps({"done": "exhausted" if found else "unsat"}) + "\n")
                            break
                    else:
                        out.write(json.dumps({"done": "limit"}) + "\n")
              except BaseException as exc:
                out.write(json.dumps({"error": f"{type(exc).__name__}: {exc}"}) + "\n")
        finally:
            os._exit(0)
    os.close(w)
    models, done, buf = [], None, b""
    solver_error = None
    deadline = time.time() + time_limit
    timed_out = False
    try:
        while done is None:
            remaining = deadline - time.time()
            if remaining <= 0:
                timed_out = True
                break
            ready, _, _ = select.select([r], [], [], min(remaining, 1.0))
            if not ready:
                continue
            chunk = os.read(r, 1 << 20)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                msg = json.loads(line)
                if "model" in msg:
                    models.append(msg["model"])
                elif "error" in msg:
                    done = "crashed"
                    solver_error = msg["error"]
                else:
                    done = msg["done"]
    finally:
        os.close(r)
        try:
            os.kill(pid, signal.SIGKILL if timed_out or done is None else 0)
        except OSError:
            pass
        try:
            os.waitpid(pid, 0)
        except OSError:
            pass
    if solver_error and not models:
        raise ToolError(f"solver failed: {solver_error}")
    if models:
        status = "SAT"
    elif done == "unsat":
        status = "UNSAT"
    else:
        status = "UNKNOWN"
    return models, status, timed_out


def _check_int_clauses(clauses) -> int:
    if not isinstance(clauses, list):
        raise ToolError("clauses must be a list of lists of non-zero integers")
    total = 0
    for c in clauses:
        if not isinstance(c, list) or any(not isinstance(x, int) or isinstance(x, bool) or x == 0 for x in c):
            raise ToolError("every clause must be a list of non-zero integers")
        total += len(c)
    if total > MAX_INLINE_LITERALS:
        raise ToolError("formula too large")
    return total


def op_sat(req: dict) -> dict:
    from pysat.formula import CNF
    from pysat.solvers import Solver, SolverNames
    from pysat.card import CardEnc, EncType

    if req.get("cnf_path"):
        clauses, nv = _parse_dimacs(_safe_path(req["cnf_path"], must_exist=True).read_text())
    elif req.get("dimacs"):
        clauses, nv = _parse_dimacs(str(req["dimacs"]))
    else:
        clauses = req.get("clauses")
        nv = int(req.get("num_vars") or 0)
    _check_int_clauses(clauses)
    nv = max([nv] + [abs(x) for c in clauses for x in c] or [0])
    base_clauses = [list(c) for c in clauses]

    enc_map = {"seqcounter": EncType.seqcounter, "totalizer": EncType.totalizer, "sortnetwrk": EncType.sortnetwrk,
               "cardnetwrk": EncType.cardnetwrk, "mtotalizer": EncType.mtotalizer, "kmtotalizer": EncType.kmtotalizer,
               "pairwise": EncType.pairwise, "ladder": EncType.ladder}
    cards = req.get("cardinality") or []
    all_clauses = list(base_clauses)
    top = nv
    for card in cards:
        lits = card.get("lits")
        bound = card.get("bound")
        op = card.get("op", "<=")
        if not isinstance(lits, list) or not lits or not isinstance(bound, int):
            raise ToolError("cardinality entries need 'lits' (non-empty list) and integer 'bound'")
        _check_int_clauses([lits])
        enc = enc_map.get(card.get("encoding", "seqcounter"))
        if enc is None:
            raise ToolError(f"unknown encoding; use one of {sorted(enc_map)}")
        if op == "<=":
            cnf = CardEnc.atmost(lits=lits, bound=bound, top_id=top, encoding=enc)
        elif op == ">=":
            cnf = CardEnc.atleast(lits=lits, bound=bound, top_id=top, encoding=enc)
        elif op == "==":
            cnf = CardEnc.equals(lits=lits, bound=bound, top_id=top, encoding=enc)
        else:
            raise ToolError("cardinality op must be <=, >= or ==")
        all_clauses.extend(cnf.clauses)
        top = max(top, cnf.nv)

    name = req.get("solver", "cadical195")
    valid_names = [k for k in vars(SolverNames) if not k.startswith("_")]
    if name not in valid_names:
        raise ToolError(f"unknown solver {name!r}; available: {valid_names}")
    tl = _time_limit(req)
    max_models = int(req.get("max_models", 1))
    max_models = max(1, min(max_models, 100))
    assumptions = req.get("assumptions") or []
    t0 = time.time()
    # pysat's CaDiCaL / Kissat / Lingeling ignore interrupt(), so a Timer cannot bound them.
    # Solve in a forked child that streams each model and is killed at the time limit.
    models, status, timed_out = _solve_forked(Solver, name, all_clauses, assumptions, max_models, nv, tl)
    elapsed = round(time.time() - t0, 3)

    verified = []
    for m in models:
        assign = {abs(l): l > 0 for l in m}
        ok = all(any(assign.get(abs(l), False) == (l > 0) for l in c) for c in base_clauses)
        for card in cards:
            cnt = sum(1 for l in card["lits"] if assign.get(abs(l), False) == (l > 0))
            op, b = card.get("op", "<="), card["bound"]
            ok = ok and (cnt <= b if op == "<=" else cnt >= b if op == ">=" else cnt == b)
        verified.append(ok)
    true_vars = [[l for l in m if l > 0 and l <= nv] for m in models]
    out = {
        "status": status, "solver": name, "elapsed_seconds": elapsed, "num_vars": nv,
        "num_clauses": len(base_clauses), "aux_clauses": len(all_clauses) - len(base_clauses),
        "models_found": len(models), "models_verified": verified, "timed_out": timed_out,
        "note": "UNSAT is the solver's claim (no proof certificate); SAT models are re-checked against every clause and cardinality constraint.",
    }
    written = _maybe_write(req, {"status": status, "true_vars": true_vars})
    if written:
        out["output_path"] = written
    out["true_vars"] = [tv[:MAX_LIST_RETURN] for tv in true_vars[:3]]
    if any(len(tv) > MAX_LIST_RETURN for tv in true_vars[:3]) or len(true_vars) > 3:
        out["truncated"] = True
    return out


# ---------------------------------------------------------------------------
# CP-SAT with a small JSON constraint language
# ---------------------------------------------------------------------------

def _lin(terms, var):
    return sum(int(c) * var[v] for c, v in terms)


def _lin_val(terms, val):
    return sum(int(c) * val[v] for c, v in terms)


def op_cpsat(req: dict) -> dict:
    from ortools.sat.python import cp_model

    spec = _load_json_arg(req, "model", "model_path")
    if not isinstance(spec, dict):
        raise ToolError("model must be a JSON object")
    m = cp_model.CpModel()
    var, dom = {}, {}
    for name, rng in (spec.get("int_vars") or {}).items():
        lo, hi = int(rng[0]), int(rng[1])
        if lo > hi:
            raise ToolError(f"empty domain for {name}")
        var[name] = m.NewIntVar(lo, hi, name)
        dom[name] = (lo, hi)
    bools = spec.get("bool_vars") or []
    if isinstance(bools, int):
        bools = [f"b{i}" for i in range(bools)]
    for name in bools:
        var[name] = m.NewBoolVar(name)
        dom[name] = (0, 1)
    if not var:
        raise ToolError("declare 'int_vars' {name: [lo, hi]} and/or 'bool_vars' [names] or an integer count")

    def lit(token):
        neg = isinstance(token, str) and token.startswith("~")
        name = token[1:] if neg else token
        if name not in var or dom[name] != (0, 1):
            raise ToolError(f"unknown boolean variable {name!r}")
        return var[name].Not() if neg else var[name]

    def check_terms(terms):
        if not isinstance(terms, list) or any(not (isinstance(t, list) and len(t) == 2 and t[1] in var) for t in terms):
            raise ToolError("terms must be [[coef, var_name], ...] with declared variables")

    cons = spec.get("constraints") or []
    for c in cons:
        t = c.get("type")
        if t == "linear":
            check_terms(c["terms"])
            e, rhs, op = _lin(c["terms"], var), int(c["rhs"]), c.get("op", "<=")
            if op == "<=":
                m.Add(e <= rhs)
            elif op == ">=":
                m.Add(e >= rhs)
            elif op == "==":
                m.Add(e == rhs)
            elif op == "!=":
                m.Add(e != rhs)
            else:
                raise ToolError("linear op must be <=, >=, == or !=")
        elif t == "clause":
            m.AddBoolOr([lit(x) for x in c["lits"]])
        elif t == "at_most_one":
            m.AddAtMostOne([lit(x) for x in c["lits"]])
        elif t == "exactly_one":
            m.AddExactlyOne([lit(x) for x in c["lits"]])
        elif t == "implication":
            m.AddImplication(lit(c["if"]), lit(c["then"]))
        elif t == "all_different":
            m.AddAllDifferent([var[v] for v in c["vars"]])
        else:
            raise ToolError(f"unknown constraint type {t!r}; use linear, clause, at_most_one, exactly_one, implication, all_different")
    obj = spec.get("objective")
    if obj:
        check_terms(obj["terms"])
        (m.Maximize if obj.get("sense", "min") == "max" else m.Minimize)(_lin(obj["terms"], var))
    for name, v in (spec.get("hint") or {}).items():
        if name in var:
            m.AddHint(var[name], int(v))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = _time_limit(req)
    solver.parameters.num_workers = 1
    if req.get("seed") is not None:
        solver.parameters.random_seed = int(req["seed"])
    t0 = time.time()
    st = solver.Solve(m)
    status = solver.StatusName(st)
    out = {"status": status, "elapsed_seconds": round(time.time() - t0, 3), "num_vars": len(var), "num_constraints": len(cons)}
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        val = {n: int(solver.Value(v)) for n, v in var.items()}
        bad = []
        for i, c in enumerate(cons):
            t = c["type"]
            if t == "linear":
                e, rhs, op = _lin_val(c["terms"], val), int(c["rhs"]), c.get("op", "<=")
                ok = {"<=": e <= rhs, ">=": e >= rhs, "==": e == rhs, "!=": e != rhs}[op]
            else:
                lv = [1 - val[x[1:]] if x.startswith("~") else val[x] for x in c.get("lits", [])] if t != "all_different" else None
                if t == "clause":
                    ok = sum(lv) >= 1
                elif t == "at_most_one":
                    ok = sum(lv) <= 1
                elif t == "exactly_one":
                    ok = sum(lv) == 1
                elif t == "implication":
                    a = 1 - val[c["if"][1:]] if c["if"].startswith("~") else val[c["if"]]
                    b = 1 - val[c["then"][1:]] if c["then"].startswith("~") else val[c["then"]]
                    ok = (not a) or bool(b)
                else:
                    vs = [val[v] for v in c["vars"]]
                    ok = len(set(vs)) == len(vs)
            if not ok:
                bad.append(i)
        out["solution_verified"] = not bad
        if bad:
            out["violated_constraint_indices"] = bad[:20]
        if obj:
            out["objective"] = _lin_val(obj["terms"], val)
            out["best_bound"] = solver.BestObjectiveBound()
        written = _maybe_write(req, {"status": status, "values": val})
        if written:
            out["output_path"] = written
        items = list(val.items())
        out["values"] = dict(items[:MAX_LIST_RETURN])
        if len(items) > MAX_LIST_RETURN:
            out["truncated"] = True
    return out


# ---------------------------------------------------------------------------
# MILP (HiGHS through scipy)
# ---------------------------------------------------------------------------

def op_milp(req: dict) -> dict:
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    spec = _load_json_arg(req, "problem", "problem_path")
    c = np.asarray(spec["c"], dtype=float)
    n = c.size
    sense = spec.get("sense", "min")
    cons = []
    rows = []
    for key_a, key_b, kind in (("A_ub", "b_ub", "ub"), ("A_eq", "b_eq", "eq")):
        if spec.get(key_a) is not None:
            A = np.asarray(spec[key_a], dtype=float)
            b = np.asarray(spec[key_b], dtype=float)
            if A.ndim != 2 or A.shape[1] != n or A.shape[0] != b.size:
                raise ToolError(f"{key_a} must be m x {n} and {key_b} length m")
            cons.append(LinearConstraint(A, -np.inf if kind == "ub" else b, b))
            rows.append((A, b, kind))
    bnds = spec.get("bounds")
    lb = np.array([(-np.inf if b[0] is None else b[0]) for b in bnds], float) if bnds else np.zeros(n)
    ub = np.array([(np.inf if b[1] is None else b[1]) for b in bnds], float) if bnds else np.full(n, np.inf)
    integrality = np.asarray(spec.get("integrality", [0] * n), dtype=int)
    t0 = time.time()
    res = milp(-c if sense == "max" else c, constraints=cons, integrality=integrality, bounds=Bounds(lb, ub),
               options={"time_limit": _time_limit(req), "disp": False})
    out = {"status": res.message, "success": bool(res.success), "elapsed_seconds": round(time.time() - t0, 3)}
    if res.x is not None:
        x = res.x
        tol = 1e-6
        ok = bool(np.all(x >= lb - tol) and np.all(x <= ub + tol))
        ok = ok and all(abs(x[i] - round(x[i])) <= tol for i in range(n) if integrality[i])
        for A, b, kind in rows:
            ax = A @ x
            ok = ok and bool(np.all(ax <= b + tol) if kind == "ub" else np.all(np.abs(ax - b) <= tol))
        out.update({"objective": float(c @ x), "solution_verified": ok,
                    "mip_gap": getattr(res, "mip_gap", None), "x": [float(v) for v in x[:MAX_LIST_RETURN]]})
        written = _maybe_write(req, {"x": [float(v) for v in x]})
        if written:
            out["output_path"] = written
    return out


# ---------------------------------------------------------------------------
# graphs
# ---------------------------------------------------------------------------

def _graph_from(req: dict):
    spec = req
    if req.get("graph_path"):
        spec = json.loads(_safe_path(req["graph_path"], must_exist=True).read_text())
    from core.sota_seeds.open_math_frontier import _parse_graph
    parsed = _parse_graph(spec)
    if isinstance(parsed, str):
        raise ToolError(parsed)
    n, adj = parsed
    if n > 600:
        raise ToolError("graph_analyze accepts at most 600 vertices")
    return n, adj


def _max_clique(adj: list[int], deadline: float) -> tuple[list[int], bool]:
    """Exact maximum clique (greedy-colouring bound); returns (clique, exact)."""
    n = len(adj)
    best: list[int] = []
    timed_out = False

    def colour_bound(cand: int) -> list[tuple[int, int]]:
        order, colour, uncol = [], 0, cand
        while uncol:
            colour += 1
            q = uncol
            while q:
                v = q.bit_length() - 1
                q &= ~(1 << v)
                q &= ~adj[v]
                uncol &= ~(1 << v)
                order.append((v, colour))
        return order

    def expand(cand: int, chosen: list[int]):
        nonlocal best, timed_out
        if time.time() > deadline:
            timed_out = True
            return
        for v, col in reversed(colour_bound(cand)):
            if len(chosen) + col <= len(best):
                return
            newc = cand & adj[v]
            if newc:
                expand(newc, chosen + [v])
            elif len(chosen) + 1 > len(best):
                best = chosen + [v]
            cand &= ~(1 << v)
            if timed_out:
                return

    expand((1 << n) - 1, [])
    return sorted(best), not timed_out


def op_graph(req: dict) -> dict:
    import networkx as nx
    import numpy as np

    n, adj = _graph_from(req)
    tl = _time_limit(req, 60.0)
    deadline = time.time() + tl
    ops = req.get("ops") or ["basic", "clique_number", "independence_number", "spectrum"]
    full = (1 << n) - 1
    comp = [(full & ~adj[i]) & ~(1 << i) for i in range(n)]
    G = nx.Graph()
    G.add_nodes_from(range(n))
    G.add_edges_from((i, j) for i in range(n) for j in range(i + 1, n) if adj[i] >> j & 1)
    out = {"n": n, "m": G.number_of_edges()}
    for op in ops:
        if op == "basic":
            degs = [d for _, d in G.degree()]
            out.update({"min_degree": min(degs), "max_degree": max(degs), "regular": len(set(degs)) == 1,
                        "triangles": sum(nx.triangles(G).values()) // 3, "connected": nx.is_connected(G) if n else True,
                        "girth": nx.girth(G) if hasattr(nx, "girth") else None,
                        "wl_hash": nx.weisfeiler_lehman_graph_hash(G, iterations=4)})
        elif op == "clique_number":
            c, exact = _max_clique(adj, deadline)
            out["clique_number" if exact else "clique_lower_bound"] = len(c)
            out["max_clique"] = c
        elif op == "independence_number":
            c, exact = _max_clique(comp, deadline)
            out["independence_number" if exact else "independence_lower_bound"] = len(c)
            out["max_independent_set"] = c
        elif op == "spectrum":
            ev = np.linalg.eigvalsh(nx.to_numpy_array(G))
            out["eigenvalues_min_max"] = [float(ev[0]), float(ev[-1])]
            degs = {d for _, d in G.degree()}
            if len(degs) == 1 and n:
                k = degs.pop()
                lmin = float(ev[0])
                if k - lmin > 1e-12:
                    out["hoffman_independence_upper_bound"] = n * (-lmin) / (k - lmin)
        elif op == "chromatic_upper_bound":
            col = nx.coloring.greedy_color(G, strategy="DSATUR")
            out["chromatic_upper_bound_dsatur"] = 1 + max(col.values()) if col else 0
        else:
            raise ToolError(f"unknown op {op!r}; use basic, clique_number, independence_number, spectrum, chromatic_upper_bound")
    out["note"] = "clique/independence numbers are exact unless reported as *_lower_bound (time limit reached)"
    return out


# ---------------------------------------------------------------------------
# SMT (z3, SMT-LIB2)
# ---------------------------------------------------------------------------

def op_smt(req: dict) -> dict:
    import z3

    text = req.get("smtlib")
    if text is None and req.get("smt_path"):
        text = _safe_path(req["smt_path"], must_exist=True).read_text()
    if not isinstance(text, str) or not text.strip():
        raise ToolError("provide 'smtlib' (SMT-LIB2 declarations and assertions, without check-sat) or 'smt_path'")
    s = z3.Solver()
    s.set("timeout", int(_time_limit(req, 30.0) * 1000))
    try:
        s.add(z3.parse_smt2_string(text))
    except z3.Z3Exception as exc:
        raise ToolError(f"SMT-LIB2 parse error: {exc}")
    t0 = time.time()
    r = s.check()
    out = {"result": str(r), "elapsed_seconds": round(time.time() - t0, 3),
           "how_to_prove": "to prove a claim P, assert (not P): 'unsat' means P holds for all values"}
    if r == z3.sat:
        mdl = s.model()
        out["model"] = {str(d.name()): str(mdl[d]) for d in list(mdl.decls())[:MAX_LIST_RETURN]}
    elif r == z3.unknown:
        out["reason"] = s.reason_unknown()
    return out


# ---------------------------------------------------------------------------
# frontier witness check (same code as the host verifier)
# ---------------------------------------------------------------------------

def op_frontier_verify(req: dict) -> dict:
    from core.sota_seeds.open_math_frontier import verify_open_math_candidate
    cand = _load_json_arg(req, "candidate", "candidate_path")
    v = verify_open_math_candidate(cand)
    v.pop("witness", None)
    v["note"] = ("valid candidates passed to frontier_verify are also published to your Frontier Board by the host; "
                 "files named frontier_candidate*.json in your workspace root are harvested after every action")
    return v


# ---------------------------------------------------------------------------
# background jobs
# ---------------------------------------------------------------------------

def _jobs_dir(ws: Path) -> Path:
    d = ws / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _job_state(jd: Path) -> dict:
    meta = json.loads((jd / "job.json").read_text())
    rc_file = jd / "exit_code"
    if rc_file.exists():
        meta["state"] = "finished"
        meta["exit_code"] = int(rc_file.read_text().strip() or -1)
    elif _pid_alive(int(meta.get("pid", -1))):
        meta["state"] = "running"
    else:
        meta["state"] = "died"
    meta["elapsed_seconds"] = round(time.time() - meta["started_epoch"], 1)
    for name, key in (("stdout.log", "stdout_tail"), ("stderr.log", "stderr_tail")):
        f = jd / name
        if f.exists():
            data = f.read_bytes()[-3000:]
            meta[key] = data.decode("utf-8", errors="ignore")
    return meta


def op_job_start(req: dict) -> dict:
    ws = _workspace_of(req.get("workspace") or req.get("script_path") or "")
    jobs = _jobs_dir(ws)
    running = [p for p in jobs.iterdir() if p.is_dir() and (p / "job.json").exists() and _job_state(p)["state"] == "running"]
    if len(running) >= MAX_JOBS_PER_WORKSPACE:
        raise ToolError(f"{len(running)} jobs already running in this workspace ({', '.join(p.name for p in running)}); "
                        "cancel one (solver_job_cancel) or wait")
    script_name = "script.py"
    if req.get("code"):
        code = str(req["code"])
    elif req.get("script_path"):
        sp = _safe_path(req["script_path"], must_exist=True)
        code = sp.read_text()
        if sp.suffix == ".py" and sp.name.replace("_", "").replace("-", "").replace(".", "").isalnum():
            script_name = sp.name  # keep the basename: scripts may dispatch on their own file name
    else:
        raise ToolError("provide 'code' (Python source) or 'script_path' (a .py file in the workspace)")
    from sandbox.executor import SandboxExecutor
    reason = SandboxExecutor({"allow_subprocess": False})._static_sandbox_policy_violation(code, "python")
    if reason:
        raise ToolError(f"blocked by sandbox policy: {reason}")
    try:
        from core.safety_kernel import evaluate_safety
        decision = evaluate_safety(operation="sandbox.execute.python", content=code, domain="sandbox")
        if not decision.allowed:
            raise ToolError("blocked by safety kernel")
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"safety kernel unavailable: {exc}")
    wall = float(req.get("wall_seconds", 3600))
    wall = max(10.0, min(wall, MAX_JOB_SECONDS))
    mem_mb = int(min(int(req.get("max_memory_mb", 1024)), 1536))
    job_id = time.strftime("job_%Y%m%dT%H%M%S") + f"_{os.getpid()}"
    jd = jobs / job_id
    jd.mkdir()
    (jd / script_name).write_text(code, encoding="utf-8")
    import hashlib
    script_sha256 = hashlib.sha256(code.encode("utf-8")).hexdigest()
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    env.update({"PYTHONNOUSERSITE": "1", "MPLBACKEND": "Agg", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                "JOB_DIR": str(jd), "WORKSPACE": str(ws), "HOME": str(jd)})
    wrapper = [sys.executable, str(Path(__file__).resolve()), "--job-wrapper", str(jd), str(int(wall)), str(mem_mb), script_name]
    proc = subprocess.Popen(wrapper, cwd=str(jd), env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    meta = {"job_id": job_id, "pid": proc.pid, "started_epoch": time.time(), "wall_seconds": wall,
            "max_memory_mb": mem_mb, "workspace": str(ws), "job_dir": str(jd), "name": str(req.get("name", ""))[:80],
            "script": script_name, "script_sha256": script_sha256}
    (jd / "job.json").write_text(json.dumps(meta), encoding="utf-8")
    return {"started": True, **meta,
            "how_to_use": ("the script runs with cwd = job_dir = <workspace>/jobs/<job_id>; the workspace is "
                           "pathlib.Path.cwd().parents[1] (or use absolute paths); write checkpoints/results to files "
                           "there; poll with solver_job_status")}


def _job_wrapper(jd: Path, wall: int, mem_mb: int, script_name: str = "script.py") -> int:
    import resource
    try:
        os.nice(10)
    except OSError:
        pass

    def limits():
        try:
            resource.setrlimit(resource.RLIMIT_CPU, (wall + 30, wall + 60))
        except (ValueError, OSError):
            pass
    with (jd / "stdout.log").open("wb") as so, (jd / "stderr.log").open("wb") as se:
        p = subprocess.Popen([sys.executable, "-I", str(jd / script_name)], cwd=str(jd), stdout=so, stderr=se,
                             env=os.environ.copy(), preexec_fn=limits)
        deadline = time.time() + wall
        rc = None
        while rc is None:
            rc = p.poll()
            if rc is not None:
                break
            if time.time() > deadline or (jd / "cancel").exists():
                p.terminate()
                try:
                    rc = p.wait(15)
                except subprocess.TimeoutExpired:
                    p.kill()
                    rc = p.wait()
                break
            try:  # RSS watchdog (macOS ignores RLIMIT_AS)
                rss_kb = int(subprocess.run(["ps", "-o", "rss=", "-p", str(p.pid)], capture_output=True, text=True).stdout.strip() or 0)
                if rss_kb / 1024 > mem_mb:
                    (jd / "killed_rss").write_text(str(rss_kb))
                    p.kill()
                    rc = p.wait()
                    break
            except Exception:
                pass
            time.sleep(2)
    (jd / "exit_code").write_text(str(rc))
    return 0


def op_job_status(req: dict) -> dict:
    ws = _workspace_of(req.get("workspace") or "")
    jobs = _jobs_dir(ws)
    if req.get("job_id"):
        jd = jobs / str(req["job_id"])
        if not (jd / "job.json").exists():
            raise ToolError(f"unknown job {req['job_id']}")
        st = _job_state(jd)
        st["files"] = sorted(p.name for p in jd.iterdir())[:50]
        return st
    return {"jobs": [{k: v for k, v in _job_state(p).items() if not k.endswith("_tail")}
                     for p in sorted(jobs.iterdir()) if (p / "job.json").exists()][-20:]}


def op_job_cancel(req: dict) -> dict:
    ws = _workspace_of(req.get("workspace") or "")
    jd = _jobs_dir(ws) / str(req.get("job_id", ""))
    if not (jd / "job.json").exists():
        raise ToolError("unknown job")
    (jd / "cancel").write_text("1")
    return {"cancel_requested": True, "job_id": jd.name}


OPS = {"sat": op_sat, "cpsat": op_cpsat, "milp": op_milp, "graph": op_graph, "smt": op_smt,
       "frontier_verify": op_frontier_verify, "job_start": op_job_start, "job_status": op_job_status,
       "job_cancel": op_job_cancel}


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--job-wrapper":
        return _job_wrapper(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]),
                            sys.argv[5] if len(sys.argv) > 5 else "script.py")
    try:
        req = json.loads(sys.stdin.read())
        op = req.pop("op", None)
        if op not in OPS:
            raise ToolError(f"unknown op {op!r}")
        out = {"ok": True, **OPS[op](req)}
    except ToolError as exc:
        out = {"ok": False, "error": str(exc)}
    except Exception as exc:  # report, never crash silently
        out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    sys.stdout.write(json.dumps(out, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
