"""Offline checks for this package. Python 3.10+, standard library only, about one minute.

    python3 release_evidence/research_2026/verify.py            # all exact checks
    python3 release_evidence/research_2026/verify.py --quantum  # also the code enumerations (NumPy and SymPy)

Prints one line per check, "VERIFICATION PASSED" or "VERIFICATION FAILED". Nothing is written to the package.
A pass confirms the stated finite facts and the arithmetic of the tables. It says nothing about novelty,
about model identity, or about how the recorded runs behaved.
"""
import concurrent.futures as cf
import glob
import hashlib
import importlib.util
import itertools
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))


def path(*p):
    return os.path.join(HERE, *p)


def load(*p):
    with open(path(*p), encoding="utf-8") as f:
        return json.load(f)


def module(*p):
    spec = importlib.util.spec_from_file_location("_" + p[-1][:-3], path(*p))
    m = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(m)
    return m


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def manifest():
    listed = load("MANIFEST.json")["sha256"]
    present = {os.path.relpath(os.path.join(r, f), HERE).replace(os.sep, "/")
               for r, d, fs in os.walk(HERE) if "__pycache__" not in r for f in fs if f != ".DS_Store"} - {"MANIFEST.json"}
    require(present == set(listed), f"file set differs: {sorted(present ^ set(listed))[:5]}")
    for name, digest in listed.items():
        with open(path(name), "rb") as f:
            require(hashlib.sha256(f.read()).hexdigest() == digest, "hash mismatch: " + name)
    return f"{len(listed)} files"


def covering_arrays():
    n = 0
    for f in sorted(glob.glob(path("covering_arrays", "arrays", "CA_*.txt"))):
        N, t, k, v = map(int, os.path.basename(f)[3:-4].split("_"))
        with open(f) as h:
            R = [tuple(map(int, line.split())) for line in h]
        require(len(R) == N and all(len(r) == k and min(r) >= 0 and max(r) < v for r in R), "shape " + f)
        C = list(zip(*R))
        require(all(len(set(zip(*(C[i] for i in c)))) == v**t for c in itertools.combinations(range(k), t)), "not covering " + f)
        n += 1
    require(n == 14, "expected 14 arrays")
    return "14 arrays cover every t-set of columns"


def difference_basis():
    a = module("difference_basis", "verify_lift.py").verify(load("difference_basis", "lift_certificate.json"))
    require(a["verified"] is True, "lift")
    m = module("difference_basis", "verify_two_exchange.py")
    b = m.verify(m.load(path("difference_basis", "two_exchange_certificate.json")))
    require(b["verified"] is True, "two-exchange")
    m = module("difference_basis", "verify_repair.py")
    c = m.verify(m.load(path("difference_basis", "repair_certificate.json")))
    require(c["verified"] is True, "repair")
    basis = load("difference_basis", "lift_certificate.json")["basis"]
    S = {abs(x - y) for x in basis for y in basis}
    reach = next(d for d in itertools.count(1) if d not in S) - 1
    require((len(basis), reach) == (360, 49109), "basis reach")
    return "360 marks reach 49109; no binary lift, no repair by 2 exchanges, one-exchange repair leaves 178 gaps"


def unit_distance():
    point = load("unit_distance", "input.json")
    a = module("unit_distance", "verify_exchange.py").verify_certificate(load("unit_distance", "exchange_certificate.json"), point)
    b = module("unit_distance", "verify_addition.py").verify(load("unit_distance", "addition_certificate.json"), point)
    require(a["valid"] is True and b["valid"] is True, "unit distance")
    return f"439 edges on 100 points; {b['subsets_covered']} four-point additions bounded"


def power_moduli():
    for k in range(2, 193):
        g = 0
        for n in range(0, k + 1):
            g = math.gcd(g, n**k - n)
        p = 1
        for q in range(2, k + 1):
            if all(q % d for d in range(2, math.isqrt(q) + 1)) and (k - 1) % (q - 1) == 0:
                p *= q
        require(g == p, f"k={k}")
    return "gcd of n^k - n matches the classical product for k = 2..192"


def _clique(adj, size):
    def rec(cand, need):
        if need == 0:
            return True
        while bin(cand).count("1") >= need:
            low = cand & -cand
            cand ^= low
            if rec(cand & adj[low.bit_length() - 1], need - 1):
                return True
        return False
    return rec((1 << len(adj)) - 1, size)


