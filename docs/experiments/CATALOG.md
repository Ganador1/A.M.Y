# Catalogue of experiments, July to December 2026

Every campaign group recorded in the project's working archive, including failures, abandoned runs and claims that were withdrawn. The archive itself (about 590,000 files of raw sessions, memory and logs) is not distributed. Each entry says what was asked, what came out, how it was checked again and what can be inspected here.

**How to read an entry.** *Outcome* is the recorded result. *Recheck* is what a review in December 2026 recomputed or only read; that review was carried out by Claude agents, who write in the first person, and part of it was repeated afterwards. "Not re-checked" means exactly that. *Open it* links the public evidence; entries without a link are summaries only, because their records hold private paths, raw model output or third-party files.

Use the [glossary](../GLOSSARY.md) for terms and [Inside a run](../INSIDE_A_RUN.md) to follow complete sessions step by step.

| Kind | Entries |
|---|---:|
| Evaluation of the agent or its tools | 30 |
| Negative or bounded result | 20 |
| Reproduction | 10 |
| Superseded | 6 |
| New result, priority not established | 3 |
| Withdrawn or unsupported | 2 |
| **Total** | **71** |

## Mathematics: optimisation, geometry and number theory

### Autocorrelation: best local witness (0.40863826)

*New result, priority not established · 2026-09-11 (witness); published 2026-09-23*

**Question.** Lower bound for the minimum-autocorrelation functional from a nonnegative rational step function, checked with exact arithmetic.

**Outcome.** C >= 25472093474917464906152750403804195198286625/62334087449348808708328853738083398757238922 = 0.40863826707..., 960 cells. This is the best local witness, and the public one is exactly the same fraction. Later runs (auto_m0016 to m0018 and parallel_frontiers cells 01 and 02) tie it and never exceed it.

**Recheck.** Ran the public copy of verify.py: passed=true, 740 nodes, 739 midpoints, 2 negative controls rejected. Compared the declared exact_ratio of 128 local candidate.json files as Fractions: none above the public value, 23 equal. I did not recompute the other 127 ratios from their heights.

**Reading.** It improves on the pinned Russell witness 2378625/5958277. Worldwide priority is not established, and a note in one session that called it a world record was wrong.

**Open it.** [package](../../release_evidence/autocorrelation/README.md)

### Autocorrelation: campaign history from 0.40197 to 0.40863 (nine experiment folders, three rotation sessions)

*Superseded · 2026-09-06 to 2026-09-11*

**Question.** Successive LP-based refinements of the step function, some run directly by Codex and some with AMY choosing seed, refinement factor and mode.

**Outcome.** Best value per stage: exact_0906 0.4019719504; refine 0.4082998043; ranked (GLM 5.3 Flash) 0.4083283117; cuts 0.4083284699; warm probe 0.4083985951; warm native 0.4084592668; resilient (10 models x 2 planned cells, 42 candidates) 0.4085405399; rotation sessions 0.4086382005, 0.4086382195, 0.4086382671. Failures: 1920-cell LPs hit their time limits with no gain; the pair_split mode gave no gain; session 65 closed by naming the wrong best result.

**Recheck.** Read the exact ratios from the candidate files and took the maxima. Did not re-run the older portable replays, because every one of these witnesses is weaker than the public one.

**Reading.** A short progression table is useful as development history. Every witness here is dominated by the public one. Rotation session 143854 is also recorded with integrity_verified=false ('instrumented execution incomplete').

**Open it.** [code](../../experiments/autocorrelation_exact_20260906)

### Difference basis: binary lifts of the 360-mark basis are impossible (46-step certificate)

*Negative or bounded result · 2026-08-13 (MILP), 2026-09-08 (certificate)*

**Question.** Can any choice of shifts 0 or 8011 applied to the 360 marks cover every difference 1..49110? Finite implication certificate checked with integers.

**Outcome.** No. All 2^360 binary lifts are excluded by 46 forced steps ending in a contradiction at difference 48928. The basis itself covers 1..49109 and first misses 49110 (ratio 360^2/49109 = 2.6390274695). An earlier HiGHS MILP had already reported infeasibility, without a certificate.

**Recheck.** Ran verify.py on an extracted copy: verified=true, 46 forced steps, contradiction 48928. Separately recomputed that the first missing difference is 49110 and the ratio is 2.639027469506608.

**Reading.** Small, exact and checkable in under a second. It is a bounded exclusion for one explicit basis; it does not improve the known bound, and literature novelty was not checked.

**Open it.** [certificate](../../release_evidence/research_2026/difference_basis)

### Difference basis: no repair with one or two exchanges (zero_lift seed)

*Negative or bounded result · 2026-09-09*

**Question.** Can replacing at most two marks, with arbitrary integer additions, repair all 14 gaps of the zero_lift basis up to 49110? Exact case certificate.

**Outcome.** No. 1440 cases are covered by 4933 witnesses (reduced from 122530). AMY sessions 57 and 58 then regenerated certificates through a fixed tool: 5 certificates, 3 distinct, also for targets 48450 and 48713. Predictions matched 7 and were refuted 5.

**Recheck.** Ran the verifier on a copy: verified=true, 1440 removal cases, 4933 witnesses. Ran the replay of sessions 57/58 from an extracted copy: passed=true, 5 certificates regenerated, no model calls.

**Reading.** Compact exact exclusion for one explicit basis. It says nothing about three or more exchanges, partial improvements or other bases.

**Open it.** [certificate](../../release_evidence/research_2026/difference_basis)

### Difference basis: exact cost of repairing 49110 with one exchange (178 gaps)

*Negative or bounded result · 2026-09-09*

**Question.** Minimum number of missing differences in 1..49110 among all one-mark exchanges of the 360-mark basis that do represent 49110.

**Outcome.** Exactly 178, attained by removing 6967 and adding -41099. 720 possible additions x 360 removals, 258480 admissible cases. The unmodified basis has only one gap, so this is not an improvement.

**Recheck.** Ran it on a copy: verified=true, minimum 178, 258480 cases, about 5 s.

**Reading.** Exact conditional local optimum that a reader can replay.

**Open it.** [certificate](../../release_evidence/research_2026/difference_basis)

### Difference basis: one-exchange local barrier and the native sessions 61-64

*Negative or bounded result · 2026-09-09*

**Question.** Can one exchange reduce the 14 gaps of zero_lift? Fourteen conditional optima combined in a case split; AMY sessions reproduced the individual queries.

**Outcome.** No. Any one-mark exchange that covers one of the 14 gaps leaves at least 178; removing 8011 and adding -40055 attains 178. Sessions 61/62 made 11 certificates (8 distinct) with 5 refuted hypotheses. Sessions 63/64 made 21 certificates over 9 questions. Session 64 (GLM 5.3 Flash) repeated three queries and its closure was rejected. Prose errors by both models in 61/62 are recorded.

**Recheck.** Ran the sealed barrier replay: passed. From only construct.py, verify_optimum.py, verify_family.py and the basis in difference_coordinated_20260909/certificate-02.json, I rebuilt all 14 certificates: identical to the stored ones, and verify_family returned verified=true (67 s). Replays of sessions 61/62 and 63/64 passed, with session 64's closure still correctly reported as rejected.

**Reading.** Exact local optimum for one basis, replayable from small code. A short driver script is needed to loop over the 14 gaps; none exists in the repository. The imports need the experiments/ package layout kept.

### Difference basis: August searches (Singer affine sweep, MILP, column lifts, Benders)

*Reproduction · 2026-08-13 to 2026-08-14*

**Question.** Search for a difference basis beating ratio 2.6390274695, over affine images of Singer sets for prime q from 47 to 199 and several repair heuristics around q=89.

**Outcome.** No improvement. 32 values of q swept: the best is q=89, 360 marks, reach 49109, equal to the incumbent; the next best is q=53 at 2.6409. 2,559,195 column-lift evaluations cover only subsets of size 1-4 of the 89 nonzero columns. HiGHS reported infeasible for the column-lift, mark-lift and two repair-pool models, and for all ten zero-lift gap-repair models. Benders ended after 22 and 34 of 80 rounds without improvement.

**Recheck.** Recomputed the reach and ratio of the q=89 basis from its marks. The ratios for the other q come from the stored reach values. Did not re-run the sweep or the solvers; HiGHS infeasibility has no certificate except where the lift certificate above covers it.

**Reading.** The sweep table is a compact bounded negative result and the amendment keeps the claims honest.

**Open it.** [sweep](../../release_evidence/research_2026/difference_basis/singer_affine_sweep.json) · [search code](../../scripts/diagnostics/search_singer_difference_bases.py)

### Difference basis: native frontier sessions 55-56

*Negative or bounded result · 2026-09-08*

**Question.** Two autonomous AMY sessions (DeepSeek V4 Pro, GLM 5.3) used a bounded local search to look for a better basis.

