"""Bounded floating-point proposal search; acceptance requires an exact witness.

Sequential LP with a trust region proposes simultaneous height changes. All
grid lags AND t=1 enter every objective. Refinement repeats each height and
divides its cell width, preserving the initial function exactly.
"""
import argparse
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.optimize import linprog
from experiments.wire_ablation_v2_native_20260910.warm_solver import Solver

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'experiments/autocorrelation_exact_20260906'))
from search import certificate, optimal_width
from verifier import verify_document, encode


def values_jac(y, width):
    n = len(y)
    x = 1 / width
    m = int(np.floor(x))
    if not 0 <= m < n - 1:
        raise ValueError('Search requires support extending beyond t=1 plus one cell')
    alpha = x - m
    pos = np.arange(n)[None, :]
    k = np.arange(m + 2)[:, None]
    lo, hi = pos - k, pos + k
    jac = (np.where(lo >= 0, y[np.clip(lo, 0, n-1)], 0)
           + np.where(hi < n, y[np.clip(hi, 0, n-1)], 0)) * x / n**2
    vals = np.correlate(y, y, 'full')[n-1:n+m+1] * x / n**2
    return (np.r_[vals[:m+1], (1-alpha)*vals[m] + alpha*vals[m+1]],
            np.vstack([jac[:m+1], (1-alpha)*jac[m] + alpha*jac[m+1]]))


def run(source, output, factor=1, seconds=90, iterations=120, mode='all'):
    if mode not in ('all','pair_split','warm_all','ipm_all'): raise ValueError('unknown direction family')
    output.mkdir(parents=True, exist_ok=False)
    raw = source.read_bytes()
    initial = json.loads(raw)
    initial_check = verify_document(initial)
    y = np.repeat([float(F(h)) for h in initial['heights_over_denom']], factor)
    y *= len(y) / y.sum()
    width = F(initial['d']) / factor
    n = len(y)
    if n > 1920:
        raise ValueError('Declared maximum search dimension is 1920')
    protocol = {'actor': 'AMY-selected request; fixed Codex selectable LP algorithm and exact verifier',
                'source': str(source.resolve()), 'source_sha256': hashlib.sha256(raw).hexdigest(),
                'producer_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'factor': factor, 'n': n, 'seconds': seconds, 'iterations': iterations, 'mode':mode,
                'width': str(width), 'initial_ratio': str(initial_check['exact_ratio']),
                'method': 'trust-region simultaneous height LP; exact rational width optimization after search',
                'scope': 'feasible lower bound only; no optimality or novelty proof', 'cloud_calls': 0}
    (output/'protocol.json').write_text(json.dumps(protocol, indent=2)+'\n')
    start = time.monotonic()
    best = y.copy()
    score = float(values_jac(y, float(width))[0].min())
    best_score = score
    radius = 0.2
    trace = []
    warm=Solver(method='ipm' if mode=='ipm_all' else 'simplex') if mode in ('warm_all','ipm_all') else None
    for iteration in range(iterations):
        remaining = seconds - (time.monotonic() - start)
        if remaining <= 0:
            break
        vals, jac = values_jac(y, float(width))
        if mode=='pair_split':
            # Each variable adds to cell 2j and subtracts from 2j+1. Mass is
            # preserved exactly algebraically. Zero-mass pairs cannot move.
            if n%2: raise ValueError('pair_split requires an even number of cells')
            active=np.flatnonzero(y[0::2]+y[1::2]>0)
            reduced=jac[:,2*active]-jac[:,2*active+1]
            bounds=list(zip(np.maximum(-radius,-y[2*active]),np.minimum(radius,y[2*active+1])))+[(0,1)]
            eq=None;rhs=None;nv=len(active)
        else:
            reduced=jac;nv=n
            bounds=list(zip(np.maximum(-radius,-y),np.full(n,radius)))+[(0,1)]
            eq=np.r_[np.ones(n),0.][None,:];rhs=[0.]
        warm_info=None
        if warm is not None:
            result,warm_info=warm.solve(reduced,vals,bounds,remaining)
        else:
            result = linprog(np.r_[np.zeros(nv), -1.],
                         A_ub=np.column_stack([-reduced, np.ones(len(vals))]), b_ub=vals,
                         A_eq=eq,b_eq=rhs,bounds=bounds,
                         method='highs', options={'time_limit': min(30., remaining),'threads':1})
        row = {'iteration': iteration, 'lp_status': int(result.status), 'radius': radius,
               'mode':mode,'free_variables':nv,'warm_solver':warm_info}
        accepted = False
        if result.success:
            if mode=='pair_split':
                proposal=np.zeros(n)
                proposal[2*active]=result.x[:nv]
                proposal[2*active+1]=-result.x[:nv]
            else: proposal = result.x[:n]
            row['linear_prediction'] = float(result.x[-1])
            for step in (1., .5, .25, .125, .0625):
                trial = np.maximum(y + step*proposal, 0.)
                trial *= n / trial.sum()
                trial_score = float(values_jac(trial, float(width))[0].min())
                if trial_score > score + 1e-12:
                    y, score, accepted = trial, trial_score, True
                    row['step'] = step
                    if score > best_score:
                        best, best_score = y.copy(), score
                    radius = min(1., radius*1.2) if step == 1 else radius*.7
                    break
        if not accepted:
            radius *= .5
        row.update(accepted=accepted, score_float_only=score, elapsed=time.monotonic()-start)
        trace.append(row)
        with (output/'trace.jsonl').open('a') as f:
            f.write(json.dumps(row)+'\n')
        if iteration % 10 == 0:
            print(json.dumps(row), flush=True)
        if radius < 1e-7:
            break
    denominator = 10**9
    z = [int(round(float(h)*denominator)) for h in best]
    ratio, exact_width = optimal_width(z)
    candidate = certificate(z, denominator, exact_width, protocol)
    (output/'candidate.json').write_text(json.dumps(candidate, indent=2)+'\n')
    verified = verify_document(candidate)
    (output/'verification.json').write_text(json.dumps(encode(verified), indent=2)+'\n')
    summary = {'verified': True, 'exact_ratio': str(ratio), 'decimal_display_only': float(ratio),
               'strict_improvement': ratio > initial_check['exact_ratio'],
               'exact_gain': str(ratio-initial_check['exact_ratio']),
               'iterations': len(trace), 'elapsed_seconds': time.monotonic()-start,
               'candidate_sha256': hashlib.sha256((output/'candidate.json').read_bytes()).hexdigest(),
               'actor': protocol['actor'], 'n': n, 'global_optimum': False, 'novelty_established': False}
    (output/'result.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(summary), flush=True)
    return summary


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--factor', type=int, choices=[1, 2, 4], default=1)
    p.add_argument('--seconds', type=int, default=90)
    p.add_argument('--iterations', type=int, default=120)
    a = p.parse_args()
    run(a.source, a.output, a.factor, a.seconds, a.iterations)
