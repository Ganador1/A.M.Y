> Historical v2 protocol. The current experimental tool uses the [v3 evolution protocol](ML_EVOLUTION_STUDY.md). Prior campaign artifacts and frozen source remain in their original campaign directories.

# Expanded real ML architecture laboratory

The native AMY loop chooses **20 architectures: four in each of five families**.
Only `deepseek-v4.1-flash` is used, including reflection. Atlas trains real PyTorch
models, returns validation measurements, and retains weights, curves and failures.
This profile explores small variants of established architectures, not new primitives.

## Families and controls

- `mlp`: one to three dense layers; plain, residual or learned gated blocks;
  optional LayerNorm, ReLU/GELU/SiLU/tanh, dropout.
- `cnn`: two or three convolution stages, optional one-group GroupNorm, activation,
  max-pooling and dropout, followed by 2x2 adaptive pooling and a linear classifier.
- `separable_cnn`: depthwise spatial convolution followed by pointwise convolution,
  with the same stage and head structure as CNN.
- `mixer`: nonoverlapping patch projection, residual pre-normalized token and
  channel MLPs, mean pooling and a classifier. Inspired by MLP-Mixer.
- `transformer`: patch projection, learned positions, independently initialized
  pre-normalized Transformer encoder blocks, mean pooling and a classifier.
  Inspired by vision Transformers; this is not a reproduction of a large ViT.

`status` returns the exact grammar and remaining family quotas. Parameter limit:
250,000. Four random proposals per family provide a balanced comparator. Random
sampling independently draws each hyperparameter, rejects invalid/duplicate
configurations and excludes the baseline. It is not uniform over all possible
networks. Overlap between the adaptive and random arms is permitted.

The reference is a plain MLP with two 64-unit ReLU layers, LayerNorm and no dropout.
It carries forward the useful reference configuration from the separate Digits
pilot, without reusing that pilot's dataset or test results.

## Fixed training protocol

Fashion-MNIST official archives are downloaded separately and checked against
published MD5 values; SHA-256 hashes are also recorded and frozen. A deterministic,
balanced subset supplies 3,000 training and 1,000 validation images from the official
training archive, and 2,000 test images from the distinct official test archive.
Subset seed: 9023926. Pixels are divided by 255 without fitted preprocessing.

Each architecture receives seeds 17, 29 and 43; 10 epochs; batch size 128; AdamW
with learning rate 0.001 and weight decay 0.0001; one CPU thread; deterministic
PyTorch operations. Batch-order randomness is separate from model initialization.
Final-epoch weights are used. No early stopping or hidden optimizer search occurs.

Selection uses mean validation accuracy, then fewer parameters, then trial ID.
After the 20 agent proposals, `finalize` irreversibly locks that arm's selections,
trains the 20 random controls, locks their selections, then evaluates the reference
and each arm's five family winners on test. The global winner remains selected by
validation, not by comparing the newly revealed test outcomes. No training is
allowed after selection is locked. Failed finalization is preserved, not resumed.

Ten epochs and limited data can undertrain particular families. Equal epochs,
seeds and trial counts do not equalize FLOPs, wall-clock time or parameter counts.
Family comparisons, especially across multiple selected winners, are exploratory.
This is not a full Fashion-MNIST benchmark or an independent replication of the
search algorithm across many runs. The public test images are methodologically
held out through the tool API; they are not secret data.

## Reproduce from this checkout

Install normal AMY dependencies and `requirements-ml-lab.txt` in the Atlas Python
(Python 3.13, PyTorch 2.9.0 was used). Export the existing Ollama credentials without
including them in artifacts or version control. Then:

```bash
python scripts/run/prepare_fashion_mnist.py /absolute/path/to/fashion-data
export AMY_ML_DATA_ROOT=/absolute/path/to/fashion-data
export AMY_ATLAS_PYTHON=/absolute/path/to/atlas/python
python scripts/run/run_ml_architecture_study.py preflight /absolute/path/to/new-preflight
python scripts/run/run_ml_architecture_study.py prepare /absolute/path/to/new-study
python scripts/run/run_ml_architecture_study.py execute /absolute/path/to/new-study
"$AMY_ATLAS_PYTHON" scripts/verify/verify_ml_architecture_lab.py /absolute/path/to/new-study/lab --retrain
python scripts/run/run_ml_architecture_study.py verify-sources /absolute/path/to/new-study
```

Use a fresh directory for every study. `prepare` pins source and archive hashes;
`execute` invokes `AMY.start()` with fresh memory and a persistent operating contract.
Limits: 64 cognitive cycles, 80 transport attempts and 40 minutes, with a bounded
shutdown grace. The final control-arm call has a 20-minute tool timeout within that
wall-clock envelope. The launcher supplies no architecture choices during the run.

The registered tool name is `ml_architecture_lab`; domain `mathematics` preserves
compatibility with the current AMY domain vocabulary. Operations: `status`,
`baseline`, `evaluate` (also requires `architecture` and `rationale`), `finalize`.
The operator sets `AMY_ML_LAB_ROOT`; the model cannot provide output paths or code.
A duplicate architecture returns cached results without consuming another trial.

## Evidence and interpretation

Retained evidence includes dataset bytes and original archive indices, protocol,
versions, all proposals, training curves, logits, NumPy weights, selection records,
failures, a chained journal and a sealed file manifest. Native AMY additionally
retains model transport, decisions, reflection, tool inputs/outputs and experiment
IDs. The final tool receipt binds the laboratory seal by hash.

The verifier checks split isolation, source identity, family quotas, selections,
metrics and prediction replay. `--retrain` repeats the reference and the global
adaptive winner with all three seeds. Model replay shares the constructor; metric
recomputation is separate. These are local reproducibility checks, not external
attestation, complete independent reimplementation or proof of novelty.

AMY's final `quantitative_summary` must match the measured selection, test scores
and differences in percentage points. Incorrect arithmetic, fabricated winners
and novelty assertions are rejected before session closure. This validates the
structured numbers only: free prose and causal interpretations still need review.

The earlier Digits study and its original code remain preserved in their separate
study directory. Results from the two datasets must not be compared as if they
measured the same task. Internal runtime artifacts can contain local paths; review
privacy before exporting raw evidence. Existing legacy ML services are not used
or certified by this tool.

## Primary sources

- [Fashion-MNIST data, checksums and license](https://github.com/zalandoresearch/fashion-mnist).
- [PyTorch 2.9 reproducibility](https://docs.pytorch.org/docs/2.9/notes/randomness.html).
- [PyTorch Conv2d and grouped/depthwise convolution](https://docs.pytorch.org/docs/2.9/generated/torch.nn.Conv2d.html).
- [MLP-Mixer](https://arxiv.org/abs/2105.01601).
- [Vision Transformer](https://arxiv.org/abs/2010.11929).
- [Random Search and Reproducibility for NAS](https://arxiv.org/abs/1902.07638).

Consulted 2026-09-23.