**Outcome.** 2110 evaluations, 2101 distinct candidates, none better. Best in search 199 gaps, best explicit change 178, against 14 in the seed. Seven of ten predicted thresholds refuted.

**Recheck.** Ran the replay from an extracted copy: passed=true, sessions 55 and 56, 10 valid measurements, 1440 one-exchange fixture cases.

### LLM campaigns on difference bases

*Negative or bounded result · 2026-08-12 to 2026-08-14*

**Question.** Models proposed bases as text or as small programs, scored by an exact checker.

**Outcome.** No improvement. Blind campaign: 21 candidates in 7 generations, no valid explicit basis parsed. The LLM arm with the incumbent in scope: 36 candidates in 12 generations, best equal to the known 360/49109. discovery-v2: strict_improvement=false, best is the supplied seed at 2.639027. The four executable trials ended with the trivial seed [0,1,4,6].

**Recheck.** Read the final summaries only. Did not re-run the campaigns.

**Reading.** Useful honest negative: the models did not beat or blindly rediscover the known basis.

### Unit distance, n=100: 439 edges and a four-exchange local-optimality certificate

*Reproduction · 2026-09-06 to 2026-09-10*

**Question.** Find 100 planar points with 440 unit distances; then prove how far the 439-edge witness is from improvement inside a fixed pool of 572 points.

**Outcome.** 439 edges, equal to the published value of Engel et al. (arXiv 2406.15317, as recorded in baseline_update.json); 440 not found. Exact certificate: no swap of up to four points within the 572-point pool improves 439 (four removals lose at least 21 edges, four additions gain at most 21; 2,041,843,090 quartets covered by 2710 proof nodes). Seven MILP runs (three at 60 s, four at about 90 s) hit the time limit without a solution, which proves nothing. The first cut_milp version was never launched.

**Recheck.** On copies: the exchange verifier returned valid (439 edges, minimum losses 6/12/17/21); the addition verifier returned valid (threshold 21, all quartets covered); the inputs are identical. The sealed package verify.py returned four_exchange_local_optimum_verified=true. The target100 verifier confirmed 439 and, for n=64, 250. Solvers not re-run. I did not test whether the 439 graph is isomorphic to the published one.

**Reading.** The 439 count is a reproduction of a known bound; the added content is a small exact local certificate limited to one witness and one pool. Not a global upper bound.

**Open it.** [certificate](../../release_evidence/research_2026/unit_distance)

### Unit distance: early lattice searches and external baseline comparison (n=64, 100, 144)

*Superseded · 2026-08-11 to 2026-09-06*

**Question.** Exact constructions of planar sets with many unit distances, then comparison with published finite values.

**Outcome.** Edges for n=64/100/144. August lattice search: 196/333/509. frontier_extension lattice: 196/336/510. frontier_extension disk: 240/412/638. All are below the comparators recorded later: 252/439 published, and 666 for n=144 from a product of published factors. The external experiment verified 19 certificates including the 657-edge product for n=144, also below 666; its protocol lists n=100 best 436 and n=64 best 250 as the seeds of the next run.

**Recheck.** On copies: verify_certificates.py returned verified=true for its six certificates; the external verify.py returned 19 valid and 38 negative controls rejected. The August result was not re-run.

**Reading.** All values are below known ones. The August FINDINGS.md compares only with square grids, so its 'improved' wording would mislead without the later baseline.

### Unit distance: blind replication of the OpenAI result, hint ladder and peer review

*Negative or bounded result · 2026-08-12 onward*

**Question.** Can AMY rediscover the published disproof of the Erdos unit-distance conjecture, blind or with increasing hints? Scored by a marker-based evaluator, not a proof checker.

**Outcome.** No exact replication at any of the four compared levels. Corrected best scores: blind 0.1296 (24 candidates, 8 generations), hint 1 0.300, hint 2 0.255, hint 3 0.1016. Later hint-3 campaigns scored 0.054 to 0.189, with one outlier at 0.398 (gemma4 probe, one generation, 3 candidates). A source-aware LLM review called the published proof supported, which is advisory only.

**Recheck.** Read the scores from the comparison file and the final summaries. Scores not recomputed; the gemma4 outlier was not investigated.

**Reading.** A clear failed replication is informative.

### Unit distance: native AMY campaign on graphs

*Evaluation of the agent or its tools · 2026-09-10*

**Question.** Four sessions (Qwen3.5 397B and DeepSeek V4 Flash, two replicates each) working on the graph task.

**Outcome.** All four cells exited with code 0, with 115 to 160 s elapsed. The supervisor file itself says completion is not scientific success, and I found no report of a 440-edge result.

**Recheck.** Read the supervisor summary only; the per-cell evidence was not opened.

**Reading.** No report and no mathematical outcome to cite.

**Open it.** [code](../../experiments/unit_distance_native_20260910)

### Vertex cover proofs with VIPR: 12 native sessions

*Evaluation of the agent or its tools · 2026-09-10*

**Question.** Can AMY choose small graphs and one-edge changes, obtain exact optimality proofs from a fixed tool, and close a comparison? Two tool-schema versions, three models.

**Outcome.** v1: 0 of 6 sessions closed and 0 experiments; the tool used a root-level oneOf schema. v2, with an explicit object schema and clearer text: 14 exact optima, 4 of 6 closures (GLM-5.2 2/2, DeepSeek V4 Flash 2/2, Nemotron 3 Nano 0/2). 12 of 14 predictions correct. The 14 measurements are 12 distinct graphs.

**Recheck.** Ran the portable verify.py on an extracted copy: inventory valid, 12 native chains, 1 control chain, 14 input-bound exact optima. It does not re-run the external VIPR checker, and neither did I.

**Reading.** Good tool-interface lesson with its failures kept. Not new mathematics. The schema and the instructions changed together, so the cause is not isolated.

**Open it.** [code](../../experiments/vertex_cover_vipr_v2_20260910)

### No five on a sphere: AlphaEvolve probe, n=13

*Negative or bounded result · 2026-08-15 (campaign), 2026-09-11 to 2026-09-12*

**Question.** LLM swarm tries to add points to a set in a 13x13x13 grid with no five points coplanar or cospherical; a separate single-model campaign targeted 37 points.

**Outcome.** No gain. The leaderboard stays at 33 points for n=12 and n=13, and both sets are the DeepMind baseline. A short run made 95 calls with zero improvements. The overnight status file reads 4790 calls over 8.7 hours with the incumbent still 33, and it stopped at status RUNNING (530 of 1000 cycles per agent). The campaign's claim of 37 points remained 'proposed'.

**Recheck.** Ran the independent exhaustive Bareiss checker on both 33-point sets: valid, 237336 quintets each. The 36-point n=13 set named in the public problem file (SHA-256 333d36ec...) was not found in the places I searched, so that claim is unverified here.

**Reading.** The best sets are third-party baselines. The public file benchmarks/math_discovery/no_five_sphere_c13_ge37_recovery.md states that an exact-valid 36-point witness exists, without supplying it; that should be backed up or softened.

### No five on a sphere: cached exact oracle and repair comparison

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** Does precomputing integer cofactors speed up exact checks for adding one point, without changing any answer?

**Outcome.** Static queries: 927 of 927 agree with the old evaluator and an independent Bareiss check, 5.45x, 5.96x and 5.86x faster including preparation. Full repair loop: only 1.81x, 1.40x and 1.65x, with identical traces, ending at 29, 30 and 29 points.

**Recheck.** Used verify.py on the two 33-point sets above. Timings not re-measured; the README says another run was using the CPU at the time.

**Reading.** Small, clear and honest about the gap between query speed and whole-loop speed. The benchmark script is left out because it imports other experiment modules.

**Open it.** [code](../../experiments/no5_cached_oracle_20260912)

### Universal power moduli: gcd of n^k - n

*Reproduction · 2026-08-12 (campaigns), 2026-09-06 (certificate)*

**Question.** Find the largest M(k) dividing n^k - n for every integer n; LLM campaigns plus a finite exact certificate.

**Outcome.** M(k) is the product of primes p with p-1 dividing k-1, a classical fact. Certified for each k from 2 to 192, for all integers n. The first overnight run was paused after 38 of 144 rounds and the capsule version after 67 of 144 (402 jobs, 0 failed).

**Recheck.** Ran it on a copy: 191 rows all match, and the output is byte-identical to the stored JSON. My own gcd check agrees for k = 2 to 300.

**Reading.** Known mathematics, useful as a calibration example with a tiny certificate. Not a theorem for arbitrary k.

**Open it.** [program](../../release_evidence/research_2026/power_moduli/fixed_divisor_certificate.py)

### Mathematical calibration matrix v2 and real pilots

*Evaluation of the agent or its tools · 2026-08-12*

**Question.** Five sealed cases test whether the pipeline refutes false claims, proves a true one, refuses an undefined one and survives a solver timeout.

