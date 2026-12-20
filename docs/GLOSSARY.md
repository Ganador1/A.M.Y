# Glossary

Terms used in the code, the evidence and the results. The middle column says what a term does **not** mean, because most misunderstandings about this project start there.

## The agent

| Term | Meaning | Not to be confused with | Where |
|---|---|---|---|
| **A.M.Y** | The cognitive runtime: it keeps goals and memory, asks a language model what to do, runs it and records the result | The language model itself, which is an external service you choose | `amy.py`, `core/` |
| **Atlas** | The scientific laboratory A.M.Y calls: about a hundred tools behind a separate worker process | A source of certified results. Each tool declares its evidence grade | `atlas/app/` |
| **Heartbeat** | The main loop. One turn is a *cycle* | A timer | `core/heartbeat.py` |
| **Cycle** | Perceive, attend, think, act, learn | One model call; a cycle may need several | same |
| **Mission** | The research question given to a session | A goal the agent has proven | `config.yaml`, `--goal` |
| **Subgoal** | A step the agent sets for itself. Those that ask for a certificate close only with a verified one | A scientific result | `cognition/goal_stack.py` |
| **Focus** | What the agent attends to in a cycle, chosen among goals, curiosity and memory | | `core/global_workspace.py` |
| **Action** | The decision of a cycle: run an experiment, use a tool, search the literature, think, reflect, write, finish | | `cognition/reasoning.py` |
| **Reflection** | A periodic review of recent work that can open new subgoals | External peer review | `cognition/reflection.py` |
| **Operating contract** | Rules the operator adds to every prompt of a campaign | Enforced limits. A rule written only in a prompt is often ignored; budgets are enforced in code | `heartbeat.operating_contract` |
| **Campaign, cell, worker** | A planned set of sessions; a cell or worker is one of them, with its own memory and output | | `scripts/run/` |
| **Stagnation or repetition guard** | A warning after repeated actions or cycles without verified progress | Proof that the line of work is exhausted | `core/heartbeat.py` |

## Evidence

| Term | Meaning | Not to be confused with | Where |
|---|---|---|---|
| **Event** | One recorded step with its time, kind and content hash | | `core/execution_evidence.py` |
| **Hash (SHA-256)** | A fingerprint of some bytes. Any change gives another one | A signature: it does not say who made it | |
| **Chain** | Events in which each one includes the hash of the one before | | `chain.json` in a trace |
| **Seal** | The closing record: number of events, last hash and the list of stored files | | `seal.json` |
| **Root** | The hash of the seal; one value that stands for the whole session | Proof that the content is true | `ROOTS.json` |
| **Trace** | The readable public version of a sealed run | The complete private archive | [Inside a run](INSIDE_A_RUN.md) |
| **Receipt** | The record of one tool or program execution, with an identifier the agent can cite later | Confirmation of a hypothesis: "success" means the program ended well | `core/runtime_receipts.py` |
| **Provenance** | Input, output, environment and hashes of one experiment | | `core/provenance.py` |
| **Memory checkpoint** | A recorded state of the agent's memory, from which changes can be followed | | `core/memory_checkpoint.py` |
| **Time-stamp** | A statement by an outside service (RFC 3161) or a public ledger (OpenTimestamps) that a hash existed at some time | Proof of authorship or novelty | `core/timestamp.py` |
| **Redacted, exact, hash only** | Status of an item in a public trace | | [Inside a run](INSIDE_A_RUN.md#how-a-cycle-is-recorded) |
| **Replay** | Recomputing a stored result without calling a model | Repeating the whole session, which would give other answers | |

## Claims

| Term | Meaning | Not to be confused with |
|---|---|---|
| **Witness** | An explicit object that proves a bound, such as a graph or an array | Proof that the bound is the best possible |
| **Certificate** | Data that a small program can check to confirm a finite statement | A general theorem |
| **Host verifier** | Ordinary code outside the model that accepts or rejects a witness before it is recorded | The model's own judgement |
| **Frontier board** | A shared list of verified records and dead ends in a campaign | A list of world records |
| **Baseline or state of the art** | The best value known when a campaign was prepared. It goes out of date | The best value today |
| **New-advance label** (`NEW_SOTA_ADVANCE`) | The witness is valid and better than the stored baseline | A new result. Priority still has to be checked |
| **Dead end** | A family of attempts recorded as exhausted. Some are complete searches, others only ran out of time | A proof of impossibility, unless it says so |
| **UNKNOWN** | A solver stopped without an answer | Either "yes" or "no" |
| **Infeasible or UNSAT** | No solution exists for the model that was written down | No solution for the original problem, if the model adds assumptions |
| **Negative result** | A hypothesis that failed, or a family shown to contain nothing better | An unsuccessful project; these are published on purpose |
| **Control** | A case with a known answer, or a deliberately broken one, used to test the checker | |
| **Closure** | A session that ended with a final answer that passed its format and evidence checks | A correct scientific conclusion |

## Mathematics that appears in the results

| Term | Meaning |
|---|---|
| **Covering array CA(N; t, k, v)** | A table with N rows and k columns of v symbols in which every t columns show every combination. Fewer rows is better. Used to design test plans |
| **Strength, t** | How many columns are considered together |
| **Linear map, set cover** | The idea behind most of the arrays: rows come from linear functions, and choosing them becomes a problem of covering a finite list with few sets |
| **Autocorrelation constant** | How evenly a nonnegative function can overlap with its own shifts |
| **Difference basis** | A set of integers whose differences include every number up to some limit |
| **Unit distances** | How many pairs among n points in the plane can be exactly one unit apart |
| **Ramsey number R(a, b)** | The size from which every graph contains a clique of a points or an independent set of b |
| **Van der Waerden number W(2, k)** | The length from which every two-colouring of the integers contains k equally spaced numbers of one colour |
| **LABS** | Sequences of +1 and −1 with low autocorrelation |
| **Stabilizer code [[n, k, d]]** | A quantum code that stores k qubits in n and detects errors on fewer than d |
| **SSH chain** | A simple model of electrons on a chain with alternating bonds, used in topology |
| **RHF/STO-3G** | A basic quantum-chemistry approximation. Its energies are consistent within the model, not measurements |

## Tools often mentioned

| Term | Meaning |
|---|---|
| **SAT, CP-SAT, MILP, SMT** | Families of exact solvers for logical, integer and mixed constraints |
| **Simulated annealing, tabu search** | Search methods that improve a candidate step by step. They can find solutions; they cannot prove that none exists |
| **Lean, Mathlib** | A proof assistant and its library. It checks a proof of the statement as written, so the statement must be read too |
| **Sandbox** | The isolated place where generated code runs. Use Docker; the subprocess mode is a guard, not a security boundary |
