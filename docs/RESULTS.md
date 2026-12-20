# Results and reproducible examples

This page states the claims. The [catalogue](experiments/CATALOG.md) covers every campaign, [Inside a run](INSIDE_A_RUN.md) shows complete sessions, and the [glossary](GLOSSARY.md) explains the terms.

AMY combines software capabilities, empirical evaluations and mathematical certificates. These are different kinds of evidence. The examples below are included so a reader can inspect the inputs and run the checks.

## Exact minimum-autocorrelation witness

The supplied nonnegative rational step function proves **C ≥ 0.40863826** for the minimum-autocorrelation functional. Its exact ratio is

`25472093474917464906152750403804195198286625 / 62334087449348808708328853738083398757238922`.

The certificate uses 960 rational cells. The verifier checks 740 nodes/endpoints and 739 midpoints, and rejects an inflated declared ratio and an altered height. See the [mathematical note](research/AUTOCORRELATION.md) and [self-contained evidence](../release_evidence/autocorrelation/README.md).

The ratio exceeds the pinned Russell witness `2378625/5958277`. This is a comparison with that specific construction. Worldwide priority and global optimality are not established. The finite step-function reduction is known mathematics.

## Covering arrays (December 2026)

A covering array CA(N; t, k, v) has N runs and k columns with v symbols, and every t columns show every combination. The agent was asked to improve sizes listed in the [public ca-tools table](https://coveringarraytools.org). It found that arrays built from maps that are linear over the prime field do so at some sizes. That idea and follow-up searches gave 14 arrays, among them:

| Array | Table size when submitted | Found by |
|---|---|---|
| CA(112; 3, 16, 4), CA(128; 3, 32, 4) | 124 and 152 | Generalisation with Claude; the agent reached the same sizes later |
| CA(55; 3, 18, 3), also for 17 columns | 59 and 58 | The agent |
| CA(112; 3, 17, 4) | 124 | The agent |
| CA(260; 3, 128, 4), for 99 to 128 columns | 264 (our own earlier array) | Claude |

The 14 arrays were merged into the table on 2026-12-19 (pull requests [300](https://github.com/chrispbsmolen/ca-tools/pull/300) and [314](https://github.com/chrispbsmolen/ca-tools/pull/314)). Each is checked exhaustively by the table's own program and by [this package](../release_evidence/research_2026/README.md). The table changes often: another author has already improved the 64-column size with an extension of the same construction. Optimality and priority outside that table are not claimed, and three repeated runs without a hint did not find the idea again. You can read [the session that found it](../release_evidence/traces/covering_array_120_found/TIMELINE.md) and [one that did not](../release_evidence/traces/covering_array_replicate_without_idea/TIMELINE.md).

## Mathematics: matches and exclusions

None of these improves a published bound. Those marked † have certificates, witnesses or programs in the [research package](../release_evidence/research_2026/README.md).

- **Equal to known bounds †:** R(3,10) >= 40, R(5,5) >= 43, R(3,3,3,3) >= 51, W(2,7) >= 3704, low-autocorrelation sequences for N = 67 and 74, a [[14,3,4]] quantum code, 439 unit distances on 100 points and a 360-mark difference basis of ratio 2.63903.
- **Excluded within a stated family †:** repairs of that difference basis by binary lifts or by one exchange, and of a related basis by two exchanges; exchanges of up to four points in the 100-point graph; better quantum codes in four symmetric families.
- **Below the best known value:** sorting networks for 14 to 20 wires, small matrix-multiplication schemes, R(4,6), Schur and weak Schur numbers, snake-in-the-box and cap sets.
- **Shannon capacity of C7:** the agent found a construction giving at least 3.2588053. The same bound had been published months earlier by Buys, Polak and Zuiddam (arXiv:2607.29681), and Tandon (arXiv:2608.30273) has a better one. It is a rediscovery.
- **Formal proofs:** a blind attempt on five published theorems in Lean 4 proved none of them. The [Lean workspace](../formal/lean/README.md) contains textbook lemmas used as tests. OpenAI's Navier-Stokes proof was replayed with independent checkers †; it is OpenAI's result.

## Evaluation of the agent

The [tables](../release_evidence/research_2026/agent_evaluations/README.md) give the sample sizes. The useful findings: reflecting once per streak of repetition cut model calls from 78 to 54 with the same task grade; an index of earlier receipts avoided lost references (6 of 6 tasks against 4 of 6); for one model the action format decided whether it worked at all; a persistent list of failures did not help. In a ten-agent hour on the previous public commit, six sessions stopped after repeated invalid decisions. A small gain from automated architecture search was not confirmed by a fixed replication (+0.36 points, 95% interval -0.30 to +1.02).

A preregistered test of a three-part rule for disordered SSH chains failed: the simpler gap-only rule made fewer errors in both samples.

## Corrections to earlier versions

- `yang_mills_lattice_certificate` is withdrawn. It did not sample the stated action and reported a positive mass gap whatever the input.
- `p_vs_np_complexity_certificate` could call an unsatisfiable formula satisfiable when `n_vars` was declared too small.
- Two services returned invented numbers: random scores in the neural hyperparameter search and a fixed p-value of 0.05 in astronomy statistics.
- The two-qubit Grover services used a wrong diffusion step and bit order.
- Tools named after Millennium Prize Problems are finite numerical probes. None of them is evidence about those problems.

Results obtained with these tools in version 1.1.0rc1 or earlier should be recomputed.

## Native model calibration

Twenty sessions across five cloud models tested two bounded tasks: AR1 early-warning benchmarks and H2 RHF/STO-3G calculations. Four successive protocol/software batches retained 51 successful measurements, 14 quantitative closures and six sessions without a passing closure. The failed batches are part of the evaluation.

The [numerical package](../release_evidence/runtime/README.md) replays 23 AR1 measurements, checks 28 H2 certificates and retains one failed request. H2 checking uses the supplied integrals; it does not independently regenerate them. The public numerical package does not contain all raw model conversations and does not independently reproduce aggregate session-closure counts.

These small, versioned calibration studies test tool use, memory, input contracts and session closure. They are not a broad ranking of models or proof of unrestricted autonomy. [Reproduction instructions](REPRODUCIBILITY.md) cover both offline checking and a fresh bounded campaign.

## Software improvements

Persistent receipts, mission-scoped memory, stricter response parsing, bounded recovery and validated session closure are implemented and covered by the public regression suite. The source includes the tests and direct validation dependency pins. Use the check attached to the exact Git commit when assessing CI results.

## Other research areas

SSH calculations and solver diagnostics, and replays of supplied formal fluid proofs were explored during development. These are reproductions, bounded negative results or engineering diagnostics. This project does not establish a solution to a Millennium Prize Problem.

## Attribution

Ganador1 directed and reviewed the project. Codex and Claude assisted with implementation, repairs and parts of the research, as stated for each result. Native AMY sessions selected requests inside operator-defined laboratories; deterministic optimizers and checkers performed the computations. The compact certificates establish the stated mathematical or numerical claims, not the full historical chronology of invention. See [evidence scope](EVIDENCE.md).