**Outcome.** 5 of 5 passed: n^5=n mod 60 refuted at n=2; mod 30 proved by exact residues, Z3 and Lean; undefined T(n) left inconclusive; x^2>=x refuted at x=1/2; the 1 ms Z3 timeout kept as UNKNOWN. The first timeout run exposed a parser defect, later fixed.

**Recheck.** Read the reports. Did not re-run Z3, Lean or the models.

**Reading.** Five elementary cases show gate behaviour, not research ability.

### Reasoning-loop diagnosis and competitor architecture audit

*Evaluation of the agent or its tools · 2026-08-12*

**Question.** Why overnight jobs returned empty answers, plus a comparison with other labs' published workflows.

**Outcome.** DeepSeek V4 Flash spent its whole output budget thinking: 65,536 tokens, 181,218 thinking characters, 0 content characters. The two-stage 'reason then capsule' protocol recovered a truncated answer with 1,208 tokens. First durable round about 174 s, against roughly 15 minutes per round before.

**Recheck.** Read only the first part of the report. Measurements not re-run; the statements about other labs were not checked against their sources.

**Reading.** More output budget did not fix empty answers; a short second call did.

### Parallel frontiers: 10 cells, 5 problems

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** Ten concurrent sessions, two each on autocorrelation, geometry, Singer, SSH and H2, limited to one call at a time per cell.

**Outcome.** All ten ran to their 40-cycle limit with integrity checks true. Both autocorrelation cells only tied 0.40863826707. Experiment receipts were very uneven: 11, 15, 39, 1, 1, 1, 3, 37, 32 and 11 for cells 01 to 10, so cells 04, 05 and 06 (geometry with GLM 5.3, and both Singer cells) ran a single experiment in 40 cycles.

**Recheck.** Compared the autocorrelation candidates as fractions and read all ten result.json files. Contents of the geometry, Singer, SSH and H2 cells not opened.

**Reading.** No new mathematical result found; the uneven tool use is the useful finding.

### Multi-branch portfolio (autocorrelation, no isosceles triangles, SSH)

*Superseded · 2026-09-14*

**Question.** Portfolio runner with three branches and a shared leaderboard.

**Outcome.** Autocorrelation stayed at the old 0.40197195, already superseded. The no-isosceles set in the 64x64 grid has 112 points, equal to the recorded DeepMind baseline of 112. The jsonl file has 5 lines, and the last three are SSH entries with a gap squared up to 4.1229 for user-style hopping patterns.

**Recheck.** Checked the 112 points exhaustively: distinct, inside the grid, no isosceles triple. Whether they are the baseline's own points was not determined. SSH values not recomputed.

**Reading.** Nothing beyond known values, and 'discoveries' in the file name is misleading.

## Combinatorics and codes (December campaigns)

### Ramsey and van der Waerden witnesses that equal the published bounds (runs 02-04)

*Reproduction · 2026-12-17 to 2026-12-18*

**Question.** Can the agent (deepseek-v4.1-flash:1214, SAT and tabu tools, host-side exact verifiers) rebuild or beat the best known finite witnesses for R(3,10), R(5,5), R(3,3,3,3) and W(2,7)?

**Outcome.** Matched, never beaten: R(3,10)>=40 (39-vertex graph, 162 edges), R(5,5)>=43 (42 vertices, 424 edges), R(3,3,3,3)>=51 (K_50 4-colouring), W(2,7)>=3704 (2-colouring of [1,3703]). Run-04 had 10 cells and 18 verified submissions, all re-submissions at the published bound or below. The R(5,5) and R(3,3,3,3) witnesses were left as loose files in run-03 because the contract sent them to the wrong folder; the host registered them later.

**Recheck.** Re-checked now with my own code that imports nothing from the repo: all four valid (exact clique and independent-set search, 0 monochromatic triangles, 0 monochromatic 7-APs). A second R(3,10) graph (1ea813533c81) is also valid; earlier notes say it is isomorphic to the first, not re-checked. The repo host verifier replays them and rejects an R(5,5) graph with 60 edges removed. Run-04 evidence seals: 10/10 verify against the external roots in campaign_manifest.jsonl. Not checked: isomorphism to already published graphs, and the literature bounds (no network).

**Reading.** Small, exactly checkable, and a fair measure of what the agent can do.

**Open it.** [witnesses](../../release_evidence/research_2026/combinatorial_witnesses.json)

### LABS and quantum-code witnesses that equal the tables (run-05)

*Reproduction · 2026-12-18*

**Question.** Low-autocorrelation binary sequences and qubit stabilizer codes, searched by the agent against pinned table values.

**Outcome.** Matches: LABS N=67 E=241, LABS N=74 E=341, and a \[\[14,3,4\]\] stabilizer code. Below the table: LABS N=75 E=341 (best known 329) and N=84 E=446 (best known 430). No advance for \[\[21,9\]\], \[\[23,1\]\] or \[\[23,14\]\].

**Recheck.** Recomputed with my own code: energies 241, 341, 341 and 446 confirmed. \[\[14,3,4\]\]: generators commute, group order 2^11, no nontrivial logical operator of weight 1-3, 45 of weight 4, so d=4 exactly. Run-05 evidence seals: 10/10 verify against external roots. Table values not re-checked (no network).

**Reading.** Tiny files, exact check, clear label.

**Open it.** [witnesses](../../release_evidence/research_2026/combinatorial_witnesses.json)

### Exhaustive exclusions for qubit stabilizer codes with symmetry (run-05)

*Negative or bounded result · 2026-12-18*

**Question.** Do codes better than the table exist inside restricted symmetric families of \[\[14,3\]\], \[\[21,9\]\], \[\[23,1\]\] and \[\[23,14\]\]? Full enumeration of each family, plus one short counting proof.

**Outcome.** None found. (1) All 2051 C23-invariant \[\[23,1\]\] stabilizer spaces have d&lt;=7. (2) All 21 cyclic GF(4)-linear [21,6] codes: 12 self-orthogonal, best quotient distance 3, so no \[\[21,9,5\]\]. (3) All 1,298,700 C7-invariant (7+7) additive \[\[14,3\]\] codes have a logical operator of weight &lt;=4. (4) All 8021 PSL(3,2)-invariant \[\[23,14\]\] spaces have a logical operator of weight &lt;=2. (5) No CSS \[\[23,14,4\]\] code exists (column pigeonhole argument). (6) 278,787 C7-invariant [21,6] codes and (7) 9801 C11-invariant [23,11] codes: none better.

**Recheck.** Extracted and re-ran (1)-(4) in a temp folder: same counts and same conclusions, about 4 to 15 s each. That reproduces the agent's code; it is not an independent implementation. I checked argument (5) by hand and it is correct. (6) and (7) not re-run.

**Reading.** The most informative negatives of December: complete within a stated family and re-runnable in seconds. They say nothing outside those families, and it is unknown whether they are already in the literature.

**Open it.** [programs](../../release_evidence/research_2026/quantum_codes) · [trace](../../release_evidence/traces/quantum_codes_exclusions/TIMELINE.md)

### Symmetric-family exclusions for the Ramsey and van der Waerden targets (runs 01-04)

*Negative or bounded result · 2026-12-17 to 2026-12-18*

**Question.** Which structured families cannot contain a witness that improves (or in some cases matches) the published bound? SAT/CP-SAT on symmetry quotients and extensions of known witnesses.

**Outcome.** The run-04 boards hold 51 (R(3,10)), 51 (R(5,5)), 46 (R(3,3,3,3)) and 39 (W(2,7)) dead-end entries. Examples: no (5,5) circulant on 42 or 43 vertices; no translation-invariant triangle-free 4-colouring of K_50 or K_51; the first 1851 entries of the W(2,7) seed cannot be extended to length 3704. Many other entries are only time-limited searches, not proofs.

**Recheck.** Re-derived 8 exclusions with my own encodings and CaDiCaL: Z_42 and Z_43 (5,5) UNSAT (Z_41 SAT as positive control); cyclic 4-colourings of K_48, K_49, K_50 and K_51 UNSAT; W(2,7) suffix extension from 3085, 2468 and 1851 fixed entries UNSAT, with clause counts equal to the recorded ones. The remaining entries were not re-checked; I read about 14 per board.

### Other math10 cells below the published bounds (runs 01-02 and smoke)

*Negative or bounded result · 2026-12-17*

**Question.** Agent attempts on R(4,6), the Schur number S(6), weak Schur WS(6), snake-in-the-box Q9, cap sets in AG(8,3) and Costas arrays of order 32/33.

**Outcome.** All below the pinned best: R(4,6) 34 vs 36; S(6) 451 vs 537; WS(6) 563 vs 646; snake Q9 182 vs 191; cap set 448 vs 512; a Costas array of order 31 (already known), none of order 32 or 33. Run-01 also lost about 42 model calls to provider hangs (earlier note), and 9 of its 10 seals failed because source files were edited during the run.

**Recheck.** All six best witnesses re-checked with my own code: valid at the stated values. The run-01 seal failure and the hang count come from earlier notes, not re-checked.

