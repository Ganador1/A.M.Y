"""Deterministic synthetic receipts: retries/censoring are never successes."""
import copy
from datetime import datetime, timedelta, timezone
import json

import pytest

from core import execution_evidence as evidence
from core.execution_evidence import EvidenceRun, evidence_span, record_bytes
from scripts.verify.summarize_native_benchmark import aggregate_reports, summarize_run


def synthetic_trace(tmp_path, monkeypatch, plans, *, tool_mode=None):
    class Clock(datetime):
        value = datetime(2026, 9, 6, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.value

    monkeypatch.setattr(evidence, "datetime", Clock)
    run = EvidenceRun(tmp_path / "synthetic", metadata={"fixture": True, "entrypoint": "test.fixture",
        "config": {"mission": {"goal": "synthetic task"}, "heartbeat": {"max_cycles": len(plans)},
                   "evidence": {"benchmark": {"case_id": "synthetic", "replicate": 0}}}})
    with run.activate(), evidence_span("amy.lifecycle", {}):
        for cycle_no, plan in enumerate(plans, 1):
            with evidence_span("heartbeat.cycle", {"cycle": cycle_no, "goal": "synthetic task"}):
                focus = {"content": "fixture", "source": "test"}
                raw_thought = {"action_type": "think_more", "content": "synthetic interpretation",
                               "hypothesis": "The output at 2 is lower than at 3", "progress_toward_goal": 0.9}
                if tool_mode:
                    raw_thought.update(action_type="run_scientific_tool", action_details={
                        "tool_name": "fixture_tool", "tool_input": '{"x":1}'})
                with evidence_span("heartbeat.think", {"focus": focus}):
                    with evidence_span("reasoning.decision", {"focus": focus, "context": {"cycle": cycle_no}}) as decision:
                        complete = False
                        for mode, seconds in plan:
                            request = {"model": "fixture-model", "think": False,
                                       "options": {"num_predict": 6144, "num_ctx": 32768}, "messages": []}
                            try:
                                with evidence_span("llm.transport", {"payload": request}) as transport:
                                    Clock.value += timedelta(seconds=seconds)
                                    if mode == "timeout":
                                        raise TimeoutError("synthetic timeout, no provider called")
                                    envelope = {"done": True, "done_reason": "length" if mode == "length" else "stop",
                                                "message": {"content": json.dumps(raw_thought)},
                                                "total_duration": 2_000_000_000, "eval_duration": 1_000_000_000,
                                                "eval_count": 6144 if mode == "length" else 100,
                                                "prompt_eval_count": 1000}
                                    if mode == "missing_usage":
                                        for field in ("total_duration", "eval_duration", "eval_count", "prompt_eval_count"):
                                            envelope.pop(field)
                                    if mode == "unknown_completion":
                                        envelope.pop("done")
                                        envelope.pop("done_reason")
                                    receipt = {"status_code": 200,
                                               "request_body": record_bytes("request", json.dumps(request).encode()),
                                               "response_body": record_bytes("response", json.dumps(envelope).encode())}
                                    transport.result({"receipt": receipt, "response": envelope})
                                    complete = mode not in ("length", "unknown_completion")
                            except TimeoutError:
                                continue
                        thought = copy.deepcopy(raw_thought) if complete else {"action_type": "think_more", "content": "fallback"}
                        if complete:
                            thought.update(source="test", focus_content="fixture", cycle=cycle_no)
                            thought.update(thought.get("action_details", {}))
                        decision.result(thought)
                with evidence_span("heartbeat.act", {"thought": thought}) as action:
                    if tool_mode:
                        result = '{"synthetic_value":2}'
                        with evidence_span("atlas.scientific_tool", {"tool_name": "fixture_tool", "tool_input": '{"x":1}'}) as tool:
                            tool.result(result)
                        with evidence_span("atlas.certificate_verification", {"fixture": True}) as audit:
                            audit.result({"valid": True, "fixture": True})
                        action.result({"type": "run_scientific_tool", "success": tool_mode != "error",
                                       "result": 'changed' if tool_mode == "substituted" else result})
                    else:
                        action.result({"type": "think_more", "success": True})
    seal = run.seal()
    return run, seal


def test_retry_timeout_and_truncation_remain_in_latency_and_token_denominators(tmp_path, monkeypatch):
    run, seal = synthetic_trace(tmp_path, monkeypatch, [
        [("timeout", 90), ("complete", 2)], [("length", 3)], [("missing_usage", 1)],
    ])
    report = summarize_run(run.path, expected_root=seal["root_sha256"])
    m = report["metrics"]
    assert m["attempts"] == 4 and m["decisions"] == 3 and m["retry_attempts"] == 1
    assert m["transport_errors"] == 1 and m["completion_unobserved"] == 2
    assert m["accepted_complete_decisions"] == 2
    assert m["accepted_complete_decision_rate"] == pytest.approx(2/3)
    assert m["attempt_elapsed_seconds_all_outcomes"]["sum"] == 96
    assert m["decision_elapsed_seconds_including_retries"]["max"] == 92
    assert m["provider_tokens"]["eval_count"] == {"known_n": 2, "missing_n": 2,
        "sum": 6244, "mean": 3122, "median": 3122, "max": 6144}
    assert report["attempts"][1]["provider_generated_tokens_per_second"] == 100
    assert report["last_cycle"]["progress_self_reported"] == .9
    assert not report["scientific_truth_verified"] and not report["autonomy_verified"]


def test_missing_completion_metadata_is_not_inferred_from_parseable_json(tmp_path, monkeypatch):
    run, _ = synthetic_trace(tmp_path, monkeypatch, [[("unknown_completion", 5)]])
    report = summarize_run(run.path)
    assert report["attempts"][0]["valid_action_json"]
    assert report["metrics"]["completion_counts"] == {"unknown": 1}
    assert report["metrics"]["accepted_complete_decisions"] == 0
    assert report["metrics"]["completion_unobserved"] == 1


def test_only_failures_have_unknown_token_totals_not_zero_usage(tmp_path, monkeypatch):
    run, _ = synthetic_trace(tmp_path, monkeypatch, [[("timeout", 90)]])
    report = summarize_run(run.path)
    assert report["metrics"]["provider_tokens"]["eval_count"]["sum"] is None
    grouped = aggregate_reports([report])["groups"][0]
    assert grouped["known_eval_tokens"] is None
    assert not grouped["eval_tokens_total_complete"] and grouped["attempts_missing_eval_tokens"] == 1
    assert grouped["completion_unobserved"] == 1 and not grouped["pareto_eligible"]
    assert grouped["seconds_per_accepted_decision_including_failures"] is None


def test_aggregation_pools_counts_and_includes_failure_cost(tmp_path, monkeypatch):
    run, _ = synthetic_trace(tmp_path, monkeypatch, [[("complete", 2)]])
    one = summarize_run(run.path)
    other = copy.deepcopy(one)
    other["run_path"] = "synthetic-other"
    other["observed_run_seconds"] = 18
    other["metrics"].update(decisions=9, accepted_complete_decisions=3, accepted_complete_decision_rate=1/3)
    group = aggregate_reports([one, other])["groups"][0]
    assert group["accepted_complete_decision_rate"] == .4
    assert group["seconds_per_accepted_decision_including_failures"] == 5
    assert group["replicates"] == 2


def test_external_audit_must_bind_root_and_never_becomes_an_automatic_truth_claim(tmp_path, monkeypatch):
    run, seal = synthetic_trace(tmp_path, monkeypatch, [[("complete", 2)]])
    audit = {"run_root_sha256": "wrong", "valid": True, "scope": "synthetic external audit"}
    report = summarize_run(run.path, domain_audit=audit)
    assert not report["domain_audit"]["root_matches"]
    audit["run_root_sha256"] = seal["root_sha256"]
    report = summarize_run(run.path, domain_audit=audit)
    assert report["domain_audit"]["root_matches"]
    assert not report["domain_audit"]["recomputed_by_this_summarizer"]
    assert report["scientific_truth_verified"] is False


def test_wrong_root_retained_as_invalid_without_metrics(tmp_path, monkeypatch):
    run, _ = synthetic_trace(tmp_path, monkeypatch, [[("complete", 2)]])
    report = summarize_run(run.path, expected_root="0"*64)
    assert report["metrics"] is None
    assert aggregate_reports([report])["invalid_runs_retained_without_scoring"] == [str(run.path)]


@pytest.mark.parametrize("mode,expected", [("success", 1), ("error", 0), ("substituted", 0)])
def test_tool_success_requires_output_binding_and_never_becomes_scientific_truth(tmp_path, monkeypatch, mode, expected):
    run, _ = synthetic_trace(tmp_path, monkeypatch, [[("complete", 2)]], tool_mode=mode)
    report = summarize_run(run.path)
    assert report["metrics"]["tool_calls"] == 1
    assert report["metrics"]["tool_successes_reported_and_bound"] == expected
    assert report["metrics"]["runtime_audits_reporting_valid"] == 1
    assert report["scientific_truth_verified"] is False
