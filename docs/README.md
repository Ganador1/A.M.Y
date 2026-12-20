# Documentation

Start with the question you have.

| I want to… | Read |
|---|---|
| Understand what A.M.Y is | [Main page](../README.md) |
| Install it and run a first session | [Quick start](../README_PUBLIC.md), then [environment setup](../ENVIRONMENT.md) |
| See what the agent really does, step by step | [Inside a run](INSIDE_A_RUN.md) |
| Know what has been found, and what has not | [Results](RESULTS.md) |
| Look through every experiment, with its failures | [Catalogue of experiments](experiments/CATALOG.md) and [lessons](experiments/LESSONS.md) |
| Check the results on my own computer | [Reproducing](REPRODUCIBILITY.md) |
| Know what the tests cover and how to run them | [Testing](TESTING.md) |
| Understand a term | [Glossary](GLOSSARY.md) |
| Judge how much the evidence proves | [Evidence scope](EVIDENCE.md) |
| Use a scientific tool | [Tool guide](../ATLAS_TOOL_GUIDE.md) and [technical manuals](ENGLISH_MANUALS.md) |
| Find a file | [Project map](PROJECT_MAP.md) |
| Study the architecture-search laboratory | [Evolution protocol](ML_EVOLUTION_STUDY.md) and [first protocol](ML_ARCHITECTURE_LAB.md) |
| Upgrade | [Migration](MIGRATION.md) and [changelog](../CHANGELOG.md) |

## A path for reviewers

1. Run the offline checks: `python3 release_evidence/research_2026/verify.py`. They recompute arrays, graphs, certificates and tables in about a minute.
2. Verify one complete session and read its important cycle, as shown in [Inside a run](INSIDE_A_RUN.md).
3. Compare a claim in [Results](RESULTS.md) with its entry in the [catalogue](experiments/CATALOG.md), which says what was rechecked and what was only read.
4. Look for the weak points listed there. Small samples, time-limited searches and self-declared dates are marked as such.

If you find an error, open an issue with the claim, the file and the command you ran.