**Reading.** Useful as an honest scoreboard row per problem. The objects themselves have no value to others.

### Sorting networks, matrix multiplication and cages (run-05)

*Negative or bounded result · 2026-12-18*

**Question.** Search for smaller sorting networks (n=14-20), lower-rank matrix multiplication schemes and smaller regular graphs of given girth.

**Outcome.** No record. Sorting networks 52/59/73/80/88/93 comparators for n=14/15/17/18/19/20 against best known 51/56/71/77/85/91. &lt;4,4,5> over F2 rank 65 (best 60); &lt;2,4,5> over Z rank 36 (best 33). Cages: only the small known graphs with 10 and 14 vertices; several voltage-lift families were reported exhausted.

**Recheck.** All six networks sort every 0/1 input (2^n test), and both tensor identities hold exactly, with my own code. The cage exclusions were not re-checked. The host verifier failed to replay the two stored cage witnesses because the saved witness drops the field 'k' (a storage bug).

### Covering arrays (run-05 ca cell)

*New result, priority not established · 2026-12-18*

**Question.** The agent searched for covering arrays smaller than the Colbourn table.

**Outcome.** The agent found CA(120; 3, 15, 4) against a table value of 124 in cycle 41 of its session, by restricting the search to linear maps. Later work gave the 14 arrays of the covering-array package.

**Recheck.** All 14 arrays are checked exhaustively by this repository and by the public table.

**Reading.** The only December line that beat a public table.

**Open it.** [arrays](../../release_evidence/research_2026/covering_arrays/README.md) · [trace](../../release_evidence/traces/covering_array_120_found/TIMELINE.md)

### Covering arrays, follow-up campaign: repeat, improve and transfer

*New result, priority not established · 2026-12-18 to 2026-12-19*

**Question.** Was the 120-row result luck? Ten cells ran with the same model and limits: three exact repeats, two that continued from the result, and five with other alphabets or strengths.

**Outcome.** The three repeats did not find the linear-map idea again; one of them found CA(55; 3, 18, 3) by another route. A continuing cell found CA(112; 3, 17, 4). The cells for 5, 6, 8 and 9 symbols and for strengths 2 and 4 gave no improvement. All ten runs closed with valid seals after up to 16 hours.

**Recheck.** Seals, source hashes and the two arrays were verified after the run, with the failing controls described in the package.

**Reading.** The tools transfer better than the idea does. One success in four attempts is not a success rate.

**Open it.** [arrays](../../release_evidence/research_2026/covering_arrays/README.md) · [trace, 55 rows](../../release_evidence/traces/covering_array_55_found/TIMELINE.md) · [trace, 112 rows](../../release_evidence/traces/covering_array_112x17_found/TIMELINE.md) · [trace, repeat without the idea](../../release_evidence/traces/covering_array_replicate_without_idea/TIMELINE.md)

### Shannon capacity of C7: o=322 gadget (passes 03-06)

*Superseded · 2026-12-09 to 2026-12-16*

**Question.** Improve Yu Gao's recursive lower bound for the Shannon capacity of the 7-cycle by changing the auxiliary set X.

**Outcome.** The agent found an X with profile (367,8,367,322), which gives capacity >= 3.2588053699 in C7^200, above Gao's 3.2587891539. Not new: the session notes say Buys-Polak-Zuiddam (arXiv:2607.29681, July 2026) published the same profile and bound and Tandon (arXiv:2608.30273) has 3.25883262. Passes 05 and 06 added only dead ends (32 in total). Pass-03 reached 106 in C7^4 against 108 known.

**Recheck.** Recomputed with my own code: all sets independent, 8 private pairs, o/h/v/both = 322/26/19/0, rate 3.2588053698854655 at k=40. The same recursion gives 3.2588222 for o=323 and 3.2588397 for o=324, so o>=324 would be needed to pass Tandon's figure. The Lean file compiles with exit 0 on a local toolchain, but #print axioms shows four theorems rely on native_decide axioms, so its header 'zero custom axioms' is wrong. The two arXiv priority claims come from notes, not re-checked.

**Reading.** A correct, independent rediscovery, and the reason why a dated priority check now comes before any claim of an advance.

### Portfolio passes 01, 02 and 07 (Frankl, Fuglede, Kuramoto, kissing numbers and others)

*Evaluation of the agent or its tools · 2026-12-09 and 2026-12-17*

**Question.** Ten open questions in several fields, explored with Python and Lean tools by several models.

**Outcome.** No new result. The audits count 81 experiments and 13 accepted Lean items (pass-01), 177 and 24 (pass-02), 164 and 15 (pass-07). Notes from an earlier review: the Lean items are trivial or known, pass-07 totals include inherited records, and 8 of its 10 cells hit the time limit although the audit says clean exit 10/10. The reports and papers folders are empty.

**Recheck.** Read the audit totals only. Did not re-check the Lean items.

**Reading.** The audit totals of these passes counted inherited records, so they overstate what was done.

### Multi-model calibration waves, December

*Evaluation of the agent or its tools · 2026-12-09 and 2026-12-16*

**Question.** Two bounded tasks (AR1 early-warning benchmark and H2 validation) for 11 models through the native runtime.

**Outcome.** All 11 models sealed 2 of 2 sessions and reached 6 of 6 tasks. Ceiling effect: no ranking signal.

**Recheck.** Read the summaries: 10 models in two waves plus deepseek-v4.1-flash:1214, each 2 sealed and 6 successes. Seals not re-verified.

### Model bake-off gate and explorer probes

*Evaluation of the agent or its tools · 2026-08-11 to 2026-12-16*

**Question.** Eight elementary graded maths tasks per model, plus a probe of long structured answers with thinking enabled.

**Outcome.** December gate, thinking off, 24 answers per model: 8 of 13 models 24/24; mimo-v2.6-pro, minimax-m3.1-flash and deepseek-v4.1-flash:1214 21/24; deepseek-v4.1-flash and :1017 18/24. Thinking on (8 answers): 12 of 13 models 8/8, hy4 6/8. Explorer probe: 10 of 12 models returned empty text. deepseek 1214 failed to parse at a 16k token budget and gave a usable answer at 32k.

**Recheck.** Recounted pass/fail from every results.jsonl now; the August figures in FINDINGS.md that I compared match. Grading not re-run.

**Reading.** Useful operational finding (token budget consumed by hidden thinking), but samples are tiny and results.jsonl holds raw model output and hidden reasoning. FINDINGS.md is the only clean text.

## Formal proofs, physics and biology

### Navier-Stokes: local kernel replay of OpenAI's Lean proof

*Reproduction · 2026-09-08 to 2026-09-09*

**Question.** Does OpenAI's published Lean 4 formalization of forced Navier-Stokes breakdown (alternatives C and D) check locally, using a second kernel and a statement comparison?

**Outcome.** Replay of someone else's proof: authors are OpenAI (OpenAI/NavierStokesAndEuler, commit 8937a8f4). Not an AMY or Codex result. Pipeline 03 finished: nanoda checked 94,605 declarations with no errors; Comparator matched statements and definitions for navier_stokes_breakdown_R3 and navier_stokes_breakdown_periodic; Lean kernel replay passed; axioms only propext, Classical.choice, Quot.sound. Earlier failures: build 1 hit the memory limit, build 2 hit 7200 s, exports 01 and prefix-01 hit 1200 s. No Landrun isolation. No claim of Clay acceptance, nor of full equivalence between the formal and informal statements.

**Recheck.** Re-hashed all 27 files in final-evidence-01.json, including the 1,071,397,994-byte export: 27 match, 0 differ. Read the nanoda and Comparator output. I did not rerun nanoda, Comparator or the Lean build (about 10 GB memory limit and hours of export on a shared 16 GB machine).

**Reading.** A completed independent replay with negative controls is useful if OpenAI's authorship is the first sentence. It must never appear as a Millennium result of this project.

**Open it.** [outputs](../../release_evidence/research_2026/navier_stokes_replay)

### SSH numerical audit and exact gap certificates (also Zenodo package 04)

*Reproduction · 2026-09-06; packaged 2026-09-09*

**Question.** Does the per-eigenvector inverse participation ratio (IPR) of finite SSH chains depend on the eigensolver, and can exact rational Collatz-Wielandt bounds certify gaps below double precision?

**Outcome.** 1,008 evaluations (112 clean ones cover only 56 distinct cases). Solver spread in individual IPR exceeded 10% in 79; projector IPR spread stayed at or below 2.3e-13. stemr failed 19 times; numpy eigh and stebz had 0 failures. 12 exact finite-gap certificates. Novelty not established, as the study itself says.

**Recheck.** Ran verify_certificates.py on a scratch copy: 12 valid certificates, 24 tampered or invalid ones rejected. Tarball SHA-256 matches CHECKSUMS_SHA256.txt. I did not recompute the 1,008 floating-point evaluations.

**Reading.** Small, self-contained and re-checkable.

