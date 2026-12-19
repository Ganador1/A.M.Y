"""Atlas tool wrappers for exact combinatorial solvers (SAT, CP-SAT, MILP, SMT, graphs, background jobs).

The Atlas worker runs in Atlas's own virtualenv, which lacks ortools / python-sat / z3.
Each tool therefore forwards a JSON request to ``math_solver_runner.py`` executed with
A.M.Y's main interpreter (``<repo>/.venv/bin/python``) and returns the runner's JSON.
Every solution is re-verified by the runner before it is reported.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

_APP_DIR = Path(__file__).resolve().parent
_REPO = _APP_DIR.parents[1]
_RUNNER = _APP_DIR / "math_solver_runner.py"


def _python() -> str:
    override = os.environ.get("AMY_SOLVER_PYTHON")
    if override and Path(override).exists():
        return override
    return str(_REPO / ".venv" / "bin" / "python")


def _call(op: str, query: str, hard_timeout: float = 285.0) -> str:
    try:
        req = json.loads(query) if isinstance(query, str) else dict(query)
    except (TypeError, ValueError) as exc:
        return f"Error: input must be a JSON object ({exc})"
    if not isinstance(req, dict):
        return "Error: input must be a JSON object"
    req["op"] = op
    try:
        proc = subprocess.run([_python(), "-B", str(_RUNNER)], input=json.dumps(req), capture_output=True,
                              text=True, timeout=hard_timeout, cwd=str(_REPO))
    except subprocess.TimeoutExpired:
        return f"Error: solver exceeded the hard limit of {int(hard_timeout)} s (use time_limit <= 240 or a background job)"
    except OSError as exc:
        return f"Error: could not start solver runtime: {exc}"
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        return f"Error: solver runtime failed (rc={proc.returncode}): {proc.stderr[-800:]}"
    if not out.get("ok"):
        return f"Error: {out.get('error', 'unknown solver error')}"
    out.pop("ok", None)
    return json.dumps(out)


def sat_solve(query: str) -> str:
    return _call("sat", query)


def cpsat_solve(query: str) -> str:
    return _call("cpsat", query)


def milp_solve(query: str) -> str:
    return _call("milp", query)


def graph_analyze(query: str) -> str:
    return _call("graph", query)


def smt_solve(query: str) -> str:
    return _call("smt", query)


def frontier_verify(query: str) -> str:
    return _call("frontier_verify", query, hard_timeout=120.0)


def solver_job_start(query: str) -> str:
    return _call("job_start", query, hard_timeout=60.0)


def solver_job_status(query: str) -> str:
    return _call("job_status", query, hard_timeout=60.0)


def solver_job_cancel(query: str) -> str:
    return _call("job_cancel", query, hard_timeout=60.0)


# ---------------------------------------------------------------------------
# Simple-formula front end for Z3 (used by Atlas' z3_prover / z3_verify_theorem)
# ---------------------------------------------------------------------------

_SMT_FUNCS = {"sin", "cos", "tan", "exp", "log", "ln", "sqrt", "asin", "acos", "atan", "sinh", "cosh", "tanh"}


def _formula_to_smt(formula: str, variables=None, sort: str = "Real"):
    """Translate a simple polynomial/relational formula into SMT-LIB2.

    Returns (decls, smt_term, var_names). Supports + - * / ** (non-negative integer powers),
    integer/rational constants, Abs/Min/Max, relations = == != < <= > >=, and/or/not
    (& | ~), and implication written 'A -> B' or 'A => B' at top level.
    Raises ValueError for anything Z3 cannot decide exactly (transcendental functions, ...).
    """
    import re
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr, standard_transformations

    sort = "Int" if str(sort).lower().startswith("int") else "Real"
    text = (formula or "").strip()
    if not text:
        raise ValueError("empty formula")
    low = text.lower()
    for fn in _SMT_FUNCS:
        if re.search(r"\b%s\s*\(" % fn, low):
            raise ValueError(f"function '{fn}' is transcendental/non-polynomial; Z3 cannot decide it exactly")
    text = text.replace("^", "**").replace("≥", ">=").replace("≤", "<=").replace("≠", "!=")
    # top-level implication
    imp = re.split(r"\s*(?:->|=>|⇒)\s*", text)
    if len(imp) > 2:
        raise ValueError("chain of implications is ambiguous; use parentheses-free 'A -> B'")
    text = re.sub(r"(?<![<>=!])=(?!=)", "==", imp[-1])
    hyp = re.sub(r"(?<![<>=!])=(?!=)", "==", imp[0]) if len(imp) == 2 else None
    def _bool_syntax(s):
        # Python's & | ~ bind tighter than comparisons: parenthesise every top-level operand
        s = re.sub(r"\band\b", "&", s)
        s = re.sub(r"\bor\b", "|", s)
        s = re.sub(r"\bnot\b", "~", s)
        pieces, ops, depth, cur = [], [], 0, ""
        for ch in s:
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0 and ch in "&|":
                pieces.append(cur)
                ops.append(ch)
                cur = ""
            else:
                cur += ch
        pieces.append(cur)
        wrapped = []
        for pc in pieces:
            pc = pc.strip()
            neg = ""
            while pc.startswith("~"):
                neg += "~"
                pc = pc[1:].strip()
            if pc.startswith("(") and pc.endswith(")"):
                d = 0
                for i, ch in enumerate(pc):
                    d += ch == "("
                    d -= ch == ")"
                    if d == 0:
                        break
                if i == len(pc) - 1:  # fully parenthesised group: recurse into it
                    pc = _bool_syntax(pc[1:-1])
            wrapped.append(f"{neg}({pc})")
        out = wrapped[0]
        for op, pc in zip(ops, wrapped[1:]):
            out += f" {op} {pc}"
        return out

    text = _bool_syntax(text)
    if hyp is not None:
        hyp = _bool_syntax(hyp)

    names = [v.strip() for v in (variables or []) if v and v.strip()]
    found = set(re.findall(r"\b[A-Za-z_][A-Za-z_0-9]*\b", (hyp or "") + " " + text))
    found -= {"Abs", "abs", "Min", "Max", "min", "max", "True", "False"}
    for v in sorted(found):
        if v not in names:
            names.append(v)
    for v in names:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", v):
            raise ValueError(f"invalid variable name {v!r}")
    local = {v: sp.Symbol(v) for v in names}
    local.update({"abs": sp.Abs, "Abs": sp.Abs, "min": sp.Min, "Min": sp.Min, "max": sp.Max, "Max": sp.Max})

    def _rel_parse(s):
        # evaluate=False keeps relations symbolic (no premature True/False)
        return parse_expr(s, local_dict=local, evaluate=False,
                          transformations=standard_transformations)

    def term(e):
        if e.is_Symbol:
            return str(e)
        if e.is_Integer:
            n = int(e)
            return str(n) if n >= 0 else f"(- {-n})"
        if e.is_Rational:
            p, q = int(e.p), int(e.q)
            if sort == "Int":
                raise ValueError("rational constant in an Int formula (use sort real)")
            r = f"(/ {abs(p)}.0 {q}.0)"
            return r if p >= 0 else f"(- {r})"
        if e.is_Float:
            raise ValueError("floating-point constants are not exact; use rationals like 1/3")
        if isinstance(e, sp.Add):
            return "(+ " + " ".join(term(a) for a in e.args) + ")"
        if isinstance(e, sp.Mul):
            num, den = [], []
            for a in e.args:
                if isinstance(a, sp.Pow) and a.exp.is_Integer and int(a.exp) < 0:
                    den.append(term(sp.Pow(a.base, -a.exp, evaluate=False)) if int(a.exp) != -1 else term(a.base))
                else:
                    num.append(term(a))
            n = num[0] if len(num) == 1 else ("(* " + " ".join(num) + ")" if num else "1")
            if not den:
                return n
            if sort == "Int":
                raise ValueError("division in an Int formula (use sort real)")
            d = den[0] if len(den) == 1 else "(* " + " ".join(den) + ")"
            return f"(/ {n} {d})"
        if isinstance(e, sp.Pow):
            if not (e.exp.is_Integer):
                raise ValueError(f"non-integer power {e} is not supported")
            k = int(e.exp)
            if k == 0:
                return "1"
            if k < 0:
                if sort == "Int":
                    raise ValueError("division in an Int formula (use sort real)")
                return f"(/ 1 {term(sp.Pow(e.base, -k, evaluate=False))})"
            if k > 64:
                raise ValueError("exponent too large")
            b = term(e.base)
            return b if k == 1 else "(* " + " ".join([b] * k) + ")"
        if isinstance(e, sp.Abs):
            a = term(e.args[0])
            return f"(ite (>= {a} 0) {a} (- {a}))"
        if isinstance(e, (sp.Min, sp.Max)):
            args = [term(a) for a in e.args]
            op = "<=" if isinstance(e, sp.Min) else ">="
            acc = args[0]
            for a in args[1:]:
                acc = f"(ite ({op} {acc} {a}) {acc} {a})"
            return acc
        raise ValueError(f"unsupported term {e!r} ({type(e).__name__})")

    rel_ops = {sp.Eq: "=", sp.Le: "<=", sp.Lt: "<", sp.Ge: ">=", sp.Gt: ">"}

    def prop(e):
        if e is sp.true:
            return "true"
        if e is sp.false:
            return "false"
        for cls, op in rel_ops.items():
            if isinstance(e, cls):
                return f"({op} {term(e.lhs)} {term(e.rhs)})"
        if isinstance(e, sp.Ne):
            return f"(not (= {term(e.lhs)} {term(e.rhs)}))"
        if isinstance(e, sp.And):
            return "(and " + " ".join(prop(a) for a in e.args) + ")"
        if isinstance(e, sp.Or):
            return "(or " + " ".join(prop(a) for a in e.args) + ")"
        if isinstance(e, sp.Not):
            return f"(not {prop(e.args[0])})"
        if isinstance(e, sp.Implies):
            return f"(=> {prop(e.args[0])} {prop(e.args[1])})"
        raise ValueError(f"not a proposition: {e} (write a relation such as 'lhs = rhs' or 'expr >= 0')")

    goal = prop(_rel_parse(text))
    if hyp is not None:
        goal = f"(=> {prop(_rel_parse(hyp))} {goal})"
    decls = " ".join(f"(declare-const {v} {sort})" for v in names)
    return decls, goal, names


def z3_prove_formula(formula: str, variables=None, sort: str = "Real", time_limit: float = 20.0) -> dict:
    """Prove 'formula' for all values of its variables with real Z3 (via the A.M.Y venv).

    Asserts (not P): unsat -> VALID, sat -> INVALID with counterexample, else UNKNOWN.
    Never raises; translation problems come back as status 'UNSUPPORTED'.
    """
    try:
        decls, goal, names = _formula_to_smt(formula, variables, sort)
    except Exception as exc:  # translation is best-effort
        return {"status": "UNSUPPORTED", "reason": str(exc), "formula": formula}
    smt = f"{decls} (assert (not {goal}))"
    raw = _call("smt", json.dumps({"smtlib": smt, "time_limit": float(time_limit)}),
                hard_timeout=float(time_limit) + 30.0)
    out = {"formula": formula, "variables": names, "sort": "Int" if str(sort).lower().startswith("int") else "Real",
           "smtlib": smt}
    if raw.startswith("Error"):
        out.update(status="UNKNOWN", reason=raw)
        return out
    res = json.loads(raw)
    r = res.get("result")
    out["elapsed_seconds"] = res.get("elapsed_seconds")
    if r == "unsat":
        out["status"] = "VALID"
    elif r == "sat":
        out["status"] = "INVALID"
        out["counterexample"] = res.get("model", {})
    else:
        out["status"] = "UNKNOWN"
        out["reason"] = res.get("reason", "solver returned unknown")
    return out


def format_z3_result(res: dict, title: str = "Z3 SMT Verification Result") -> str:
    """Human-readable report for z3_prove_formula output (honest about UNKNOWN/UNSUPPORTED)."""
    st = res.get("status", "UNKNOWN")
    lines = [f"{title}:", f"Formula: {res.get('formula')}"]
    if res.get("variables") is not None:
        lines.append(f"Variables: {', '.join(res['variables'])} (sort {res.get('sort')}, universally quantified)")
    meaning = {
        "VALID": "VALID - Z3 proved (not P) unsatisfiable: the formula holds for all values",
        "INVALID": "INVALID - Z3 found a counterexample",
        "UNKNOWN": "UNKNOWN - Z3 could not decide (timeout/incomplete theory); nothing is proven",
        "UNSUPPORTED": "UNSUPPORTED - formula is outside the exact polynomial/relational fragment; nothing is proven",
    }
    lines.append(f"Status: {meaning.get(st, st)}")
    if st == "INVALID":
        lines.append(f"Counterexample: {res.get('counterexample')}")
    if res.get("reason"):
        lines.append(f"Reason: {res['reason']}")
    if res.get("smtlib"):
        lines.append(f"SMT-LIB2 query: {res['smtlib']}")
    if res.get("elapsed_seconds") is not None:
        lines.append(f"Solver time: {res['elapsed_seconds']} s")
    lines.append("Method: Z3 SMT (A.M.Y venv), proof by refutation of (not P)")
    return "\n".join(lines)


_WS = "Paths (cnf_path, model_path, graph_path, output_path, script_path, workspace) must lie inside a directory named 'workspace' under <repo>/output."

MATH_SOLVER_TOOLS = [
    {
        "name": "sat_solve",
        "domain": "mathematics",
        "description": ("Exact SAT solving with python-sat (CaDiCaL 1.9.5 default; kissat404, glucose4, maplechrono...). "
                        "Optional cardinality constraints (seqcounter/totalizer/... encodings), assumptions, enumeration of up "
                        "to 100 models. Every SAT model is re-checked against all clauses and cardinality constraints. "
                        "UNSAT is the solver's claim. " + _WS),
        "function": sat_solve,
        "input_format": ('JSON {"clauses": [[1,-2],[2,3]] | "cnf_path": ".../workspace/f.cnf" | "dimacs": "p cnf ...", '
                         '"cardinality": [{"lits": [1,2,3], "op": "<=", "bound": 1}], "solver": "cadical195", '
                         '"time_limit": 60, "max_models": 1, "output_path": ".../workspace/model.json"}'),
        "output_format": "JSON status SAT/UNSAT/UNKNOWN, true_vars, models_verified, elapsed_seconds",
        "evidence_grade": "real_local",
    },
    {
        "name": "cpsat_solve",
        "domain": "mathematics",
        "description": ("OR-Tools CP-SAT on a JSON model: int_vars {name: [lo, hi]}, bool_vars [names] or a count, constraints "
                        "of type linear (terms [[coef, var]], op <=,>=,==,!=, rhs), clause/at_most_one/exactly_one (lits, '~x' "
                        "negates), implication (if, then), all_different (vars); optional objective {sense, terms} and hint. "
                        "The returned solution is re-checked against every constraint. " + _WS),
        "function": cpsat_solve,
        "input_format": ('JSON {"model": {"bool_vars": ["a","b"], "constraints": [{"type": "clause", "lits": ["a","~b"]}], '
                         '"objective": {"sense": "max", "terms": [[1,"a"]]}} | "model_path": "...", "time_limit": 60}'),
        "output_format": "JSON status OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN, values, objective, best_bound, solution_verified",
        "evidence_grade": "real_local",
    },
    {
        "name": "milp_solve",
        "domain": "mathematics",
        "description": "Mixed-integer linear programming with HiGHS (scipy.optimize.milp); the solution is re-checked. " + _WS,
        "function": milp_solve,
        "input_format": ('JSON {"problem": {"c": [..], "A_ub": [[..]], "b_ub": [..], "A_eq": .., "b_eq": .., '
                         '"bounds": [[lo, hi], ..], "integrality": [1, 0, ..], "sense": "max"}, "time_limit": 60}'),
        "output_format": "JSON status, objective, x, mip_gap, solution_verified",
        "evidence_grade": "real_local",
    },
    {
        "name": "graph_analyze",
        "domain": "mathematics",
        "description": ("Exact invariants of a graph given as edges or adjacency (<= 600 vertices): ops basic (degrees, "
                        "triangles, girth, connectivity, WL hash), clique_number and independence_number (exact branch and "
                        "bound with a witness set; reported as *_lower_bound if the time limit is hit), spectrum (extreme "
                        "eigenvalues, Hoffman bound for regular graphs), chromatic_upper_bound (DSATUR). " + _WS),
        "function": graph_analyze,
        "input_format": '{"n": 5, "edges": [[0,1],[1,2]] | "adjacency": ["01..", ..] | "graph_path": "...", "ops": ["basic","clique_number","independence_number","spectrum"], "time_limit": 60}',
        "output_format": "JSON invariants with witness sets",
        "evidence_grade": "real_local",
    },
    {
        "name": "smt_solve",
        "domain": "mathematics",
        "description": ("Z3 on SMT-LIB2 text (declarations and assertions; no check-sat needed). Returns sat with a model, "
                        "unsat, or unknown with the reason. To prove P for all values, assert (not P) and expect unsat."),
        "function": smt_solve,
        "input_format": '{"smtlib": "(declare-const x Int) (assert (not (>= (* x x) 0)))", "time_limit": 30}',
        "output_format": "JSON result sat/unsat/unknown and model",
        "evidence_grade": "real_local",
    },
    {
        "name": "frontier_verify",
        "domain": "mathematics",
        "description": ("Run the host's exact witness verifier (the same code that judges frontier_candidate.json) on a "
                        "candidate, e.g. costas_array, ramsey_*_graph, ramsey_r3333_coloring, schur_s6_partition, "
                        "weak_schur_ws6_partition, vdw_w27_coloring, snake_q9_path, capset_ag83, sorting_network, cage_graph, "
                        "labs_sequence, covering_array, matmul_scheme, stabilizer_code, binary_linear_code (schema: see your "
                        "operating contract). Use it to debug a witness "
                        "before submitting it. " + _WS),
        "function": frontier_verify,
        "input_format": '{"candidate": {"candidate_type": "costas_array", "permutation": [..]}} | {"candidate_path": ".../workspace/cand.json"}',
        "output_format": "JSON valid, value, target, statement or the violated constraint",
        "evidence_grade": "real_local",
    },
    {
        "name": "solver_job_start",
        "domain": "mathematics",
        "description": ("Start a long-running background search (Python script, same safety policy as the sandbox, 1 CPU, "
                        "<= 1536 MB, up to 4 h) that keeps running between cycles while you think. Its cwd is "
                        "<workspace>/jobs/<job_id> (workspace = pathlib.Path.cwd().parents[1]); do not read os.environ. "
                        "Write checkpoints and results to files. One running job per workspace. "
                        "Libraries: ortools, pysat, z3, networkx, numpy, scipy, sympy. " + _WS),
        "function": solver_job_start,
        "input_format": '{"workspace": "<your workspace path>", "code": "<python source>" | "script_path": ".../workspace/s.py", "wall_seconds": 7200, "name": "short label"}',
        "output_format": "JSON job_id, pid, job_dir",
        "evidence_grade": "real_local",
    },
    {
        "name": "solver_job_status",
        "domain": "mathematics",
        "description": "Status of background jobs in a workspace: running/finished/died, elapsed time, exit code, stdout/stderr tails, files in the job dir.",
        "function": solver_job_status,
        "input_format": '{"workspace": "<your workspace path>", "job_id": "job_..."}  (omit job_id to list jobs)',
        "output_format": "JSON job state",
        "evidence_grade": "real_local",
    },
    {
        "name": "solver_job_cancel",
        "domain": "mathematics",
        "description": "Ask a background job to stop (terminated within a few seconds).",
        "function": solver_job_cancel,
        "input_format": '{"workspace": "<your workspace path>", "job_id": "job_..."}',
        "output_format": "JSON cancel_requested",
        "evidence_grade": "real_local",
    },
]