def combinatorial_witnesses():
    W = {k: v["witness"] for k, v in load("combinatorial_witnesses.json").items()}
    for name, n, s, t in (("R_3_10", 39, 3, 10), ("R_5_5", 42, 5, 5)):
        adj = [0] * n
        for u, v in W[name]["edges"]:
            require(u != v, "loop")
            adj[u] |= 1 << v
            adj[v] |= 1 << u
        other = [((1 << n) - 1) & ~a & ~(1 << i) for i, a in enumerate(adj)]
        require(W[name]["n"] == n and not _clique(adj, s) and not _clique(other, t), name)
    c = W["R_3_3_3_3"]["coloring"]
    require(len(c) == 50 and all(c[i][j] == c[j][i] and c[i][j] in "0123" for i in range(50) for j in range(i)), "colouring")
    require(not any(c[i][j] == c[i][k] == c[j][k] for i, j, k in itertools.combinations(range(50), 3)), "triangle")
    x = W["W_2_7"]["colors"]
    require(len(x) == 3703 and set(x) <= set("01"), "W(2,7) format")
    require(not any(len(set(x[a:a + 6 * d + 1:d])) == 1 for d in range(1, 618) for a in range(3703 - 6 * d)), "W(2,7)")
    for name, n, e in (("LABS_67", 67, 241), ("LABS_74", 74, 341)):
        s = [1 if q == "+" else -1 for q in W[name]["sequence"]]
        require(len(s) == n and sum(sum(s[i] * s[i + k] for i in range(n - k)) ** 2 for k in range(1, n)) == e, name)
    n, G = 14, []
    for g in W["QECC_14_3"]["stabilizers"]:
        G.append((sum(1 << i for i, q in enumerate(g) if q in "XY"), sum(1 << i for i, q in enumerate(g) if q in "ZY")))
    anti = lambda a, b: (bin(a[0] & b[1]).count("1") + bin(a[1] & b[0]).count("1")) & 1
    S = {0}
    for g in G:
        S |= {q ^ (g[0] | g[1] << n) for q in S}
    require(len(S) == 2**11 and not any(anti(a, b) for a in G for b in G), "stabilizer group")
    for w in (1, 2, 3):
        for pos in itertools.combinations(range(n), w):
            for kind in itertools.product((1, 2, 3), repeat=w):
                e = (sum((q & 1) << i for q, i in zip(kind, pos)), sum((q >> 1) << i for q, i in zip(kind, pos)))
                require((e[0] | e[1] << n) in S or any(anti(e, g) for g in G), "logical operator of weight < 4")
    return "R(3,10)>=40, R(5,5)>=43, R(3,3,3,3)>=51, W(2,7)>=3704, LABS 67 and 74, [[14,3,4]]"


def ssh_audit():
    out = subprocess.run([sys.executable, "-I", "-B", path("ssh_audit", "verify_certificates.py")], capture_output=True, text=True, timeout=600)
    require(out.returncode == 0, out.stderr[-300:])
    return "12 exact gap certificates; corrupted copies rejected"


def ssh_disorder():
    p = load("ssh_disorder_negative", "pooled_results.json")
    for part in ("primary", "replication"):
        r = p[part]
        b, c = r["gap_wrong_joint_right"], r["gap_right_joint_wrong"]
        pv = min(1.0, 2 * sum(math.comb(b + c, i) for i in range(min(b, c) + 1)) / 2 ** (b + c))
        require(math.isclose(pv, r["mcnemar_pvalue"], rel_tol=1e-6), "McNemar " + part)
        require(math.isclose((b - c) / r["total"], r["error_gap_minus_error_joint"], rel_tol=1e-6), "difference " + part)
    with open(path("ssh_disorder_negative", "preregistration.json"), "rb") as f, open(path("ssh_disorder_negative", "preregistration.sha256")) as g:
        require(hashlib.sha256(f.read()).hexdigest() == g.read().split()[0], "preregistration hash")
    return "preregistered hypothesis failed in both samples (p-values recomputed)"