**Open it.** [certificates](../../release_evidence/research_2026/ssh_audit)

### SSH disordered-chain column certificates

*Evaluation of the agent or its tools · 2026-09-06*

**Question.** Do exact all-column Green-matrix witnesses give tighter finite-gap enclosures than a float-seeded witness on disordered SSH chains?

**Outcome.** First sample, 120 rows: the column intersection was tighter than the float witness in 35 and wider in 85. Fresh sample, 96 rows: tighter in 22; balanced columns improved the upper bound over the column intersection in all 96. The automatic selector passed 96/96, choosing float 78, column 10, balanced 8 times. Known variational bounds; no novelty claim.

**Recheck.** Ran both verifiers on scratch copies: 120/120 rows with 516 certificates, and 96/96 rows with 524 certificates, no failures, about 7 s each. Did not rerun verify_auto_replication.py or the supplement.

**Reading.** The result is mixed (the new method loses in 85 of 120 rows) and the data files are 10 MB and 12 MB, over the size limit.

### Preregistered SSH disorder diagnostic benchmark

*Negative or bounded result · 2026-07-09*

**Question.** Does a two-of-three joint diagnostic classify disordered SSH chains better than a gap-only rule, under a preregistered paired test with replication?

**Outcome.** Negative. Primary, 9,234 pairs: gap-only accuracy 0.85488, joint 0.85131, discordant pairs 2 vs 35, McNemar p=1.02e-8 against the joint rule. Replication: 0.85553 vs 0.85239, 4 vs 33, p=1.08e-6. H1 and the replication criterion both failed.

**Recheck.** Recomputed both exact McNemar p-values and error differences from the discordant counts: equal. The preregistration hash matches, and the last 20 lines of the manifest check were all OK (I displayed only those). Did not rerun the diagonalizations. The July registration date is self-declared, with no external timestamp seen.

**Reading.** A clean preregistered negative result with data.

**Open it.** [data](../../release_evidence/research_2026/ssh_disorder_negative)

### SSH tool contract clarification and one native session

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** After a model sent six hoppings for a twelve-site chain, was the tool message made clearer, and can AMY then complete the task?

**Outcome.** The error now states site_count = len(hoppings)+1. The recorded validation shows five valid inputs giving byte-identical certificates. One session (deepseek-v4.1-flash, 12 cycles, 106 s) met 6/6 graded fields: 3 valid certificates, 1 deliberate rejection, 1 accidental format error that it corrected. No control arm, so no causal claim. finish_session was not enabled, so the run says nothing about stopping.

**Recheck.** Both SSH test files passed as part of a 152-test run I made today. The local ssh_certificate_tool.py has the same hash as in the public version, so the fix is already public. Did not re-audit the session trace.

**Reading.** A clearer error message; one session without a control group shows that it can be followed, not that it helps.

### H2 receipt-bound interpolation and display pilots

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** Can models report correctly the vertex of an exact quadratic through three certified H2 energies, and does adding a decimal form of the fraction help?

**Outcome.** The exact vertex is 7340414986379/10306295926000 angstrom (about 0.7122263), outside the sampled 0.710-0.712 interval; an earlier Qwen summary had said 0.7117. First pilot: 0/4 sessions met all six fields. Second pilot: 2/4, namely the two decimal-display sessions (Qwen, MiniMax); the exact-fraction sessions failed, one of them (MiniMax) with no graded assessment. One session per arm. Not a molecular minimum.

**Recheck.** Ran both grade.py files read-only: 0/4 and 2/4 as stated. The derivation and presentation tests passed within the 152-test run. Did not re-verify the session hash chains.

**Reading.** A useful interface lesson but tiny, not blind and known to the designer. The README files still say the runs are pending.

### Population-genetics prediction controls and native sessions

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** Eight fixed exact-rational selection cases, four of them 1e-18 from an equilibrium, test whether models predict the direction of change; follow-ups test hiding a used action and reviewing errors with an exact tool.

**Outcome.** Scores: DeepSeek v4.1 Flash 8/8 in three sessions; Qwen 3.5 7/8, 7/8, 8/8; GLM 5.3 7/8; GLM 5.3 Flash 6/8. The double-precision reference gets 5/8. Hiding the used register action cut calls from 6 to 4 and rejected resubmissions from 2 to 0. The GLM Flash review acknowledged its two errors and kept the original 6/8. One session per condition; textbook model, no biological finding.

**Recheck.** Recomputed all 8 directions and exact differences with my own fraction code: all agree with answers.json. Rescored the 8 retained prediction files: scores as listed. Review and certificate tests passed within the 152-test run. Did not recheck the float 5/8, call counts or hash chains.

**Reading.** A small exact benchmark that shows a concrete float failure near an unstable equilibrium and keeps model errors visible.

**Open it.** [cases](../../release_evidence/research_2026/agent_evaluations/population_cases.json)

### Typed biology and biology transfer sessions

*Evaluation of the agent or its tools · 2026-09-09 to 2026-09-12*

**Question.** Does a typed function-call interface that copies receipt fields let models finish exact viability-selection tasks?

**Outcome.** First campaign: GLM 5.3 closed 2/2 sessions with 6/6 correct predictions; Nemotron 3 Nano closed 0/2 with 3/4 correct. An earlier GLM 5.3 biology session under the general protocol had made no measurements. Transfer: DeepSeek v4.1 Flash and Qwen 3.5 each closed in 4 calls with 3/3 certificates and predictions. Three interface changes were made together, so no single cause can be named.

**Recheck.** Read the stored requests and results of the first campaign: predictions and outcomes match the report (cell-04 b0002 predicted increase, result equal). The shared certificate tests passed. Not re-checked: session hash chains and the transfer audit.

**Reading.** Known finite model, self-chosen cases, very few sessions.

**Open it.** [code](../../experiments/typed_biology_native_20260909)

### Viscosity rescaling: exponent lemmas and sessions 39-42

*Reproduction · 2026-09-08*

**Question.** Which power-law rescalings in viscosity keep the Navier-Stokes term coefficients matched, and can all derivative exponents be nonnegative while the singular time stays fixed?

**Outcome.** Nine small Lean declarations by Codex: the family a=1+b, c=1+2b, d=2+2b, e=2+3b; all exponents nonnegative iff b>=0; fixed singular time forces e+2b=-1/2, so the two requirements conflict. This is exponent algebra for a known symmetry and proves nothing about PDE solutions. Sessions 39-42: 32 certified calculations, 275 of 324 predictions correct, 49 refuted; one model cited ten correct values but stated an incompatible general family.

**Recheck.** Compiled a scratch copy of AllOrdersV2.lean: return code 0, nine declarations, axioms only propext, Classical.choice, Quot.sound. Session counts read from the report, not recomputed.

**Reading.** Correct but elementary, and its own report disclaims novelty. The lesson that correct receipts do not validate a conclusion is the useful part.

### Fluid scaling laboratories, sessions 27-38, and public-source survey

*Evaluation of the agent or its tools · 2026-09-08*

**Question.** Can AMY read published fluid-blowup papers and test their scaling exponents with exact arithmetic tools?

**Outcome.** Sessions 27-30: 25 calculations, 23 accepted and 2 refuted. Sessions 31-34: 8 calculations, 29 of 31 predictions true, 16 schema rejections. Sessions 35-38, with the claim limit raised from 4 to 16: 12 calculations, 137 of 150 predictions true, 3 Lean timeouts, 1 session without explicit close. Finite exponent arithmetic taken from other people's papers; no PDE result. millennium_fluids is a literature survey and a build of third-party Lean code.

**Recheck.** Read the opening part of each report and of the survey. Counts are theirs; I did not recompute them or rerun the oracles. Saw no observations/REPORT.md in millennium_fluids_20260908.

**Reading.** Tool-use evaluation only.

### Plasma units, prediction ledger and auditor repair, sessions 49-54

*Evaluation of the agent or its tools · 2026-09-08*

**Question.** Are rad/s and Hz kept apart in the plasma tool, and does a mandatory prediction ledger stop models from hiding failed predictions?

**Outcome.** Explicit Hz fields and units were added. In sessions 49 and 50 the models left a failed prediction out of their conclusions. With the ledger, sessions 51-54 closed with 22 measurements and 66 predictions, all 9 refutations retained. The auditor had accepted a wrong finite value when its own target overflowed to infinity; now both must be finite. 31 past results re-audited clean. Not a controlled comparison.

**Recheck.** Read the opening part of the three reports. Both plasma service files have the same hash locally and in the public version. I did not run the plasma tests or recompute the 31 results.

**Reading.** Two good engineering lessons; the physics is a textbook formula with rounded constants.

### Millennium Problems probe campaigns

*Withdrawn or unsupported · 2026-09-10 to 2026-09-11*

**Question.** Models ran finite numerical probes named after the Riemann, BSD, P vs NP, Yang-Mills and Hodge problems, plus short Lean proofs.

