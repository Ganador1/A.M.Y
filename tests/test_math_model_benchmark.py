import json

from scripts.diagnostics.benchmark_math_models import (
    BenchmarkTask,
    grade_response,
    parse_model_json,
    write_run_artifacts,
)


def test_parse_model_json_accepts_fenced_object():
    parsed = parse_model_json(
        'Analysis first.\n```json\n{"verdict":"false","counterexample":"40"}\n```'
    )
    assert parsed == {"verdict": "false", "counterexample": "40"}


def test_parse_model_json_skips_latex_braces_before_object():
    parsed = parse_model_json(
        'For n modulo 4, write \\pmod{4}.\n```json\n'
        '{"verdict":"true","proof_outline":"checked residues"}\n```'
    )
    assert parsed["verdict"] == "true"


def test_grade_counterexample_checks_math_not_wording():
    task = BenchmarkTask(
        task_id="euler-polynomial",
        category="falsification",
        prompt="Find a counterexample.",
        validator="euler_41_counterexample",
        expected={"verdict": "false"},
    )

    good = grade_response(task, {"verdict": "false", "counterexample": 40})
    bad = grade_response(task, {"verdict": "false", "counterexample": 39})

    assert good["passed"] is True
    assert bad["passed"] is False
    assert "not composite" in bad["reason"]


def test_grade_exact_integer_rejects_confident_wrong_answer():
    task = BenchmarkTask(
        task_id="gcd",
        category="calculation",
        prompt="Compute a gcd.",
        validator="exact_integer",
        expected={"answer": 21},
    )

    result = grade_response(
        task,
        {"verdict": "true", "answer": 22, "confidence": 1.0},
    )

    assert result["passed"] is False


def test_true_statement_accepts_valid_verdict_synonym():
    task = BenchmarkTask(
        task_id="proof",
        category="proof",
        prompt="Audit a true theorem.",
        validator="exact_verdict",
        expected={"verdict": "true"},
    )

    result = grade_response(task, {"verdict": "valid"})

    assert result["passed"] is True


def test_boolean_json_verdicts_are_not_treated_as_missing():
    false_task = BenchmarkTask(
        task_id="false",
        category="falsification",
        prompt="Find a counterexample.",
        validator="euler_41_counterexample",
        expected={"verdict": "false"},
    )

    result = grade_response(
        false_task,
        {"verdict": False, "counterexample": 40},
    )

    assert result["passed"] is True


def test_write_run_artifacts_hashes_inputs_and_outputs(tmp_path):
    records = [
        {
            "task_id": "t1",
            "model": "model:tag",
            "prompt_sha256": "a" * 64,
            "response_sha256": "b" * 64,
            "passed": True,
        }
    ]
    metadata = {"models": {"model:tag": {"digest": "c" * 64}}}

    paths = write_run_artifacts(tmp_path / "run", records, metadata)

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    assert paths["results"].exists()
    assert manifest["results_sha256"]
    assert manifest["record_count"] == 1
    assert manifest["metadata"]["models"]["model:tag"]["digest"] == "c" * 64


def test_manifest_is_self_hashed(tmp_path):
    paths = write_run_artifacts(
        tmp_path / "run",
        [{"task_id": "t", "passed": True}],
        {"harness": {"benchmark": {"sha256": "d" * 64}}},
    )

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    assert len(manifest["manifest_sha256"]) == 64
    assert manifest["manifest_hash_scope"] == "manifest fields except manifest_sha256"