def evaluations():
    T = load("agent_evaluations", "tables.json")
    total = lambda rows, key: sum(int(float(r[key])) for r in rows)
    G = {a: [r for r in T["reflection_guard"] if r["arm"] == a] for a in ("legacy", "fixed")}
    require([(len(G[a]), total(G[a], "cycles"), total(G[a], "calls"), total(G[a], "reflections"), total(G[a], "output_tokens")) for a in G]
            == [(2, 48, 78, 30, 108488), (2, 48, 54, 6, 75100)], "reflection guard")
    require([r["reflection_accepted"] for r in sorted(T["reflection_budget"], key=lambda r: r["budget"])] == [[False], [False], [True], [True]], "budget")
    closed = lambda rows: sum(str(r["completed"]) == "True" for r in rows)
    sub = lambda t, **kw: [r for r in T[t] if all(r[k] == v for k, v in kw.items())]
    require([(closed(sub("action_interface", model=m, interface="tool_calls")), closed(sub("action_interface", model=m, interface="compact_json")))
             for m in ("glm-5.2", "glm-5.3", "nemotron-3-nano:30b")] == [(2, 2), (2, 0), (1, 0)], "interface")
    require([closed(sub("failure_memory", feedback=a)) for a in ("baseline", "persistent")] == [4, 4], "failure memory")
    require([sum(r["task_solved"] for r in sub("receipt_index", memory_profile=a)) for a in ("index_visible", "recent_only")] == [6, 4], "receipt index")
    H = T["ten_agent_hour"]
    require([total(H, k) for k in ("cycles", "calls", "scientific_attempts", "verified_results", "tool_errors", "incomplete_responses")]
            == [1361, 1537, 749, 627, 122, 90], "ten-agent hour")
    P = T["architecture_portfolio"]["sessions"]
    require(len(P) == 9 and sum(r["selected_test"] > r["cnn_test"] for r in P) == 2, "portfolio")
    M = load("agent_evaluations", "ml_replication.json")
    acc = {}
    for r in M["replicates"]:
        lab = M["labels"][r["split"]]
        require(len(lab) == len(r["predicted"]) == 2000, "replication length")
        acc[r["split"], r["seed"], r["model"]] = sum(a == b for a, b in zip(lab, r["predicted"])) / 20
    d = [acc[s, k, "adaptive-07"] - acc[s, k, "baseline-cnn"] for s, k, m in acc if m == "baseline-cnn"]
    mean, half = statistics.mean(d), 2.2621571628 * statistics.stdev(d) / math.sqrt(len(d))
    require(len(d) == 10 and math.isclose(mean, 0.36, abs_tol=1e-9) and mean - half < 0 < mean + half, "replication")
    answers = {r["id"]: r for r in load("agent_evaluations", "population_answers.json")}
    for c in load("agent_evaluations", "population_cases.json")["cases"]:
        q = c["parameters"]
        a, b, w = Fraction(q["wAA"]), Fraction(q["wAa"]), Fraction(q["waa"])
        p = p0 = Fraction(q["p0"])
        for _ in range(q["generations"]):
            p = (p * p * a + p * (1 - p) * b) / (p * p * a + 2 * p * (1 - p) * b + (1 - p) ** 2 * w)
        r = answers[c["id"]]
        require(p - p0 == Fraction(r["exact_delta"]) and r["direction"] == ("equal" if p == p0 else "increase" if p > p0 else "decrease"), c["id"])
    return f"table totals recomputed; ML replication {mean:+.2f} pp, 95% interval [{mean - half:+.2f}, {mean + half:+.2f}]"


def quantum():
    expected = load("quantum_codes", "expected.json")

    def run(name):
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run([sys.executable, "-B", path("quantum_codes", name)], cwd=tmp, capture_output=True, text=True, timeout=1200)
        require(out.returncode == 0, name + ": " + out.stderr[-300:])
        for text in expected[name]:
            require(text in out.stdout, f"{name}: missing {text!r}")
    with cf.ThreadPoolExecutor(2) as ex:
        list(ex.map(run, expected))
    return f"{len(expected)} enumerations gave the recorded counts"


if __name__ == "__main__":
    checks = [manifest, covering_arrays, difference_basis, unit_distance, power_moduli, combinatorial_witnesses, ssh_audit, ssh_disorder, evaluations]
    if "--quantum" in sys.argv[1:]:
        checks.append(quantum)
    failed = 0
    for check in checks:
        try:
            print("PASS", check.__name__, "-", check(), flush=True)
        except Exception as e:
            failed += 1
            print("FAIL", check.__name__, "-", type(e).__name__, e, flush=True)
    print("VERIFICATION FAILED" if failed else "VERIFICATION PASSED")
    sys.exit(bool(failed))
