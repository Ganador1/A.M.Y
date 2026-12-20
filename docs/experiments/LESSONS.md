# What the experiments taught us about the agent

Findings from the same archive, grouped by area. Most come from a few sessions, so they describe what happened rather than a general law. The [catalogue](CATALOG.md) has the numbers behind them.


## Mathematics: optimisation, geometry and number theory

- A closing check that validates citations and predictions can still accept a wrong comparison: session 65 named the weaker witness as best. The next lab computed the ranking from exact fractions and required the closing text to match it.
- Tool schemas with a root-level oneOf coincided with empty or invented arguments: 0 of 6 sessions ran an experiment. With an explicit object schema and clearer instructions, 4 of 6 closed. Both changed together, so the cause is not isolated.
- A limited context view was associated with repeated work: GLM 5.3 Flash re-ran three certified queries whose receipts were no longer visible, then ran out of budget. A compact receipt catalogue was prototyped offline.
- Raising the output budget did not fix empty answers from DeepSeek V4 Flash: 65,536 tokens all went to thinking. A second short call without thinking recovered the structured answer.
- The Z3 adapter expected the result on the first line and failed when 'unsupported' came before 'unknown'; the parser now extracts exactly one valid result token.
- Repeatedly copying whole HiGHS arrays made test runs take about 84 s; reading each array once cut that to about 1.5 s. The slow version was never used for a search.
- Search archives can collapse onto one family, so 'completed without improvement' is not evidence against the full space; three August reports were corrected for this.
- Caching cofactors gave 5.5x to 6.0x on static exact queries but only 1.4x to 1.8x on the whole repair loop.
- Tool use varied widely under the same 40-cycle limit: from 1 to 39 experiments per cell.

## Combinatorics and codes (December campaigns)

- Pinned best-known values go stale: the C7 result was labelled a record although the same bound had been published four months earlier. A dated priority check is needed before any 'advance' label.
- Lean proofs that use native_decide depend on extra compiler axioms; print the axioms and do not claim 'zero custom axioms'.
- Several python-sat solvers (CaDiCaL, Kissat, Lingeling) ignore interrupt(), so time limits never fired; solving in a child process that is killed at the deadline fixes it.
- A verifier reads only where the contract tells the model to write: run-03 wrote witnesses to the workspace and the host saw none of them, including two that matched published bounds.
- Freezing the source tree and keeping seal roots outside the run works: run-04 and run-05 verify 10/10 each. Run-01 lost 9 of 10 seals because code was edited during the run.
- Simultaneous requests on one provider key hung until the client timeout; streaming with first-byte and idle timeouts plus retries removed the failures from run-02 on.
- Store every parameter the verifier needs: cage witnesses were saved without 'k' and cannot be replayed.
- Positive controls caught wrong encodings: the sorting-network cell discarded its own UNSAT results after a control with a known solution failed.
- With long hidden thinking, a 16k token budget often returns empty text.

## Formal proofs, physics and biology

- Earlier versions of `lean4_prove_certificate` lacked checks for custom axioms, vacuous redefinitions, tautological premises and a missing named declaration; these guards were added in 1.3.0 (`atlas/app/millennium_tools.py`).
- Matching a theorem by name is not enough: a receipt says 'main: PROVEN' for a statement weaker than the target. Compare the full statement.
- Running several cells in one process appears to send their receipts to one folder: cells 01-08 of phase 2 hold no Lean receipts and cell-10-phase2 holds 1,616 on mixed topics. Use one process per cell.
- A second kernel alone does not confirm the intended theorem: in the controls nanoda accepted a valid proof of a changed statement and an export with the target omitted; the statement comparison rejected both.
- Models left failed predictions out of their conclusions until a typed ledger required them.
- An auditor accepted a wrong finite value when its own target overflowed, because it compared infinity with infinity. Both values must be finite.
- Removing an already used one-time action from the offered tools cut calls from 6 to 4 in a four-session pilot.
- Giving a decimal form beside an exact fraction coincided with the only two fully correct H2 sessions out of four; one session per arm, so suggestive only.
- Correct receipts do not validate a conclusion: one model cited ten correct values and stated a general family that contradicts them.

## How the agent behaves

- A repetition guard that fired on every repeated cycle multiplied model calls; firing once per streak cut calls 78 to 54 with the same task result (2+2 sessions).
- A thinking model needs room for reflection: 2048 tokens truncated 2/2 reflections, 4096 completed 2/2.
- The action format can decide whether a model works at all: glm-5.3 closed 2/2 sessions with native tool calls and 0/2 with compact JSON.
- Keeping an index of earlier receipts in the prompt avoided lost-reference errors (6/6 against 4/6 solved).
- Adding a persistent list of failures did not improve closure (4/6 in both arms).
- Small gains from architecture search need a fixed replication: +0.15 pp in the pilot became +0.36 pp with a 95% interval of [-0.30, +1.02] over ten pairs.
- Goals must be in the selection rule, not only in the prompt: an 'efficiency' search chose a 101,594-parameter model over a 67,306-parameter reference because only accuracy was scored.
- Literature receipt IDs were dropped between an action and the next prompt, which blocked two runs (180 and 240 cycles, no architecture evaluated). Fixed in 1.3.0 (`core/heartbeat.py` keeps `literature_receipt_id`, covered by `tests/test_ml_mission_limits.py`).
- A preflight must use the same path as production: the direct tool preflight passed while the full loop lost the ID.
- A hidden default of 150 cycles per mission ended a run configured for 200; the default is still in `core/heartbeat.py` line 682 (`max_cycles_per_domain_mission`, deferred when `require_session_synthesis_validation` is enabled).
- Closing rules must allow an honest incomplete ending: one session that could no longer meet its rule tried to finish 164 times.
- Limits written only in the prompt are not followed: all eight literature sessions exceeded the 2-6 search instruction (8 to 21 searches).
- Automatic mission changes took agents outside their tools: 98 of 110 out-of-scope requests came after one.
- A correct calculation does not certify the model's conclusion: one agent kept claiming oscillations that its own verified data contradicted.
- Process status is not success: in the ten-agent run, six sessions stopped by invalid decisions still showed exit code 0 and 'completed'.
- Long runs lost about half their calls: 1,246 truncations and 614 transport errors in 3,557 calls over 63.7 hours. Streaming with stall detection and retries was added later, with no measured before/after found.
- Self-declared 'verified' flags are worthless without a contract: 1,258 'discoveries', 1,233 of them about P vs NP, became 0 record improvements in a stricter 200-call rerun.
- Certificate labels were withdrawn from six 'Millennium' tool families that had no independent check.
- Some services returned made-up numbers: random scores in hyperparameter search and p = 0.05 placeholders. Present in 1.1.0rc1 and earlier; corrected in 1.3.0.
- A timeout must not erase partial work: the sandbox now keeps output and candidate files from killed scripts; a code comment says about 60 timed-out searches had lost theirs.
- Several SAT solvers ignore interrupt(), so time limits are now enforced by killing a child process.
- A faster LP solve did not mean a better search: interior point won one isolated LP, while warm simplex gave the better bound in all five native comparisons.
