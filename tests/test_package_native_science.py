"""Portable package tests use explicitly synthetic receipts, never cloud calls."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts.verify.package_native_science import (
    ROOT, TOOLKIT_PATHS, create_package, replay_package, verify_package,
)
from test_verify_native_science_run import examples, synthetic_run
from test_score_scientific_assessments import examples as assessment_examples
import test_score_scientific_assessments as assessment_fixtures


@pytest.fixture
def source_tree(tmp_path):
    root = tmp_path / "source"
    for name in TOOLKIT_PATHS:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    return root


def make_package(tmp_path, source_tree, examples, tools=("ssh_gap_certificate",)):
    selections = []
    for index, tool in enumerate(tools):
        run, seal = synthetic_run(tmp_path / str(index), tool, examples[tool],
                                  source_paths=[source_tree / name for name in TOOLKIT_PATHS])
        selections.append((run.path, seal["root_sha256"]))
    result = create_package(selections, tmp_path / "package", source_root=source_tree, campaign_id="synthetic-only")
    return result, selections


def test_portable_three_domain_replay_preserves_sources_after_checkout_changes(tmp_path, source_tree, examples):
    package, selections = make_package(tmp_path, source_tree, examples,
                                        ("h2_rhf_certificate", "ssh_gap_certificate", "population_selection_certificate"))
    # Evolution after packaging does not invalidate the frozen verifier toolkit.
    (source_tree / "core/scientific_certificate_checks.py").write_text("raise RuntimeError('must not import current checkout')")
    directory = Path(package["package_path"])
    replay = replay_package(directory, expected_root=package["root_sha256"], execute_verified_toolkit=True)
    assert replay["replay_completed"] and replay["trace_valid"] and replay["domain_valid"], replay
    assert len(replay["runs"]) == 3
    for run in replay["runs"]:
        assert run["audit"]["offline_replay_environment"]["isolated_python"]
        assert run["audit"]["offline_replay_environment"]["networking_disabled"]
        assert run["audit"]["scientific_assessment"]["status"] == "not_applicable"
        assert run["audit"]["benchmark_metrics"]["metrics"]["attempts"] == 2
        assert run["audit"]["native_attribution"]["fixture"]
        assert not run["audit"]["native_attribution"]["consistent_with_recorded_native_path"]
    assert not replay["identity_authenticated"] and not replay["scientific_truth_verified"]
    assert verify_package(directory, expected_root=package["root_sha256"])["package_hash_integrity"]
    # Invoke the exported entrypoint itself from unrelated cwd with isolated Python.
    output = tmp_path / "portable-replay.json"
    process = subprocess.run([sys.executable, "-I", "-B",
                              str(directory/"toolkit/scripts/verify/package_native_science.py"),
                              "replay", str(directory), "--expected-root", package["root_sha256"],
                              "--execute-verified-toolkit", "--output", str(output)],
                             cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert process.returncode == 0, process.stdout + process.stderr
    assert json.loads(output.read_text())["domain_valid"]


def test_changed_source_before_packaging_rejected_and_evidence_preserved(tmp_path, source_tree, examples):
    run, seal = synthetic_run(tmp_path, "ssh_gap_certificate", examples["ssh_gap_certificate"],
                              source_paths=[source_tree/name for name in TOOLKIT_PATHS])
    before = (run.path / "seal.json").read_bytes()
    (source_tree/"core/scientific_certificate_checks.py").write_text("# changed after run sealed\n")
    with pytest.raises(ValueError, match="current source incompatible"):
        create_package([(run.path, seal["root_sha256"])], tmp_path/"rejected", source_root=source_tree)
    assert not (tmp_path/"rejected").exists()
    assert (run.path/"seal.json").read_bytes() == before


def test_missing_snapshot_toolkit_is_not_backfilled_by_current_code(tmp_path, source_tree, examples):
    run, seal = synthetic_run(tmp_path, "ssh_gap_certificate", examples["ssh_gap_certificate"],
                              source_paths=[source_tree/"core/execution_evidence.py"])
    with pytest.raises(ValueError, match="snapshot lacks required toolkit"):
        create_package([(run.path, seal["root_sha256"])], tmp_path/"rejected", source_root=source_tree)


@pytest.mark.parametrize("attack", ["blob", "toolkit", "unlisted", "symlink", "root"])
def test_package_mutation_rejected_before_toolkit_execution(tmp_path, source_tree, examples, attack, monkeypatch):
    package, _ = make_package(tmp_path, source_tree, examples)
    directory = Path(package["package_path"])
    expected = package["root_sha256"]
    if attack == "blob":
        next((directory/"runs").rglob("*.bin")).write_text("changed")
    elif attack == "toolkit":
        (directory/"toolkit/atlas/app/ssh_spectral_certificate.py").write_text("raise RuntimeError('must never execute')")
    elif attack == "unlisted":
        (directory/"unlisted.py").write_text("raise RuntimeError('must never execute')")
    elif attack == "symlink":
        (directory/"link").symlink_to(tmp_path)
    else:
        expected = "0"*64
    assert not verify_package(directory, expected_root=expected)["package_hash_integrity"]
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("executed before integrity acceptance"))
    with pytest.raises(ValueError, match="package integrity failed"):
        replay_package(directory, expected_root=expected, execute_verified_toolkit=True)


def test_replay_requires_explicit_root_and_toolkit_execution_authorization(tmp_path, source_tree, examples):
    package, _ = make_package(tmp_path, source_tree, examples)
    with pytest.raises(ValueError, match="expected package root"):
        replay_package(package["package_path"], expected_root=None, execute_verified_toolkit=True)
    with pytest.raises(ValueError, match="explicit authorization"):
        replay_package(package["package_path"], expected_root=package["root_sha256"])


def test_wrong_selected_run_root_rejected_before_destination_creation(tmp_path, source_tree, examples):
    run, _ = synthetic_run(tmp_path, "ssh_gap_certificate", examples["ssh_gap_certificate"],
                            source_paths=[source_tree/name for name in TOOLKIT_PATHS])
    with pytest.raises(ValueError, match="run integrity failed"):
        create_package([(run.path, "0"*64)], tmp_path/"rejected", source_root=source_tree)
    assert not (tmp_path/"rejected").exists()


@pytest.mark.parametrize("case,rows", [("ssh_order", "ssh"), ("population_equilibrium", "biology")])
def test_portable_replay_includes_verified_final_conclusion_and_metrics(tmp_path, assessment_examples, monkeypatch, case, rows):
    evidence_run = assessment_fixtures.EvidenceRun
    def retain_toolkit(directory, *, metadata, source_paths):
        return evidence_run(directory, metadata=metadata,
                            source_paths=sorted(set(source_paths)|{ROOT/name for name in TOOLKIT_PATHS}))
    monkeypatch.setattr(assessment_fixtures, "EvidenceRun", retain_toolkit)
    run, seal = assessment_fixtures.synthetic_run(tmp_path, case, assessment_examples[rows],
                                                  assessment_fixtures.assessment(case))
    package = create_package([(run.path, seal["root_sha256"])], tmp_path/"scored_package")
    report = replay_package(package["package_path"], expected_root=package["root_sha256"],
                             execute_verified_toolkit=True)
    assert report["replay_completed"] and report["trace_valid"] and report["domain_valid"], report
    result = report["runs"][0]["audit"]
    score = result["scientific_assessment"]
    assert score["status"] == "evaluated" and score["result"]["task_solved"], score
    assert score["result"]["conclusion_correct"] and score["result"]["scorer_source_matches_snapshot"]
    assert result["benchmark_metrics"]["benchmark"]["case_id"] == case
    assert result["benchmark_metrics"]["metrics"]["attempts"] == len(assessment_examples[rows])+1