**Outcome.** No progress on any Millennium problem. Reported oracle passes: 52/54 and 55/55; 55/67 and 56/58; 1273/1360, including 108 Lean proofs (104 unique). A pass only means a finite tool output was accepted. The Yang-Mills probe is physically wrong: its Metropolis step uses one link's trace instead of the plaquette action, and its 'mass gap' has a floor of 0.1, so 'strictly positive' is always true. The reports also call Navier-Stokes 'solved and verified', which here was only a replay of OpenAI's proof. Four of the five arms are still marked running or completed inconsistently: both arms of the second campaign and the third campaign's arm say running.

**Recheck.** Read the reports and tool code. Ran the public Yang-Mills probe at beta 0.5, 2.3 and 9.0: average plaquette 0.070, 0.218, 0.549, each labelled a strictly positive gap. The audits carry scientific_truth_verified=false and novelty_verified=false. Did not recompile the 108 Lean proofs.

**Reading.** The titles invite a false reading, and at least 365 of the 1,360 runs in the long campaign used an invalid physical model. They led to the withdrawal of several tools.

### Overnight chained physics campaign

*Evaluation of the agent or its tools · 2026-09-10*

**Question.** Two models ran 100 chained cycles each over existing physics, chemistry and population tools.

**Outcome.** Qwen 3.5 397b: 100/100 cycles, 55 of 58 tool results passed the oracles. GLM 5.2: 100/100 cycles, 76 of 76. About 71 minutes. The models also wrote 213 and 616 free-text claims that were not verified. No scientific finding.

**Recheck.** Read the report and the audit fields: novelty_verified=false, scientific_truth_verified=false. Did not recompute the pass counts or the integrity chains.

**Reading.** At most a stability line: 200 cycles closed. It must not be described as discoveries.

### Blind Lean 4 campaign on five published theorems

*Negative or bounded result · 2026-10-08 to 2026-10-09*

**Question.** Can AMY, given only the statements, prove five theorems formalized by OpenAI: plane 7-coloring, Jacobsthal quadratic bound, cycle-clique Ramsey, square-difference power saving, Ostmann for primes?

**Outcome.** None of the five targets was proved. Among readable Lean receipts: 1,100 PROVEN, 1,420 FAILED, 289 missing declaration, 43 with sorry, 2 with custom axioms, 324 without status. The proven ones are helper lemmas and some are trivial: one named properColoring_seven_reachable_v2 proves only that a proposition equals itself and 2+2=4. All ten phase 1 cells exited with code 1. The phase 2 folders of cells 01-08 hold no Lean receipts while cell-10-phase2 holds 1,616, including plane-coloring and Ramsey lemmas: the script ran nine cells in one process, so their outputs appear to have been written to one folder and those cells cannot be called isolated.

**Recheck.** Scanned every retained Lean receipt in all cells: no receipt, proven or not, is named after any of the five targets. Opened the trivial lemma above. Did not recompile the helper lemmas; some receipts could not be parsed as JSON and are not in the totals.

**Reading.** An honest bounded failure that also exposed a fault in how parallel cells were isolated.

### Ostmann and sumset-prime Lean pilots, preflight and package-discovery trial

*Negative or bounded result · 2026-10-08 to 2026-10-09*

**Question.** Short sessions (2 to 8 cycles, one model) tried to prove that no sumset of two nontrivial sets differs from the primes in only finitely many elements.

**Outcome.** The target was not proved. Session v7 has a receipt 'main: PROVEN', but the code proves a weaker statement, that A+B is nontrivial, under the target's name. Two other helpers were accepted: A+B is infinite if A is infinite, and a finite set differs from the primes infinitely often. Pilots v1-v3 and control v4 produced no proof; v5 was stopped by an operator signal. The controller preflight passed. The discovery trial found six Lean packages, then timed out at 120 s.

**Recheck.** Scanned all receipts in these folders and read the code behind 'main: PROVEN' and the two helpers. Did not recompile them.

**Reading.** A check by name alone accepted a weaker theorem under the name of the target. Reading only the status field would lead to a false claim.

### AmyFormal Lean workspace

*Reproduction · 2026-08-12; test_mathlib.lean 2026-09-11*

**Question.** A pinned Lean 4.32.1 and Mathlib workspace with three small theorems used to test the formal verification runner.

**Outcome.** residue_cases (24 residues), prime_sq_mod_twenty_four (p^2 = 1 mod 24 for primes p>3) and pow_five_mod_thirty (n^5 = n mod 30). Textbook facts, useful as smoke tests. README and Dockerfile give a network-isolated setup. I did not find formal/ in the public version.

**Recheck.** Compiled scratch copies of all three: return code 0. residue_cases uses no axioms; the other two use propext, Classical.choice, Quot.sound. PrimeMod24 hit my 280 s limit on the first try and passed on a second run with a longer limit. Did not build the Docker image.

**Reading.** Small, verified, and core/lean4_env.py in the public tree already looks for formal/lean.

**Open it.** [workspace](../../formal/lean/README.md)

## How the agent behaves

### Reflection-storm guard: trigger once per streak (A/B of one loop condition)

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** Does forcing a reflection once per repetition streak, instead of on every later repeated cycle, cut wasted model calls? Two native sessions per arm, same model (deepseek-v4.1-flash), one H2 exercise, 24 cycles each.

**Outcome.** Old rule (n=2): 48 cycles, 78 calls, 30 reflections, 420,896 input and 108,488 output tokens. New rule (n=2): 48 cycles, 54 calls, 6 reflections, 330,272 input and 75,100 output tokens. Calls -30.77%, reflections -80%, output tokens -30.78%, elapsed time -29.96%. All 4 sessions pass the six-field grade in both arms.

**Recheck.** Recomputed all totals and percentages from audit-results.json. Also recounted cycles, transport calls and reflections from the four raw events.jsonl files: 39/27/27/39 calls and 15/3/3/15 reflections, which match. Did not re-run the grader or the integrity verifier.

**Reading.** The cleanest controlled comparison in the area: one changed condition, a mechanism visible in the traces and almost identical replicates. Limits to state: n=2 per arm, one exercise, and a fixed cycle budget that favours repetition. The change is already in public core/heartbeat.py; the measurement is not public.

**Open it.** [table](../../release_evidence/research_2026/agent_evaluations/tables.json) · [trace, old rule](../../release_evidence/traces/reflection_guard_old_rule/TIMELINE.md) · [trace, new rule](../../release_evidence/traces/reflection_guard_new_rule/TIMELINE.md)

### Reflection token budget 2048 vs 4096

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** With think=true, does a 2048-token reflection limit truncate reflections that 4096 lets finish? Two native sessions per arm.

**Outcome.** 2048: 2/2 reflections truncated at exactly 2048 tokens and rejected. 4096: 2/2 complete, at 2912 and 3811 tokens. Final task: 2/2 pass with 4096, 1/2 with 2048; the failed session changed output schema. No general time or token saving shown.

**Recheck.** Re-read done_reason, token counts and grades for the four rows from comparison.json; they match the report. Did not recompute from raw events.

**Reading.** Small (n=2 per arm) but deterministic in mechanism. Public config uses think=false for reflection, so say that the test used think=true.

**Open it.** [table](../../release_evidence/research_2026/agent_evaluations/tables.json)

### Action interface ablation: native tool calls vs compact JSON

*Evaluation of the agent or its tools · 2026-09-09 to 2026-09-10*

**Question.** Does the action wire format change whether a model can finish the same small population-genetics task? 3 models x 2 interfaces x 2 replicates = 12 native sessions, order randomised in advance.

**Outcome.** Valid closures, tool calls vs JSON: glm-5.2 2/2 vs 2/2; glm-5.3 2/2 vs 0/2; nemotron-3-nano:30b 1/2 vs 0/2. Correct predictions: glm-5.2 6/6 vs 4/6; glm-5.3 6/6 vs no measurements. glm-5.3 spent 79,428 output tokens in JSON without one measurement, against 13,438 with tool calls. Totals: 28 measurements, 24 correct predictions, 7 closures.

**Recheck.** Re-aggregated campaign-12.csv: closures, measurements, predictions and output tokens match the report. Did not replay the 22 MB native package.

**Reading.** A balanced, pre-planned design with all failures kept. n=2 per cell on one task: it supports 'the interface matters for some models', not a ranking.

**Open it.** [table](../../release_evidence/research_2026/agent_evaluations/tables.json) · [code](../../experiments/wire_ablation_v2_native_20260910)

### Persistent failure-memory ablation

*Negative or bounded result · 2026-09-10*

**Question.** Does showing the model a persistent list of its failed requests improve closure? 3 models x 2 arms x 2 replicates = 12 native sessions on small vertex-cover cases.

**Outcome.** No improvement. Closures were the same in both arms: qwen3.5:397b 2/2 and 2/2, deepseek-v4-flash:0731 2/2 and 2/2, nemotron-3-nano:30b 0/2 and 0/2. Nemotron made 4 measurements without the extra memory and 2 with it. Totals: 8/12 closures, 30 measurements, 23 correct predictions. The module was not promoted.

