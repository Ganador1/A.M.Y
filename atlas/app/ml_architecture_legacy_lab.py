"""Bounded, real CPU architecture search. No model-generated code is executed.

The agent chooses compositions of existing blocks, not new PyTorch primitives.
The final test partition stays behind a one-way selection barrier. Artifacts are
local audit evidence, not a proof of novelty or a cryptographic remote attestation.
Heavy dependencies are imported only when the tool is invoked.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import time

from .ml_architecture_models import BASELINE, SPACE, FAMILIES, build_model, validate_architecture, random_architectures
from .ml_fashion_data import dataset, source_manifest, origin_indices

SCHEMA = "amy.ml_architecture_lab.v2"
PROTOCOL = {"schema": SCHEMA, "dataset": "Fashion-MNIST balanced subset",
            "split": "3000 official-training train / 1000 official-training validation / 2000 official-test",
            "scaling": "fixed division by 255", "subset_seed": 9023926,
            "seeds": [17, 29, 43], "epochs": 10, "batch_size": 128,
            "optimizer": "AdamW", "learning_rate": 0.001, "weight_decay": 0.0001,
            "adaptive_trials": 20, "random_trials": 20, "trials_per_family": 4, "random_seed": 73022,
            "max_parameters": 250000, "device": "cpu", "torch_threads": 1,
            "selection": "highest mean validation accuracy, then fewer parameters, then trial ID",
            "test_selection": "baseline plus validation winner of each family in each search arm",
            "budget_unit": "same epochs and training seeds per candidate; compute time may differ",
            "baseline": BASELINE}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(canonical(value) + b"\n")
    tmp.replace(path)


def read_json(path):
    return json.loads(Path(path).read_bytes())


def metrics(logits, labels):
    import numpy as np
    shifted = logits.astype(np.float64) - logits.max(axis=1, keepdims=True)
    log_probs = shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))
    return {"accuracy": float(np.mean(logits.argmax(axis=1) == labels)),
            "cross_entropy": float(-log_probs[np.arange(len(labels)), labels].mean())}


def train_seed(architecture, seed, x, y, train, validation, *, epochs=None):
    import numpy as np
    import torch
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    model = build_model(architecture)
    optimizer = torch.optim.AdamW(model.parameters(), lr=PROTOCOL["learning_rate"],
                                 weight_decay=PROTOCOL["weight_decay"])
    # Data order has its own generator: changing the parameter count cannot change batches.
    generator = torch.Generator().manual_seed(seed + 10000)
    tx, ty = torch.from_numpy(x[train]), torch.from_numpy(y[train])
    vx = torch.from_numpy(x[validation])
    curves = []
    for epoch in range(PROTOCOL["epochs"] if epochs is None else epochs):
        model.train()
        order = torch.randperm(len(train), generator=generator)
        total = 0.0
        for batch in order.split(PROTOCOL["batch_size"]):
            optimizer.zero_grad(set_to_none=True)
            loss = torch.nn.functional.cross_entropy(model(tx[batch]), ty[batch])
            if not torch.isfinite(loss):
                raise ValueError("non-finite training loss")
            loss.backward()
            optimizer.step()
            total += loss.item() * len(batch)
        model.eval()
        with torch.no_grad():
            validation_logits = model(vx).numpy()
        curves.append({"epoch": epoch + 1, "training_loss": total / len(train),
                       "validation": metrics(validation_logits, y[validation])})
    return model, validation_logits, curves


def _trial(root, trial_id, architecture, rationale, group):
    import numpy as np
    x, y, train, validation, _ = dataset()  # no test predictions during search
    folder = root / "trials" / trial_id
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / "request.json", {"architecture": architecture, "rationale": rationale, "group": group})
    started = time.monotonic()
    scores = []
    for seed in PROTOCOL["seeds"]:
        model, logits, curves = train_seed(architecture, seed, x, y, train, validation)
        np.savez_compressed(folder / f"weights-{seed}.npz",
                            **{k: v.detach().numpy() for k, v in model.state_dict().items()})
        np.savez_compressed(folder / f"validation-{seed}.npz", logits=logits, labels=y[validation], indices=validation)
        write_json(folder / f"curve-{seed}.json", curves)
        scores.append({"seed": seed, **metrics(logits, y[validation])})
    result = {"id": trial_id, "group": group, "architecture": architecture,
              "parameters": sum(p.numel() for p in model.parameters()),
              "validation": scores, "mean_validation_accuracy": float(np.mean([s["accuracy"] for s in scores])),
              "elapsed_seconds": time.monotonic() - started, "rationale": rationale}
    result["artifacts_sha256"] = {p.name: digest(p) for p in sorted(folder.iterdir()) if p.is_file()}
    write_json(folder / "result.json", result)
    return result


def _winner(trials):
    return sorted(trials, key=lambda t: (-t["mean_validation_accuracy"], t["parameters"], t["id"]))[0]


def _random_architectures():
    return random_architectures(PROTOCOL["random_seed"], PROTOCOL["trials_per_family"])


def _initialize(root):
    import numpy as np
    import sklearn
    import torch
    root.mkdir(parents=True, exist_ok=True)
    if (root / "state.json").exists():
        if read_json(root / "protocol.json") != PROTOCOL:
            raise ValueError("stored protocol differs from this frozen implementation")
        return
    if (root / "protocol.json").exists():
        raise ValueError("incomplete initialization; preserve this directory and use a fresh laboratory")
    write_json(root / "protocol.json", PROTOCOL)
    write_json(root / "data-sources.json", source_manifest())
    write_json(root / "data-origin.json", origin_indices())
    x, y, train, validation, test = dataset()
    np.savez_compressed(root / "dataset.npz", x=x, y=y, train=train, validation=validation, test=test)
    write_json(root / "environment.json", {"torch": torch.__version__, "numpy": np.__version__,
                                           "sklearn": sklearn.__version__, "device": "cpu"})
    write_json(root / "state.json", {"phase": "search", "trials": [], "attempts": 0, "baseline": None})


def _status(root, state):
    return {"schema": SCHEMA, "phase": state["phase"], "protocol": PROTOCOL, "space": SPACE,
            "baseline": state["baseline"], "trials": state["trials"],
            "remaining_trials": PROTOCOL["adaptive_trials"] - state["attempts"],
            "remaining_by_family": {f: PROTOCOL["trials_per_family"] - sum(t["architecture"]["family"] == f for t in state["trials"]) for f in FAMILIES},
            "test_access": "available only after irreversible finalize; no further proposals then",
            **({"final": read_json(root / "final.json")} if (root / "final.json").exists() else {})}


def _finalize(root, state):
    import numpy as np
    import torch
    if not state["baseline"] or len(state["trials"]) != PROTOCOL["adaptive_trials"]:
        raise ValueError("finalize requires baseline and twenty successful distinct proposals, four per family")
    # Write selection before any control-arm training or test access. Failure cannot reopen search.
    selected = _winner(state["trials"])
    adaptive_family = [_winner([t for t in state["trials"] if t["architecture"]["family"] == f]) for f in FAMILIES]
    state.update(phase="locked", selected=selected["id"])
    write_json(root / "state.json", state)
    write_json(root / "selection.json", {"selected": selected["id"], "rule": PROTOCOL["selection"],
                                        "candidates": [t["id"] for t in state["trials"]], "family_winners": [t["id"] for t in adaptive_family]})
    random_trials = [_trial(root, f"random-{i+1:02}", a, "Preregistered family-balanced random comparator", "random")
                     for i, a in enumerate(_random_architectures())]
    random_best = _winner(random_trials)
    random_family = [_winner([t for t in random_trials if t["architecture"]["family"] == f]) for f in FAMILIES]
    write_json(root / "random-selection.json", {"selected": random_best["id"], "trials": random_trials,
                                               "family_winners": [t["id"] for t in random_family]})
    x, y, _, _, test = dataset()
    outcomes = []
    for trial in (state["baseline"], *adaptive_family, *random_family):
        scores = []
        for seed in PROTOCOL["seeds"]:
            model = build_model(trial["architecture"])
            with np.load(root / "trials" / trial["id"] / f"weights-{seed}.npz", allow_pickle=False) as weights:
                model.load_state_dict({k: torch.from_numpy(weights[k].copy()) for k in weights.files})
            model.eval()
            with torch.no_grad():
                logits = model(torch.from_numpy(x[test])).numpy()
            np.savez_compressed(root / "trials" / trial["id"] / f"test-{seed}.npz",
                                logits=logits, labels=y[test], indices=test)
            scores.append({"seed": seed, **metrics(logits, y[test])})
        outcomes.append({"id": trial["id"], "group": trial["group"], "architecture": trial["architecture"],
                         "parameters": trial["parameters"], "test": scores,
                         "mean_test_accuracy": float(np.mean([s["accuracy"] for s in scores]))})
    by_id = {o["id"]: o for o in outcomes}
    quantitative = {"selected": selected["id"], "test_accuracy": by_id[selected["id"]]["mean_test_accuracy"],
                    "gain_over_baseline_pp": 100 * (by_id[selected["id"]]["mean_test_accuracy"] - by_id["baseline"]["mean_test_accuracy"]),
                    "random_selected": random_best["id"], "random_test_accuracy": by_id[random_best["id"]]["mean_test_accuracy"],
                    "gain_over_random_pp": 100 * (by_id[selected["id"]]["mean_test_accuracy"] - by_id[random_best["id"]]["mean_test_accuracy"]),
                    "novelty_claimed": False}
    final = {"quantitative_summary": quantitative, "schema": SCHEMA, "status": "completed", "selected": selected["id"], "outcomes": outcomes,
             "random_trials": random_trials, "test_samples": len(test), "seeds": PROTOCOL["seeds"],
             "interpretation_verified": False, "novelty_verified": False,
             "limitations": ["One 3000-example training subset; not a full Fashion-MNIST benchmark. Test partition is public but not used in this search.",
                             "Three paired training seeds; a single search per method cannot rank search algorithms.",
                             "Small variants inspired by existing MLP/CNN/Mixer/Transformer families; no new primitive or literature novelty established.",
                             "Equal epochs and trial counts, not equal parameter counts or FLOPs.",
                             "Local hashes and replay do not establish independent timestamped attestation."]}
    write_json(root / "final.json", final)
    state["phase"] = "finalized"
    write_json(root / "state.json", state)
    return final


def _journal(root, event, **fields):
    path = root / "events.jsonl"
    previous = json.loads(path.read_bytes().splitlines()[-1])["sha256"] if path.exists() else ""
    row = {"event": event, "utc": datetime.now(timezone.utc).isoformat(), "previous_sha256": previous, **fields}
    row["sha256"] = hashlib.sha256(canonical(row)).hexdigest()
    with path.open("ab") as stream:
        stream.write(canonical(row) + b"\n")


@contextmanager
def _locked(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("a") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def execute(request, root):
    """Mutate only the operator-configured laboratory. Agent supplies no paths or executable code."""
    root = Path(root)
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    op = request.get("operation")
    expected = {"operation", "architecture", "rationale"} if op == "evaluate" else {"operation"}
    if set(request) != expected or op not in {"status", "baseline", "evaluate", "finalize"}:
        raise ValueError("operation must be status, baseline, evaluate (+architecture,rationale), or finalize")
    with _locked(root):
        _initialize(root)
        state = read_json(root / "state.json")
        if state["phase"] == "finalized":
            if op not in {"status", "finalize"}:
                raise ValueError("laboratory sealed; further training prohibited")
            return _status(root, state)
        _journal(root, "request", request=request)
        try:
            if op == "status":
                result = _status(root, state)
            elif state["phase"] != "search":
                raise ValueError("selection locked; interrupted finalization must be audited, not restarted")
            elif op == "baseline":
                if state["baseline"] is None:
                    state["baseline"] = _trial(root, "baseline", BASELINE, "Preregistered two-layer MLP with LayerNorm reference", "baseline")
                    write_json(root / "state.json", state)
                result = state["baseline"]
            elif op == "evaluate":
                a = validate_architecture(request["architecture"])
                build_model(a)  # validate resource limit before consuming a trial
                rationale = request["rationale"]
                if not isinstance(rationale, str) or not 1 <= len(rationale) <= 2000:
                    raise ValueError("rationale must contain 1..2000 characters")
                if state["baseline"] is None:
                    raise ValueError("call baseline before proposing architectures")
                if a == BASELINE:
                    raise ValueError("baseline already measured; propose a distinct architecture")
                old = next((t for t in state["trials"] if t["architecture"] == a), None)
                if old:
                    result = {**old, "cached": True}
                else:
                    if state["attempts"] >= PROTOCOL["adaptive_trials"]:
                        raise ValueError("twenty proposal attempts exhausted; call finalize")
                    count = sum(t["architecture"]["family"] == a["family"] for t in state["trials"])
                    if count >= PROTOCOL["trials_per_family"]:
                        raise ValueError("four proposals already measured for " + a["family"] + "; use another family")
                    state["attempts"] += 1
                    write_json(root / "state.json", state)  # failed training consumes its trial
                    result = _trial(root, f"adaptive-{state['attempts']:02}", a, rationale, "adaptive")
                    state["trials"].append(result)
                    write_json(root / "state.json", state)
            else:
                result = _finalize(root, state)
            _journal(root, "result", result_sha256=hashlib.sha256(canonical(result)).hexdigest())
            if read_json(root / "state.json")["phase"] == "finalized":
                manifest = {str(p.relative_to(root)): digest(p) for p in sorted(root.rglob("*"))
                            if p.is_file() and p.name not in {".lock", "seal.json"}}
                write_json(root / "seal.json", {"schema": SCHEMA, "files": manifest,
                                               "root_sha256": hashlib.sha256(canonical(manifest)).hexdigest()})
            return result
        except Exception as exc:
            _journal(root, "failure", error=type(exc).__name__ + ": " + str(exc))
            raise


def ml_architecture_lab(query):
    try:
        if not isinstance(query, str) or len(query.encode()) > 8192:
            raise ValueError("input must be a JSON string within 8192 bytes")
        root = os.getenv("AMY_ML_LAB_ROOT")
        if not root:
            raise ValueError("operator must configure AMY_ML_LAB_ROOT for a fresh isolated study")
        result = execute(json.loads(query), root)
        # Compact summaries remain inside the native 16 KiB receipt envelope.
        if "random_trials" in result:
            result = {**result, "random_trials": [{k: t[k] for k in ("id", "mean_validation_accuracy", "parameters")} for t in result["random_trials"]]}
        if "trials" in result:
            result = {**result, "trials": [{k: t[k] for k in ("id", "architecture", "mean_validation_accuracy", "parameters")} for t in result["trials"]]}
            if "final" in result:
                result["final"] = {k: result["final"][k] for k in ("selected", "outcomes", "quantitative_summary")}
        seal = Path(root) / "seal.json"
        if seal.exists():
            result = {**result, "artifact_seal_sha256": digest(seal)}
        return json.dumps(result, allow_nan=False)
    except Exception as exc:
        return json.dumps({"schema": SCHEMA, "status": "error", "success": False,
                           "error": type(exc).__name__ + ": " + str(exc)})


TOOL_DESCRIPTOR = {
    "name": "ml_architecture_lab", "domain": "mathematics", "function": ml_architecture_lab,
    "description": "Real PyTorch CPU architecture search on a Fashion-MNIST subset. Five families: mlp, cnn, separable_cnn, mixer, transformer. Call status for exact grammar. Baseline then twenty proposals, FOUR per family; finalize locks validation selection, trains twenty balanced random controls and tests family winners once. Max 250000 parameters. Measured training evidence, no novelty certificate.",
    "input_format": '{"operation":"status|baseline|finalize"} OR {"operation":"evaluate","architecture":{"family":"...", "family_specific_keys":"see status grammar"},"rationale":"falsifiable reason"}',
    "output_format": "JSON protocol, architecture grammar, measured validation, or final held-out results with quantitative_summary",
    "evidence_grade": "real_local",
}
