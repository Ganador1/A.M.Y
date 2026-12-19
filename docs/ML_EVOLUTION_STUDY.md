# Persistent architecture evolution v4, 2026-09-23

This revision follows an incomplete two-hour v3 campaign: 36 adaptive screenings and six
confirmations completed, but a monolithic finalization timed out after four of six random
confirmations. No held-out test result was obtained. This revision keeps those artifacts intact.

The preceding native AMY experiment ended after 20 proposals because its operating contract
required exactly four proposals per family and immediate finalization. It completed 26 cycles
in 840.648 seconds, below its 64-cycle/40-minute ceiling. This is not evidence of model resignation.
The fixed grammar and ten-epoch budget also limited the hypotheses it could investigate.

## Primary literature and what is adopted

- [AlphaEvolve, Novikov et al. (2025), sections 2.2–2.5](https://arxiv.org/html/2506.13131v1):
  evaluated candidates feed a program database; diverse exemplars and evaluation cascades guide
  further mutations. Here: persistent measured archive, parameter/depth cells and staged training.
  We do not reproduce its distributed island model or unrestricted code editing.
- [EvoPrompting, Chen et al. (2023)](https://arxiv.org/abs/2302.14838): language models act as
  mutation/crossover operators in architecture evolution, combined with soft prompt tuning.
  Here: measured parents and graph mutations/crossovers; no model or soft-prompt training.
- [Evolved Transformer, So et al. (2019)](https://arxiv.org/abs/1901.11117) and
  [Google's explanation](https://research.google/blog/applying-automl-to-transformer-architectures/):
  warm starting and Progressive Dynamic Hurdles allocate more training to promising candidates.
  Here: a warm-start graph and two fixed training stages; not an implementation of their PDH algorithm.
- [AutoML-Zero, Real et al. (2020)](https://research.google/blog/automl-zero-evolving-code-that-learns/):
  evolves learning programs built from elementary mathematical operations. Its representational
  freedom exceeds this tool's trusted neural operators. We explicitly retain that limitation.
- [ASI-Arch, Liu et al. (2025)](https://arxiv.org/abs/2507.18074): the authors report 1,773 experiments
  using over 20,000 GPU hours. This is not a Google project and its claims are not independently
  reproduced here. That scale must not be conflated with a local image-classification pilot.

## Preregistered pilot

DeepSeek v4.1 Flash is the only LLM. AMY's native heartbeat calls its persistent Atlas worker.
The operator implements training, operators, references, evaluation and this contract before launch.
AMY chooses candidate graphs, rationales, parents, adaptations and six promotions without subsequent
scientific hints. Model-generated Python is not executed. No discoveries are assumed.

Graphs have 2–6 nodes with configurable convolution, depthwise separable convolution, pointwise
convolution or local averaging; acyclic edges, projected addition or concatenation, pooling,
normalization, channels, activation and spatial/global heads can change. All nodes must contribute.
The grammar is broader than the preceding family grids but remains human-defined. Both search arms
are restricted to 12 million Conv/Linear multiply-accumulates per image and 250,000 parameters.
`profile` returns the exact floor-rounded grids and compute proxy. The MAC count excludes pooling,
normalization and activation work; it is not a wall-time guarantee. It is independently tested
against PyTorch forward hooks. This changes the search space relative to v3.

Screen 36–48 distinct graphs on 3,000 images for six epochs with seed 17. Train six selected graphs
from scratch for 24 epochs on 6,000 images with seeds 17, 29 and 43. Promotion feedback is available
during search. At least 24 proposals must cite measured parents, with lineage depth >=3. These links
prove recorded ancestry, not that the rationale accurately describes inheritance or causal effects.
Stop at 48 successful screenings, or after the minimum when ten successive proposals fail to improve
the running screening best by 0.2 percentage points. Six promotions are required for finalization.
This is a finite pilot; it cannot prove the search space exhausted or discovery impossible.

The archive retains all results and exposes a compact selection of diverse elites and recent trials.
Duplicate graphs reuse evidence. Failures are retained and native receipts mark tool rejection as
unsuccessful. Geometry rejections and duplicates do not count as distinct trained proposals;
they consume native cycles and, when chosen by the model, provider calls. Successful screenings
remain capped at 48. Runtime is bounded by 180 minutes, 200 heartbeat cycles and 260 provider attempts.
The final 90 minutes are reserved for controls. Admission allows a conservative 120 seconds per
screen, 600 for baseline setup and 1,200 per three-seed confirmation before entering that reserve.
Each native training request has a 1,200-second timeout; the campaign stops with 150 seconds' grace.

A random graph comparator receives the same successful screening count and six confirmations of its
highest proxy scores. This compares two complete search policies with equal example-epochs, not equal
FLOPs, time or model-call cost. Adaptive promotion differs from automatic random-arm promotion.
Two controls (prior MLP and prior winning CNN) receive the same confirmation schedule; CNN is primary.
Validation chooses each arm's confirmed winner; an irreversible lock precedes test inference.
`finalize` now only locks selection and registers the random designs. Each `advance` runs one
prescribed control trial, returns its metrics and artifact hashes, and persists its progress.
The final advance evaluates the held-out subset. After lock, no new proposals/promotions are allowed.
AMY cannot choose random designs or reorder their promotions. Status and the current-state context
distinguish completed, partial and pending work; a timeout never implies that no experiment ran.

An interrupted training call is not restarted. Its next status request returns a sealed incomplete
terminal receipt with counts derived from saved results. An exact incomplete quantitative summary
can pass the session validator without test metrics. Completed and incomplete seals are distinct.
The validator rejects unknown nested experiment references but does not certify arbitrary prose.
Every decision and reflection receives a deterministic current-state table recorded in native
evidence, including remaining promotions and actual validation-stage results.

All 6,000 training, 1,000 validation and 2,000 test images exclude BOTH preceding study subsets.
Official dataset archives are unchanged and checked against published MD5 and recorded SHA-256.
Proxy training is a balanced subset of the 6,000 training images. Pixel scaling is fixed /255.
Test is official-test data disjoint from the preceding 4,000 reserved test images, but still Fashion-MNIST;
this is not transfer to an independent dataset. No augmentation or optimizer search is performed.

Native event seals, frozen source hashes, graph requests/parents, dataset indices, training curves,
weights and raw validation/test predictions are retained. Offline verification replays predictions
and selected training runs. These checks do not certify scientific novelty, all narrative claims,
remote provider model identity, or independent timestamped provenance.

## Execution and verification

Preparation copies the recorded sources into `RUN/frozen-source`. Execute the launcher from that
copy, with `AMY_ATLAS_PYTHON` pointing to the installed ML interpreter and `AMY_ML_DATA_ROOT` to the
verified public Fashion-MNIST archives. Credentials are supplied only through the environment.
No edits or scientific steering are permitted after launch. The frozen launcher provides
`verify-sources`, and `scripts/verify/verify_ml_architecture_lab.py RUN/lab --retrain` verifies
either a completed seal or an explicit incomplete seal. The latter does not finish pending work.
Reports must distinguish the operator's preflight and offline replays from AMY's experiments.
