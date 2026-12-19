# Research evidence, August to December 2026

Compact, checkable evidence for the work summarised in [the results page](../../docs/RESULTS.md). Raw model conversations, memory files and event chains are not included.

```bash
python3 release_evidence/research_2026/verify.py            # exact checks, standard library only, about a minute
python3 release_evidence/research_2026/verify.py --quantum  # also four enumerations (NumPy, SymPy)
```

| Folder or file | Claim | Kind |
|---|---|---|
| `covering_arrays/` | 14 covering arrays, below the sizes listed by the public ca-tools table when submitted on 2026-12-18 and 2026-12-19 | New arrays; priority beyond that table not established |
| `difference_basis/` | One 360-mark basis reaches 49109 (ratio 2.63903, a published value). Its binary lifts, a two-exchange repair of a related basis and any improving one-exchange repair are excluded | Bounded negative results |
| `unit_distance/` | 439 unit distances on 100 points, equal to the published value; no swap of up to four points inside a 572-point pool improves it | Reproduction with a local certificate |
| `combinatorial_witnesses.json` | R(3,10) >= 40, R(5,5) >= 43, R(3,3,3,3) >= 51, W(2,7) >= 3704, LABS energies 241 (N=67) and 341 (N=74), a [[14,3,4]] code | Equal to known bounds, never better |
| `quantum_codes/` | No better code in four symmetric families for [[23,1]], [[21,9]], [[14,3]] and [[23,14]] | Exhaustive inside each family only |
| `power_moduli/` | gcd of n^k - n for k = 2 to 192 | Classical fact, used for calibration |
| `ssh_audit/` | 12 exact spectral-gap certificates and a summary of 1,008 numerical evaluations | Numerical-methods audit |
| `ssh_disorder_negative/` | A preregistered diagnostic rule did worse than the simpler one in both samples | Negative result; the registration date is self-declared |
| `navier_stokes_replay/` | Kernel replay of a Lean proof **written by OpenAI** ([source](https://github.com/OpenAI/NavierStokesAndEuler), commit 8937a8f4) | Replay of other people's work; not a result of this project and not rechecked by `verify.py` |
| `agent_evaluations/` | Small measured comparisons of the agent itself | One to ten runs per arm |

The enumeration programs in `quantum_codes/` were written and run by the agent; they reproduce its counts and are not an independent implementation. The programs in `difference_basis/` and `unit_distance/` check finite certificates and do not call a solver. `CompareExportsV2.lean` adapts code of the Lean FRO (Apache-2.0) and keeps its notice. Fashion-MNIST images are not included; the replication file holds labels and predictions only.

Known external work is cited next to each result. Every comparison with a published value uses the value recorded at the time of the run.