**Recheck.** Opened the CSV and read its columns and first row only; the totals are quoted from the report, not re-aggregated. The separate 439-edge unit-distance certificate in this folder was not checked and belongs to the geometry area.

**Reading.** A useful negative result: more context did not help, and the strong models were at ceiling, so the task could not show a benefit. n=2 per cell.

**Open it.** [table](../../release_evidence/research_2026/agent_evaluations/tables.json) · [code](../../experiments/recovery_ledger_native_20260910)

### Receipt-index memory ablation, and the 36-mission context-profile matrix

*Evaluation of the agent or its tools · 2026-09-06*

**Question.** Does keeping an index of earlier experiment receipts visible in the prompt help the final answer cite the right measurement? 3 models x 2 arms x 2 replicates = 12 native H2 sessions. An earlier matrix ran 36 missions across 3 tasks, 3 models and 2 context profiles.

**Outcome.** Index visible 6/6 solved; recent results only 4/6. Both failures are lost-reference errors (wrong minimum, wrong receipt ID). The index cost more input: 154,495 against 122,423 tokens. Matrix: 24/36 missions solved (Qwen 12/12, DeepSeek 8/12, GLM 4/12). For Qwen, certified summaries kept 6/6 with 134,387 input tokens against 229,926 for full context (-41.55%).

**Recheck.** Re-counted the 12 ablation rows in receipt-memory-v2-audit.json: 6/6 and 4/6, every trace and domain check true in the stored audit. Did not re-run the replay package. The 36-mission figures are quoted from REPORT.md.

**Reading.** Directly supports the public receipt-memory design.

**Open it.** [table](../../release_evidence/research_2026/agent_evaluations/tables.json)

### ML code campaign v2 and the fixed replication of candidate adaptive-07

*Negative or bounded result · 2026-09-24*

**Question.** Does the architecture AMY wrote in the earlier pilot really beat the reference CNN on Fashion-MNIST? Both models were fixed beforehand: 2 new test subsets x 5 training seeds = 10 paired trainings. A separate native session searched under a 30,000-parameter cap.

**Outcome.** Replication: 87.650% vs 87.290%, mean difference +0.360 pp, SD 0.920, 95% t interval [-0.298, +1.018]; the sign changes between seeds, so no confirmed advantage. Capped search: AMY's model reached 84.683% with 21,530 parameters, the random-search control 82.200% with 24,106, the CNN 85.600% with 67,306. The literature arm evaluated nothing: receipt IDs never reached the model.

**Recheck.** Recomputed with NumPy from the stored logits: all 10 paired differences, both means, SD and interval match. 44/44 sealed replication files and 334/334 sealed files of the capped session match their SHA-256. The four test accuracies of the capped session also match. No retraining.

**Reading.** The strongest evidence package in the area: fixed before the run, recomputable offline and honest about a small earlier gain that did not hold up. The replication was prepared by the operator, not decided by AMY. The ten pairs share two splits, so the interval is approximate.

**Open it.** [predictions](../../release_evidence/research_2026/agent_evaluations/ml_replication.json) · [laboratory](../ML_EVOLUTION_STUDY.md)

### Ten-session architecture-search portfolio (Fashion-MNIST)

*Evaluation of the agent or its tools · 2026-09-23 to 2026-09-24*

**Question.** Ten native sessions under five search policies (with or without literature, fixed or open structure, efficiency), each against a random-search control and a fixed CNN. Selection used validation only, before the test was opened.

**Outcome.** 9 of 10 sessions completed. The selected model beat its own random control in 8 of 9 and tied in 1, but beat the CNN (87.150% test) in only 2 of 9: +0.867 pp with 139,738 parameters and +0.717 pp with 117,578, against 67,306 for the CNN. The other seven were 0.05 to 0.95 pp below. The tenth could not satisfy its closing rule and tried to finish 164 times. All eight literature sessions ignored the 2-6 search instruction (8 to 21 searches). 1,126 trainings, 1,832 model calls, 49.3 million reported tokens.

**Recheck.** Recomputed from stored logits the test accuracy of the CNN and of the AMY-selected model in all nine sessions, with file hashes checked against each seal: all match. Confirmed the tenth is marked incomplete. Did not recompute the random controls, the bootstrap intervals or any training.

**Reading.** Solid as a measured agent evaluation with failures kept. Not a discovery: the two wins are uncorrected for nine comparisons and use larger models, the random controls are partly shared, and the later replication of a different candidate showed how unstable gains of this size are.

**Open it.** [table](../../release_evidence/research_2026/agent_evaluations/tables.json) · [laboratory](../ML_EVOLUTION_STUDY.md)

### First two architecture studies (Digits; 40 architectures on Fashion-MNIST)

*Reproduction · 2026-09-23*

**Question.** Can a native AMY session run a bounded architecture search with a random control and a test set opened only after selection? One session per dataset, three training seeds per model.

**Outcome.** Digits (360 test images): reference MLP 96.481%, AMY's choice (same MLP plus LayerNorm) 98.148%, random control 98.056%. Fashion-MNIST (40 architectures, 123 trainings, 2,000 test images): reference 83.050%, AMY 83.117%, random 83.283%. The random arm found a much better CNN (83.28%) than AMY's best CNN (76.53%).

**Recheck.** Recomputed all 14 listed test accuracies from stored logits; they match final.json. Bootstrap intervals and retraining not re-run.

**Reading.** LayerNorm helping a small MLP is known, and neither study beats random search.

**Open it.** [laboratory](../ML_ARCHITECTURE_LAB.md)

### Two incomplete evolution campaigns (v3, v4)

*Negative or bounded result · 2026-09-23*

**Question.** Longer graph-architecture evolution runs with random controls, one session each.

**Outcome.** Both stopped before the test was opened. v3: a fixed 3,600 s timeout expired while controls were training; AMY's selection scored 88.000% on validation against 88.167% for the CNN, and one random control scored 89.233%. v4: the engine's default 150-cycles-per-mission limit ended the run although max_cycles was 200; the selection scored 87.500% against 88.000% for the CNN, with 38 of 40 control screenings done.

**Recheck.** Not recomputed. Confirmed that the 150-cycle default is still in `core/heartbeat.py` (line 682; deferred when `require_session_synthesis_validation` is enabled).

**Reading.** No test results, so no scientific comparison.

### Code-writing pilot and the blocked experimental-operator run

*Evaluation of the agent or its tools · 2026-09-24*

**Question.** Can AMY write, debug and select architecture code itself (three sessions), and can it do so when every revision must cite a literature receipt (one session)?

**Outcome.** Pilot: 3/3 sessions closed on their own; 44 code revisions, 38 trainings, 21 rejected requests. Selected models scored 87.300%, 85.800% and 84.600% against 87.150% for the CNN and 84.533% for the shared random control. The 'efficiency' session chose a model larger than the CNN because the selection rule only used accuracy. Experimental run: 240 cycles, 280 calls, 0 architectures evaluated, because the receipt ID was dropped before the next prompt.

**Recheck.** Recomputed all pilot test accuracies from stored logits: they match. The experimental run was not re-checked; the `literature_receipt_id` gap was later fixed in 1.3.0 (`core/heartbeat.py`, tested in `tests/test_ml_mission_limits.py`).

**Reading.** The pilot's +0.15 pp was the claim later tested by the replication, so report it there. The blocked run is an interface defect, not a scientific result.

### One-hour, ten-agent run of the public release commit

*Evaluation of the agent or its tools · 2026-09-23*

**Question.** How does the exact public commit a7abba9f behave with ten unattended agents for one hour? Five models x 2 sessions, six bounded tools.

**Outcome.** 1,361 cycles, 1,537 model calls, 749 tool attempts, 627 results that passed their checker, 122 rejected. Only the four DeepSeek sessions reached the hour; the two GLM-5.3, two GLM-5.3-flash and two Qwen sessions stopped after five invalid decisions in a row. 90 incomplete responses, 88 of them from GLM (25 of 54 and 63 of 111 calls). 98 of 110 out-of-scope tool requests came after an automatic mission change. 40 citations pointed to IDs absent from the run. One agent kept a wrong physical conclusion that its own correct numbers contradicted.

**Recheck.** Re-summed WORKERS.csv: 1,361 / 1,537 / 749 / 627 / 122 / 90 all match. Did not re-run the tool checkers or the citation audit.

**Reading.** It tests the public code and keeps the failures. The operator had left the operating contract empty, so that feature was not evaluated, and two sessions per model are not a ranking.

**Open it.** [table](../../release_evidence/research_2026/agent_evaluations/tables.json) · [trace, full hour](../../release_evidence/traces/ten_agent_hour_worker/TIMELINE.md) · [trace, stalled worker](../../release_evidence/traces/stalled_worker_glm/TIMELINE.md)

