"""Time-bounded SAT solving for sandbox experiments and background jobs.

In the installed python-sat, CaDiCaL (cadical153/195), Kissat (kissat404) and Lingeling ignore
``interrupt()``: the usual ``threading.Timer(T, s.interrupt)`` + ``solve_limited`` pattern never
fires and the script runs until the sandbox kills it, losing all output. ``solve`` below runs the
solver in a forked child process and kills it at the deadline, so every solver honours the limit.

    from core.sandbox_sat import solve
    status, model = solve(clauses, solver="cadical195", time_limit=120)
    # status in {"SAT", "UNSAT", "UNKNOWN"}; model is a list of signed literals or None
"""
from __future__ import annotations

import json
import os
import select
import signal
import time

INTERRUPT_OK = {"glucose3", "glucose4", "glucose42", "minisat22", "minisatgh", "maplechrono", "maplecm",
                "maplesat", "mergesat3", "cadical103"}


def solve(clauses, solver: str = "cadical195", time_limit: float = 60.0, assumptions=None,
          num_vars: int | None = None):
    """Return (status, model). The solver runs in a child process killed after ``time_limit`` s."""
    from pysat.solvers import Solver

    clauses = [list(map(int, c)) for c in clauses]
    assumptions = list(assumptions or [])
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:  # child: solve and report one JSON line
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
        out = os.fdopen(w, "w")
        try:
            with Solver(name=solver, bootstrap_with=clauses) as s:
                res = s.solve(assumptions=assumptions)
                out.write(json.dumps({"res": res, "model": s.get_model() if res else None}))
        except BaseException as exc:  # report, never look like "too hard"
            out.write(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
        finally:
            try:
                out.close()
            finally:
                os._exit(0)
    os.close(w)
    deadline = time.time() + float(time_limit)
    buf = b""
    eof = False
    status, model = "UNKNOWN", None
    try:
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                break
            ready, _, _ = select.select([r], [], [], min(remaining, 1.0))
            if not ready:
                continue
            chunk = os.read(r, 1 << 20)
            if not chunk:
                eof = True
                break
            buf += chunk
        if eof and buf:
            msg = json.loads(buf)
            if "error" in msg:
                raise RuntimeError(f"solver child failed: {msg['error']}")
            if msg["res"] is True:
                status, model = "SAT", msg["model"]
            elif msg["res"] is False:
                status = "UNSAT"
    finally:
        os.close(r)
        if status == "UNKNOWN":
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        try:
            os.waitpid(pid, 0)
        except OSError:
            pass
    if model is not None and num_vars:
        model = [lit for lit in model if abs(lit) <= num_vars]
    return status, model
