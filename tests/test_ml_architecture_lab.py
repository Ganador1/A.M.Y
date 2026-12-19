import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

pytest.importorskip("torch")
pytest.importorskip("sklearn")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "atlas"))
from app import ml_architecture_legacy_lab as lab
from app.ml_architecture_models import random_architectures, FAMILIES

needs_data = pytest.mark.skipif(not os.getenv("AMY_ML_DATA_ROOT"), reason="Run prepare_fashion_mnist.py and set AMY_ML_DATA_ROOT")


@pytest.mark.parametrize("patch", [
    {"widths": [True]}, {"widths": [1024]}, {"widths": []}, {"block": "exec"},
    {"layer_norm": 1}, {"dropout": float("nan")}, {"activation": "unknown"},
])
def test_invalid_architecture_rejected(patch):
    with pytest.raises(ValueError):
        lab.build_model({**lab.BASELINE, **patch})


def test_parameter_budget():
    with pytest.raises(ValueError, match="250000"):
        lab.build_model({**lab.BASELINE, "widths": [128, 128, 128], "block": "gated"})


@needs_data
def test_real_training_determinism_and_learning():
    import numpy as np
    x, y, train, val, test = lab.dataset()
    assert set(train).isdisjoint(val) and set(train).isdisjoint(test) and set(test).isdisjoint(val)
    _, first, curves = lab.train_seed(lab.BASELINE, 17, x, y, train, val, epochs=3)
    _, second, _ = lab.train_seed(lab.BASELINE, 17, x, y, train, val, epochs=3)
    assert np.array_equal(first, second)
    assert curves[-1]["training_loss"] < curves[0]["training_loss"]
    assert curves[-1]["validation"]["accuracy"] > 0.5


@needs_data
def test_holdout_barrier_and_failure_retention(tmp_path):
    with pytest.raises(ValueError, match="requires"):
        lab.execute({"operation": "finalize"}, tmp_path)
    assert not list(tmp_path.rglob("test-*.npz"))
    assert json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])["event"] == "failure"
    state = lab.read_json(tmp_path / "state.json")
    state["phase"] = "locked"
    lab.write_json(tmp_path / "state.json", state)
    with pytest.raises(ValueError, match="locked"):
        lab.execute({"operation": "baseline"}, tmp_path)


@needs_data
@pytest.mark.skip(reason="v2 integration retained in frozen preceding campaign; v3 has separate verifier")
def test_real_end_to_end_and_tampering(tmp_path, monkeypatch):
    # Smaller resource envelope for integration; production protocol is unchanged.
    monkeypatch.setitem(lab.PROTOCOL, "epochs", 1)
    monkeypatch.setitem(lab.PROTOCOL, "seeds", [17])
    monkeypatch.setitem(lab.PROTOCOL, "adaptive_trials", 5)
    monkeypatch.setitem(lab.PROTOCOL, "trials_per_family", 1)
    monkeypatch.setitem(lab.PROTOCOL, "random_trials", 5)
    lab.execute({"operation": "baseline"}, tmp_path)
    for architecture in random_architectures(934, 1):
        request = {"operation": "evaluate", "architecture": architecture, "rationale": "test"}
        lab.execute(request, tmp_path)
        assert lab.execute(request, tmp_path)["cached"]
    assert not list(tmp_path.rglob("test-*.npz"))
    lab.execute({"operation": "finalize"}, tmp_path)
    spec = importlib.util.spec_from_file_location("ml_verifier", Path(__file__).resolve().parents[1] / "scripts/verify/verify_ml_architecture_lab.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.verify(tmp_path, retrain=True)["passed"]
    before = lab.digest(tmp_path / "seal.json")
    with pytest.raises(ValueError, match="sealed"):
        lab.execute(request, tmp_path)
    assert lab.digest(tmp_path / "seal.json") == before
    (tmp_path / "environment.json").write_text("{}")
    assert not module.verify(tmp_path)["passed"]


def test_explicit_lab_environment_forwarded(monkeypatch, tmp_path):
    from core.atlas_tools import _build_atlas_subprocess_env
    monkeypatch.setenv("AMY_ML_LAB_ROOT", str(tmp_path))
    assert _build_atlas_subprocess_env()["AMY_ML_LAB_ROOT"] == str(tmp_path)


def test_lab_rejections_are_failed_native_receipts(monkeypatch, tmp_path):
    from core.atlas_tools import assess_tool_output
    monkeypatch.setenv("AMY_ML_LAB_ROOT", str(tmp_path))
    query = '{"operation":"invented_operation"}'
    output = lab.ml_architecture_lab(query)
    assert json.loads(output)["success"] is False
    assessment = assess_tool_output(output, tool_name="ml_architecture_lab", tool_input=query)
    assert assessment["usable"] is False
    assert assessment["evidence_level"] == "none"
    assert assessment["certificate_verified"] is False


@pytest.mark.parametrize("architecture", random_architectures(904, 1))
def test_all_families_have_real_gradients_and_repeatable_evaluation(architecture):
    import torch
    torch.set_num_threads(1)
    model = lab.build_model(architecture)
    x, y = torch.rand(8, 784), torch.arange(8)
    model.train()
    logits = model(x)
    assert logits.shape == (8, 10)
    torch.nn.functional.cross_entropy(logits, y).backward()
    assert all(p.grad is not None and torch.isfinite(p.grad).all() for p in model.parameters())
    assert sum(p.grad.abs().sum().item() for p in model.parameters()) > 0
    model.eval()
    assert torch.equal(model(x), model(x))


def test_quantitative_summary_rejects_wrong_arithmetic_and_false_novelty():
    from core.ml_study_summary import check_ml_summary
    expected = {"selected": "adaptive-01", "test_accuracy": 0.85, "gain_over_baseline_pp": 1.5,
                "random_selected": "random-02", "random_test_accuracy": 0.84,
                "gain_over_random_pp": 1.0, "novelty_claimed": False}
    final = {"quantitative_summary": expected}
    assert check_ml_summary({"quantitative_summary": expected}, final, True)["passed"]
    for key, value in [("gain_over_baseline_pp", 0.015), ("test_accuracy", float("nan")),
                       ("novelty_claimed", True), ("selected", "fabricated")]:
        actual = {**expected, key: value}
        assert not check_ml_summary({"quantitative_summary": actual}, final, True)["passed"]
    assert not check_ml_summary({"quantitative_summary": expected}, final, False)["passed"]
