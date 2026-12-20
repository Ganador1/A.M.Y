"""Exact integer mass-transfer search; public witness is data, never code.

For lag k>0 a transfer i->j changes S_k by G[j,k]-G[i,k]
minus one if k=abs(i-j). At k=0 its quadratic term is +2.
The complete objective includes t=1; off-grid minima are covered by the
piecewise-linear autocorrelation of uniform step functions.
"""
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import time

import numpy as np

HERE = Path(__file__).resolve().parent


def correlations(z):
    return [sum(a*b for a,b in zip(z,z[k:])) for k in range(len(z))] + [0]


def objective(s, total, d):
    x = 1 / d
    m = x.numerator // x.denominator
    if m >= len(s)-1:
        return F(0)
    alpha = x-m
    minimum = min(F(min(s[:m+1])), (1-alpha)*s[m]+alpha*s[m+1])
    return minimum / (d*total*total)


def optimal_width(z):
    """Global optimum in d for these fixed heights, via finite rational cases."""
    s = correlations(z)
    total = sum(z)
    prefix = s[0]
    best = (F(0), F(1))
    for m in range(len(z)):
        prefix = min(prefix, s[m])
        slope = s[m+1]-s[m]
        intercept = s[m]-m*slope
        candidates = {F(m), F(m+1)}
        if slope:
            candidates.add(F(prefix-intercept, slope))
        if slope < 0:
            candidates.add(F(-intercept, 2*slope))
        for x in sorted(candidates):
            if x <= 0 or not m <= x <= m+1:
                continue
            value = x*min(F(prefix), intercept+slope*x)/(total*total)
            if value > best[0]:
                best = value, 1/x
    assert objective(s, total, best[1]) == best[0]
    return best


def certificate(z, denominator, d, provenance):
    ratio = objective(correlations(z), sum(z), d)
    return {"constant": "C6.6_min_autocorrelation", "claim": "candidate exact rational lower bound",
            "exact_ratio": str(ratio), "float_display_only": float(ratio), "n": len(z),
            "snap_denom": denominator, "d": str(d), "W": str(d*len(z)),
            "heights_over_denom": [str(F(v,denominator)) for v in z],
            "provenance": provenance,
            "functional": "autocorrelation a(t)=integral f(x)f(x+t)dx; nonnegative uniform step function"}


def best_transfer(z, d, deadline):
    n = len(z)
    x = 1/d
    m = x.numerator//x.denominator
    alpha = x-m
    p,q = alpha.numerator,alpha.denominator
    # A generous bound covers all correlation sums and scaled intermediates.
    assert 10*q*(sum(z)+2)**2 < np.iinfo(np.int64).max
    s = np.array(correlations(z)[:m+2], dtype=np.int64)
    a = np.array(z, dtype=np.int64)
    lags = np.arange(m+2)
    positions = np.arange(n)
    lo = positions[:,None]-lags
    hi = positions[:,None]+lags
    g = np.where(lo >= 0, a[np.clip(lo,0,n-1)], 0) + np.where(hi < n, a[np.clip(hi,0,n-1)], 0)
    current = min(q*int(s[:m+1].min()), (q-p)*int(s[m])+p*int(s[m+1]))
    best_score, best_move = current, None
    checked = 0
    for i in range(n):
        if not z[i]:
            continue
        if time.monotonic() > deadline:
            return None, {"complete": False, "moves_checked": checked, "discarded_partial_best_score": best_score}
        changed = s[None,:]+g-g[i]
        changed[:,0] += 2
        distance = np.abs(positions-i)
        valid = (distance > 0) & (distance <= m+1)
        changed[positions[valid],distance[valid]] -= 1
        scores = np.minimum(q*changed[:,:m+1].min(axis=1), (q-p)*changed[:,m]+p*changed[:,m+1])
        scores[i] = -1
        j = int(scores.argmax())
        score = int(scores[j])
        checked += n-1
        if score > best_score:
            best_score, best_move = score, (i,j)
    if best_move is None:
        return list(z), {"complete": True, "moves_checked": checked, "improved": False, "score": current}
    result = list(z)
    i,j = best_move
    result[i] -= 1
    result[j] += 1
    check = correlations(result)
    assert min(q*min(check[:m+1]), (q-p)*check[m]+p*check[m+1]) == best_score
    assert sum(result) == sum(z) and min(result) >= 0
    return result, {"complete": True, "moves_checked": checked, "improved": True,
                    "source_index": i, "destination_index": j, "score": best_score}


def main():
    protocol_path = HERE/"protocol.json"
    protocol = json.loads(protocol_path.read_text())
    raw = (HERE/"baseline.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == protocol["baseline_sha256"]
    baseline = json.loads(raw)
    denominator = baseline["snap_denom"]
    exact_z = [F(h)*denominator for h in baseline["heights_over_denom"]]
    assert all(z.denominator == 1 and z >= 0 for z in exact_z)
    z = [int(z) for z in exact_z]
    d = F(baseline["d"])
    reference = F(protocol["baseline_ratio"])
    assert objective(correlations(z),sum(z),d) == reference
    provenance = {"baseline_sha256": hashlib.sha256(raw).hexdigest(),
                  "baseline_url": protocol["baseline_url"],
                  "protocol_sha256": hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
                  "search_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    width_ratio, width_d = optimal_width(z)
    (HERE/"width_only_candidate.json").write_text(json.dumps(
        certificate(z,denominator,width_d,{**provenance,"phase":"fixed public heights; exact width optimization"}),indent=2)+"\n")
    print(json.dumps({"phase":"width_only","ratio":str(width_ratio),"decimal":float(width_ratio),"d":str(width_d)}),flush=True)
    started = time.monotonic()
    deadline = started+protocol["mass_transfer_time_limit_seconds"]
    trace = []
    with (HERE/"trace.jsonl").open("w") as log:
        for sweep in range(protocol["maximum_complete_sweeps"]):
            updated, detail = best_transfer(z,d,deadline)
            detail.update(sweep=sweep,elapsed_seconds=time.monotonic()-started)
            trace.append(detail)
            log.write(json.dumps(detail)+"\n")
            log.flush()
            print(json.dumps(detail),flush=True)
            if not detail["complete"]:
                break
            z = updated
            if not detail["improved"]:
                break
    final_ratio, final_d = optimal_width(z)
    (HERE/"candidate.json").write_text(json.dumps(
        certificate(z,denominator,final_d,{**provenance,"phase":"integer transfers then exact width optimization"}),indent=2)+"\n")
    summary = {"baseline_ratio":str(reference),"width_only_ratio":str(width_ratio),
               "final_ratio":str(final_ratio),"final_decimal_display":float(final_ratio),
               "strict_improvement_over_baseline":final_ratio>reference,
               "complete_sweeps":sum(t["complete"] for t in trace),
               "improving_sweeps":sum(t.get("improved",False) for t in trace),
               "moves_checked":sum(t["moves_checked"] for t in trace),
               "elapsed_seconds":time.monotonic()-started,
               "status":"candidate awaiting independent verification and current literature audit"}
    (HERE/"search_summary.json").write_text(json.dumps({"provenance":provenance,"summary":summary},indent=2)+"\n")
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    main()
