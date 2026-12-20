"""Explicitly synthetic trace fixtures, never represented as native AMY runs."""
import copy
import json

import pytest

from core.execution_evidence import EvidenceRun, evidence_span, record_bytes, record_event
from scripts.verify.verify_native_h2_run import verify_native_h2_run


@pytest.fixture(scope="module")
def certificates():
    pytest.importorskip("pyscf")
    from atlas.app.h2_rhf_certificate import produce_h2_rhf_certificate
    return {distance: produce_h2_rhf_certificate({"distance_angstrom": distance})
            for distance in ("0.74", "0.8")}


def synthetic_run(tmp_path, certificate, *, alter_raw_action=False, failed_transport=False, fenced_action=False):
    """Write labelled test receipts through the real evidence API."""
    from atlas.app.h2_rhf_verifier import verify_h2_rhf_certificate
    run = EvidenceRun(tmp_path / "synthetic_fixture", metadata={"entrypoint": "synthetic.fixture",
                      "origin": "hermetic_test", "fixture": True})
    tool_input = '{"distance_angstrom":"0.74"}'
    with run.activate(), evidence_span("amy.lifecycle", {"mission": "synthetic test fixture"}):
        for number in (1, 2):
            with evidence_span("heartbeat.cycle", {"cycle": number, "goal": "synthetic fixture"}) as cycle:
                focus = {"content": "synthetic focus", "source": "fixture"}
                raw_decision = {"action_type": "think_more", "content": "synthetic finish"}
                if number == 1:
                    raw_decision = {"action_type": "run_scientific_tool", "content": "synthetic tool choice",
                                    "action_details": {"tool_name": "h2_rhf_certificate", "tool_input": tool_input,
                                                       "domain": "chemistry"}}
                with evidence_span("heartbeat.think", {"focus": focus}) as think:
                    with evidence_span("reasoning.decision", {"focus": focus, "context": {"cycle": number}}) as decision:
                        raw_offered = copy.deepcopy(raw_decision)
                        if alter_raw_action and number == 1:
                            raw_offered["action_details"]["tool_input"] = '{"distance_angstrom":"0.8"}'
                        content = json.dumps(raw_offered)
                        if fenced_action:
                            content = "```json\n" + content + "\n```"
                        envelope = {"done": True, "done_reason": "stop", "message": {"content": content}}
                        payload = {"model": "synthetic-no-provider", "messages": []}
                        try:
                            with evidence_span("llm.transport", {"payload": payload}) as transport:
                                if failed_transport:
                                    raise ConnectionError("synthetic DNS failure; no network attempted")
                                receipt = {"status_code": 200,
                                           "request_body": record_bytes("request", json.dumps(payload).encode()),
                                           "response_body": record_bytes("response", json.dumps(envelope).encode())}
                                transport.result({"receipt": receipt, "response": envelope})
                        except ConnectionError:
                            record_event("reasoning.failed", {"error": "synthetic DNS failure"})
                        if failed_transport:
                            thought = {"action_type": "think_more", "content": "synthetic error fallback", "new_facts": []}
                        else:
                            record_event("reasoning.parsed_response", {"thought": raw_decision})
                            thought = copy.deepcopy(raw_decision)
                            thought.update(source="fixture", focus_content=focus["content"], cycle=number)
                            thought.update(raw_decision.get("action_details", {}))
                        decision.result(thought)
                    think.result(thought)
                with evidence_span("heartbeat.act", {"thought": thought}) as act:
                    result = {"type": "think_more", "success": True}
                    if number == 1 and not failed_transport:
                        raw_certificate = json.dumps(certificate)
                        with evidence_span("atlas.scientific_tool", {"tool_name": "h2_rhf_certificate",
                                           "tool_input": tool_input, "domain": "chemistry"}) as tool:
                            tool.result(raw_certificate)
                        with evidence_span("atlas.certificate_verification", {"tool_name": "h2_rhf_certificate",
                                           "certificate": certificate}) as audit:
                            audit.result(verify_h2_rhf_certificate(certificate))
                        result = {"type": "run_scientific_tool", "success": True, "result": raw_certificate}
                    act.result(result)
                with evidence_span("heartbeat.learn", {"thought": thought, "action_result": result}):
                    record_event("memory.snapshot", {"cycle": number, "state": "after_learning",
                                 "semantic_facts": {}, "world_model_beliefs": {}, "scientific_truth_verified": False})
                cycle.result({"thought": thought, "action_result": result})
    seal = run.seal()
    return run, seal


@pytest.mark.parametrize("fenced", [False, True])
def test_synthetic_chain_links_numeric_result_but_never_claims_native_identity(tmp_path, certificates, fenced):
    run, seal = synthetic_run(tmp_path, certificates["0.74"], fenced_action=fenced)
    report = verify_native_h2_run(run.path, expected_root=seal["root_sha256"])
    assert report["trace_valid"], [check for check in report["causal_checks"] if not check["valid"]]
    assert report["numeric_valid"]
    assert len(report["decisions"]) == 2 and len(report["h2_certificates"]) == 1
    assert report["decisions"][-1]["action_type"] == "think_more"
    assert report["native_attribution"]["fixture"] is True
    assert not report["native_attribution"]["consistent_with_recorded_native_path"]
    assert not report["native_attribution"]["provider_identity_authenticated"]


@pytest.mark.parametrize("mutation,expected_check", [
    ("raw_action", "raw_action_matches_executed_decision"),
    ("certificate_input", "certificate_bound_to_exact_tool_input"),
])
def test_resealed_semantic_substitutions_fail_causality_even_when_numeric_valid(tmp_path, certificates, mutation, expected_check):
    cert = certificates["0.8" if mutation == "certificate_input" else "0.74"]
    run, seal = synthetic_run(tmp_path, cert, alter_raw_action=mutation == "raw_action")
    report = verify_native_h2_run(run.path, expected_root=seal["root_sha256"])
    assert report["integrity"]["integrity_verified"]
    assert report["numeric_valid"]
    assert not report["trace_valid"]
    assert any(check["check"] == expected_check and not check["valid"] for check in report["causal_checks"])


def test_failed_attempts_remain_in_trace_without_scientific_success(tmp_path, certificates):
    run, seal = synthetic_run(tmp_path, certificates["0.74"], failed_transport=True)
    report = verify_native_h2_run(run.path, expected_root=seal["root_sha256"])
    assert report["trace_valid"]
    assert not report["numeric_valid"] and not report["h2_certificates"]
    assert len(report["calls"]) == 2
    assert all(call["error_type"] == "ConnectionError" for call in report["calls"])


def test_expected_root_mismatch_prevents_trace_acceptance(tmp_path, certificates):
    run, _ = synthetic_run(tmp_path, certificates["0.74"])
    report = verify_native_h2_run(run.path, expected_root="0"*64)
    assert not report["trace_valid"] and not report["numeric_valid"]
    assert not report["integrity"]["integrity_verified"]
