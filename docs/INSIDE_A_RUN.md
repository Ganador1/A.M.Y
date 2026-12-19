# Inside a run: how to open the black box

A result such as "the agent found an array with 120 rows" is easy to state and hard to judge. This page shows how to see what the agent was told, what it answered, which code it ran, what came back, and who decided that the result was valid. Nine complete sessions are published for that purpose, including failures.

## Read one in five minutes

You need Python 3.13 and a clone of the repository. No packages, API key or network.

```bash
# 1. The whole session, one line per cycle
python scripts/verify/public_trace.py show release_evidence/traces/covering_array_120_found

# 2. What the agent was told before it started: configuration and first prompt
python scripts/verify/public_trace.py show release_evidence/traces/covering_array_120_found --cycle 0 --full

# 3. The cycle where the idea appears
python scripts/verify/public_trace.py show release_evidence/traces/covering_array_120_found --cycle 41 --full

# 4. Check that nothing was removed or changed since the session was sealed
python scripts/verify/public_trace.py verify release_evidence/traces/covering_array_120_found \
  --root 357ad7919b460e0527faa4dd65905d5a3ea148e56b4ad14e1ec1011cff279843
```

In a browser, open the [timeline](../release_evidence/traces/covering_array_120_found/TIMELINE.md) instead of step 1.

## What you will see in that session

The task was to find a covering array smaller than the best one listed, for any of four sizes.

- **Cycles 2 to 40** are mostly failures. The agent works on ternary arrays with 17 and 22 columns, tries cyclic symmetry, SAT models, difference arrays and local search, and does not beat the table. It reproduces one known array.
- **Cycle 41** changes the problem. Its answer notes that the size with 15 columns and 4 symbols has not been touched and that 15 = 2⁴ − 1, so the columns can be the nonzero vectors of a binary space. It then reduces the search to choosing at most 30 of 256 linear maps so that 560 conditions hold. It runs a solver and writes an array of 120 rows; the table had 124.
- **The host verifier**, which is ordinary code outside the model, reads the file and checks every triple of columns before the record is accepted.
- **Cycles 42 to 55** do not improve it, and the session closes with a list of open questions.

`reasoning_cycle_041.txt` is the reasoning text that the model returned for that cycle. It is long, hesitant and full of discarded ideas. It is what the provider sent, not a verified explanation of how the model reached its answer.

Then compare [the same task repeated](../release_evidence/traces/covering_array_replicate_without_idea/TIMELINE.md): 109 cycles, and the idea never appears.

## The published sessions

| Trace | Why it is here |
|---|---|
| `covering_array_120_found` | The agent finds the linear-map idea |
| `covering_array_55_found` | Two hours of annealing, two row deletions and one exact column extension lead to CA(55; 3, 18, 3) (cycles 36, 39, 40 and 48) |
| `covering_array_112x17_found` | A solver adds a column to a known array (cycle 35). The agent did not notice that this size also beat the table |
| `covering_array_replicate_without_idea` | Same task, model and limits as the first; no improvement |
| `quantum_codes_exclusions` | Complete searches in symmetric families that find nothing better |
| `reflection_guard_old_rule`, `reflection_guard_new_rule` | One pair of the comparison behind a change in the main loop |
| `ten_agent_hour_worker` | A full hour with checked tools |
| `stalled_worker_glm` | A model that returns incomplete answers until the loop stops it |

## How a cycle is recorded

```text
perceive → attend → think → act → learn          (reflection runs from time to time)
              │       │      │      │
              focus   │      │      claims, goals, memory checkpoint
                      │      program or tool: input, output, errors
                      prompt sent, answer received, decision parsed
```

Each arrow leaves an event. An event holds the time, its kind, the part of the program that wrote it, the hash of its content and **the hash of the previous event**. When the session ends, the seal lists every stored file and gets one final hash, the *root*. Change, remove or reorder anything and the root no longer matches.

| File | What it holds |
|---|---|
| `TIMELINE.md` | One shortened line per cycle |
| `trace.json` | Complete visible answers with their code, tool inputs and outputs, program output, verifier decisions and reflections |
| `chain.json` | Every event and the seal. `verify` rebuilds all of them and recomputes the root |
| `reasoning_cycle_NNN.txt` | Reasoning text returned by the model, for a few important cycles |

Items in `trace.json` carry a status:

- **exact**: the text hashes to the value in the sealed chain.
- **redacted**: a private path, name or address was replaced, so the hash is listed but cannot be recomputed from the public text.
- **hash_only**: the content is elsewhere (executed code is inside the model's answer) and only its hash is given.

## What this does and does not show

It shows that the records have not changed since sealing and lets you judge every step for yourself. It does **not** show that a claim is true, that a result is new, that the provider ran the model it names, or that uninstrumented code behaved well. The roots were written to campaign files outside each session, and they are listed in [`ROOTS.json`](../release_evidence/traces/ROOTS.json); the project kept both, so an outsider cannot rule out that both were replaced together.

Validity comes from somewhere else: the arrays, graphs and certificates are checked again by [independent programs](../release_evidence/research_2026/README.md) that know nothing about the agent.

## Do the same with your own runs

Evidence is on by default (`evidence.enabled: true`). Each run writes a folder under `data/execution_evidence/`.

```bash
# Check a local run; take the expected root from a copy you keep elsewhere
python scripts/verify/verify_execution_run.py data/execution_evidence/run_... --expected-root ROOT

# Produce a shareable trace; names.json is a local list of words to remove, never publish it
python scripts/verify/public_trace.py export data/execution_evidence/run_... my_trace \
  --root ROOT --identifiers names.json --thinking 12,13
```

The exporter refuses a run whose seal does not verify. It replaces home folders, volumes, e-mail addresses, known credential patterns and the words you list. Read the result before you publish it: no filter knows everything that is private to you.

See also the [glossary](GLOSSARY.md), [what the evidence establishes](EVIDENCE.md) and the [catalogue of experiments](experiments/CATALOG.md).