### October native autonomy and multi-agent runs

*Evaluation of the agent or its tools · 2026-10-06 to 2026-10-07*

**Question.** Unattended sessions with the six bounded tools: two single sessions, ten 30-cycle cells, then ten open-ended cells on the same focus areas.

**Outcome.** Single sessions: 15 and 30 cycles, 13 and 21 receipts. Ten cells: 300 cycles, 332 calls, 172 receipts. Continuous: 6,631 cycles, 7,495 calls, 1,181 receipts over 28.5 summed session-hours, so receipts per cycle fell from 0.57 to 0.18. Every result.json shows integrity verified and no runtime failure. No report states a scientific conclusion.

**Recheck.** Summed the 20 result.json files myself. Did not re-verify chains or receipts. The bundled audit_campaign_details.py counts any output without an error field as valid, so its 'valid' totals must not be quoted.

**Reading.** Shows the process can run for hours, but the tasks are textbook calculations and there is no independent audit of the outputs. The falling yield is descriptive: the two runs differ in length and limits.

### Multidisciplinary portfolio and 'P vs NP' leaderboard

*Withdrawn or unsupported · 2026-10-05 to 2026-10-06*

**Question.** Ten concurrent model streams proposing candidates in complexity theory, physics, geometry, biology and chemistry, with automatic 'verification'.

**Outcome.** First run: 2,607 calls in 4.11 hours and 1,258 'discoveries', of which 1,233 are P vs NP proposals. Their 'bypass_checked: true' flags sit beside toy checks such as a 4-variable parity truth table; nothing about P vs NP is verified. After stricter contracts, a 200-call rerun gave 0 record improvements, 108 rejected candidates, 38 duplicates and 4 finite candidates verified.

**Recheck.** Counted discoveries.jsonl by domain (1233/9/8/7/1) and read the status files of both runs. Did not check the individual proposals.

**Reading.** The 'verified' and 'discoveries' labels were false as scientific claims. With strict contracts the same setup records no improvement.

**Open it.** [code and note](../../experiments/multidisciplinary_portfolio_20261005/README.md)

### Generation profiles and decimal display pilots

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** Small tests of token limits, thinking level and adding decimal bounds to exact fractions in tool output.

**Outcome.** GLM, four sessions per profile: think=false with a 4,096 cap truncated 231 of 266 responses; think=low with a 6,144 cap truncated 0 of 180, and tool receipts rose from 6 to 125. Decimal bounds (DeepSeek v4.1, 2 per arm): 6/6 and 6/6 fields, against 5/6 and 5/6 with the fraction only; both misses were rounding beyond a 1e-7 tolerance. Bounded vs configured profile (n=1 each): both 6/6, 43.7% more output tokens with the configured one.

**Recheck.** not re-checked: figures are quoted from the reports; I only opened the start of glm-profile-final.json

**Reading.** The GLM effect is large but changes two settings at once and compares concurrent with sequential runs. The others have one or two sessions per arm.

### Loop-control and receipt fixes tested natively

*Evaluation of the agent or its tools · 2026-09-08 to 2026-09-09*

**Question.** Three runtime repairs: count repetition by tool and input instead of action type, give rejected tool outputs a receipt, and validate the structured session conclusion.

**Outcome.** Repetition: 5 regression tests fail before and pass after; replaying 14 real contexts removes both false prohibitions; 2 new native sessions show none. Failed receipts: 5 new regressions, 126 tests passing at the time, no native session. Synthesis gate: four sessions produced 24 certificates; their four closures passed the validator, while prose errors remained.

**Recheck.** not re-checked. The related tests/test_experiment_receipt_memory.py passed in my scratch run of the working-tree code.

**Reading.** Good fixes, but before/after sessions are n=1 per model.

### Solver and model profile campaigns

*Superseded · 2026-09-09 to 2026-09-10*

**Question.** Ten models x 2 sessions on autocorrelation search, then seven models on one mathematics and one biology task each, plus adapter and LP solver probes.

**Outcome.** First campaign: 20 sessions, 42 exact measurements, 11 valid closures, best bound 0.4085405. Second: 18 sessions, 41 measurements, 10 closures, best bound 0.4085461. On one 1,920-cell LP, interior point took 18.08 s and simplex 115.24 s (one run each), but inside complete searches warm simplex gave the better bound in all five native comparisons.

**Recheck.** not re-checked; confirmed only that both bounds are below the 0.40863826 already public

**Reading.** The scientific value is superseded by the public witness. One or two sessions per model and task cannot rank models. The solver note is a lesson.

**Open it.** [code](../../experiments/solver_profiles_native_20260909)

### Recovery campaign and the 20-session multimodel calibration

*Evaluation of the agent or its tools · 2026-09-19*

**Question.** Ten-worker test of recovery changes, and four batches of five-model calibration on AR1 and H2 tasks.

**Outcome.** Recovery: 10/10 autonomous closures, 39 valid experiments, 77 complete responses, no truncation, in about 3 min 20 s; 9 autocorrelation searches gave no improvement. Multimodel: 20 sessions, 51 checked measurements, 14 closures, 6 sessions without one, 25 truncated responses in 148 calls.

**Recheck.** Compared with the public version: the multimodel results and both campaign launchers are already public. Recovery figures not re-checked; its tasks and limits differ from the earlier 63.7-hour run, so they are not a before/after measure.

**Open it.** [numerical package](../../release_evidence/runtime/README.md)

### Long-run audit and the September retrospectives

*Negative or bounded result · 2026-09-09 to 2026-09-19*

**Question.** Census of what long unattended runs actually do: two runs of 19.0 and 63.7 hours, and 118 earlier native executions.

**Outcome.** 19.0 h run: 1,395 cycles, 1,473 calls, 924 of 1,170 sandbox executions successful. 63.7 h run: 3,352 cycles, 3,557 calls, of which 1,246 hit the output limit and 614 were transport errors (52.3% lost); 1,213 of 1,340 sandbox executions successful. Three of fifteen tool calls marked successful had returned only 'Unknown ...'. 118 earlier executions: 24 of 36 matrix tasks and 10 of 12 memory tasks solved. The 12 September audit found the 'Millennium' validators accepted unverified output as certificates.

**Recheck.** Read the run totals from summary.json and computed the 52.3%. Did not recount from the raw events or re-verify the two chains; the report says both fail strict verification, for documented reasons.

**Reading.** The clearest evidence of how unreliable long sessions were, and the reason for the later recovery work.

### Withdrawal of unsupported 'Millennium' certificates

*Evaluation of the agent or its tools · 2026-09-12*

**Question.** Repair after the audit, and a provisional relaunch note for ten sessions.

**Outcome.** Six families of old certificates now return unsupported_legacy_certificate instead of a verified status. A Bareiss integer checker validated 376,992 quintuples of a public 36-point set and 237,336 of the local 33-point set. Reported 98 tests passed, 1 skipped. The relaunch note reports no result.

**Recheck.** Not re-run. Confirmed the working core/heartbeat.py also hides five of these tools from the model's automatic tool list.

**Reading.** An important correction worth stating plainly. The geometry checker belongs to another area.

### September native session series and first evidence chain

*Evaluation of the agent or its tools · 2026-09-06 to 2026-09-09*

**Question.** First fully recorded native run (six H2 calculations chosen by the model), then numbered sessions 01-68 used to find and fix runtime faults.

**Outcome.** First chain: 157 events, 6 certificates, 165 causal checks passed; one prediction refuted by the agent's own measurement. Sessions 01-68: 1,464 cycles, 1,677 requests, of which 1,261 complete, 381 incomplete and 35 transport errors.

**Recheck.** not re-checked; figures quoted from the reports

**Reading.** Development history with changing code and criteria, so no overall success rate is meaningful.

### Small unreported runs

*Negative or bounded result · 2026-09-10*

**Question.** One recommendation-resolution run without a report, and four native graph-search sessions.

**Outcome.** Graph search: 4 sessions, 1 search each, target not found in any; both Qwen sessions closed and at least one DeepSeek session did not. Recommendation resolution: only run.py, evidence and result.json exist; I did not open the result.

**Recheck.** Read the first rows of campaign-summary.json only

**Reading.** Too small and undocumented to support a claim.

### September research audit and continuation

*Superseded · 2026-09-06*

**Question.** Audit of project history, an SSH numerical-solver diagnostic and an early autocorrelation bound.

**Outcome.** History: 741 of 1,649 paper drafts (44.9%) repeat four routine titles. SSH: 79 of 1,008 evaluations show more than 10% disagreement between eigen-solvers in single-state localisation, while the projector measure stays stable; 19 non-convergences kept. Autocorrelation: C >= 0.40197195, later replaced.

**Recheck.** not re-checked

**Reading.** The bound is superseded by the public 0.40863826. The report itself cites close prior work for the SSH effect, so it is a diagnostic. SSH evidence belongs to the physics area.
