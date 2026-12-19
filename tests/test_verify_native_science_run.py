"""Hermetic synthetic receipts: none are represented as native AMY executions."""
import copy
import json

import pytest

from core.execution_evidence import EvidenceRun, evidence_span, record_bytes, record_event
from scripts.verify.verify_native_science_run import independent_domain_check, verify_native_science_run


@pytest.fixture(scope="module")
def examples():
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate
    from atlas.app.population_selection_certificate import produce_population_selection_certificate
    request = {"p0": "1/4", "wAA": "1", "wAa": "1/2", "waa": "1/4", "generations": 2}
    results = {
        "ssh_gap_certificate": ("physics", {"hoppings": ["1", "2", "1"], "iterations": 0},
                                json.loads(ssh_gap_certificate('{"hoppings":["1","2","1"],"iterations":0}')),
                                json.loads(ssh_gap_certificate('{"hoppings":["1","3","1"],"iterations":0}'))),
        "population_selection_certificate": ("biology", request,
                                              produce_population_selection_certificate(request),
                                              produce_population_selection_certificate({**request, "p0": "1/3"})),
    }
    pytest.importorskip("pyscf")
    from atlas.app.h2_rhf_certificate import produce_h2_rhf_certificate
    results["h2_rhf_certificate"] = ("chemistry", {"distance_angstrom": "0.74"},
                                     produce_h2_rhf_certificate({"distance_angstrom": "0.74"}),
                                     produce_h2_rhf_certificate({"distance_angstrom": "0.8"}))
    return results


def synthetic_run(tmp_path, tool_name, example, *, mutation=None, tool_error=False, failed_transport=False, source_paths=()):
    """Two explicitly labelled synthetic cycles: tool choice then think_more."""
    domain, request, certificate, substituted = copy.deepcopy(example)
    raw_request = json.dumps(request)
    raw_output = json.dumps(certificate)
    original_oracle = independent_domain_check(tool_name, raw_output, raw_request)["pure_verification"]
    if mutation == "certificate_input":
        certificate = substituted
        raw_output = json.dumps(certificate)
        original_oracle = independent_domain_check(tool_name, raw_output, raw_request)["pure_verification"]
    if mutation == "bool_input":
        key = {"ssh_gap_certificate": "iterations", "population_selection_certificate": "generations",
               "h2_rhf_certificate": "distance_angstrom"}[tool_name]
        request[key] = True
        raw_request = json.dumps(request)
    if tool_error:
        raw_output = "Error: synthetic tool failure; no experiment performed"
    run = EvidenceRun(tmp_path / "synthetic_fixture", metadata={"entrypoint": "synthetic.fixture",
                      "origin": "hermetic_test", "fixture": True}, source_paths=source_paths)
    with run.activate(), evidence_span("amy.lifecycle", {"mission": "synthetic fixture"}):
        for number in (1, 2):
            with evidence_span("heartbeat.cycle", {"cycle": number, "goal": "synthetic fixture"}) as cycle:
                focus = {"content": "synthetic focus", "source": "fixture"}
                raw_decision = {"action_type": "think_more", "content": "synthetic finish"}
                if number == 1:
                    raw_decision = {"action_type": "run_scientific_tool", "content": "synthetic tool choice",
                                    "action_details": {"tool_name": tool_name, "tool_input": raw_request,
                                                       "domain": domain}}
                with evidence_span("heartbeat.think", {"focus": focus}) as think:
                    with evidence_span("reasoning.decision", {"focus": focus, "context": {"cycle": number}}) as decision:
                        offered = copy.deepcopy(raw_decision)
                        if mutation == "raw_action" and number == 1:
                            offered["action_details"]["tool_input"] = "{}"
                        content = json.dumps(offered)
                        envelope = {"done": True, "done_reason": "stop", "message": {"content": content}}
                        payload = {"model": "synthetic-no-provider", "messages": []}
                        try:
                            with evidence_span("llm.transport", {"payload": payload}) as transport:
                                if failed_transport:
                                    raise ConnectionError("synthetic DNS failure; no network attempted")
                                transport.result({"receipt": {"status_code": 200,
                                                  "request_body": record_bytes("request", json.dumps(payload).encode()),
                                                  "response_body": record_bytes("response", json.dumps(envelope).encode())},
                                                  "response": envelope})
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
                        with evidence_span("atlas.scientific_tool", {"tool_name": tool_name,
                                           "tool_input": raw_request, "domain": domain}) as tool:
                            tool.result(raw_output)
                        if not tool_error:
                            with evidence_span("atlas.certificate_verification", {"tool_name": tool_name,
                                               "certificate": certificate}) as audit:
                                audit.result({"valid": True} if mutation == "runtime_audit" else original_oracle)
                        result = {"type": "run_scientific_tool", "success": not tool_error, "result": raw_output}
                    act.result(result)
                with evidence_span("heartbeat.learn", {"thought": thought, "action_result": result}):
                    record_event("memory.snapshot", {"cycle": number, "state": "after_learning",
                                 "semantic_facts": {}, "world_model_beliefs": {}, "scientific_truth_verified": False})
                cycle.result({"thought": thought, "action_result": result})
    return run, run.seal()


TOOLS = ["h2_rhf_certificate", "ssh_gap_certificate", "population_selection_certificate"]


@pytest.mark.parametrize("tool_name", TOOLS)
def test_three_domains_bind_exact_inputs_and_finish_with_think_more(tmp_path, examples, tool_name):
    run, seal = synthetic_run(tmp_path, tool_name, examples[tool_name])
    report = verify_native_science_run(run.path, expected_root=seal["root_sha256"])
    assert report["trace_valid"], [c for c in report["causal_checks"] if not c["valid"]]
    assert report["domain_valid"]
    assert len(report["decisions"]) == 2 and len(report["certificates"]) == 1
    assert report["decisions"][-1]["action_type"] == "think_more"
    assert report["certificates"][0]["input_bound"]
    assert report["native_attribution"]["fixture"]
    assert not report["native_attribution"]["consistent_with_recorded_native_path"]
    assert not report["native_attribution"]["provider_identity_authenticated"]


@pytest.mark.parametrize("tool_name", TOOLS)
@pytest.mark.parametrize("mutation", ["raw_action", "certificate_input", "bool_input", "runtime_audit"])
def test_resealed_substitutions_fail_causal_audit(tmp_path, examples, tool_name, mutation):
    run, seal = synthetic_run(tmp_path, tool_name, examples[tool_name], mutation=mutation)
    report = verify_native_science_run(run.path, expected_root=seal["root_sha256"])
    assert report["integrity"]["integrity_verified"]
    assert not report["trace_valid"]
    if mutation == "certificate_input":
        assert report["certificates"][0]["model_instance_valid"]
        assert not report["certificates"][0]["input_bound"] and not report["domain_valid"]
    if mutation == "bool_input":
        assert not report["domain_valid"]


@pytest.mark.parametrize("failure", ["tool_error", "failed_transport"])
def test_honest_failed_attempts_remain_without_scientific_success(tmp_path, examples, failure):
    run, seal = synthetic_run(tmp_path, "ssh_gap_certificate", examples["ssh_gap_certificate"], **{failure: True})
    report = verify_native_science_run(run.path, expected_root=seal["root_sha256"])
    assert report["trace_valid"], [c for c in report["causal_checks"] if not c["valid"]]
    assert not report["domain_valid"]
    assert len(report["calls"]) == 2
    if failure == "tool_error":
        assert report["certificates"][0]["operational_error"].startswith("Error:")
    else:
        assert all(call["error_type"] == "ConnectionError" for call in report["calls"])


def test_expected_root_mismatch_prevents_acceptance(tmp_path, examples):
    run, _ = synthetic_run(tmp_path, "ssh_gap_certificate", examples["ssh_gap_certificate"])
    report = verify_native_science_run(run.path, expected_root="0"*64)
    assert not report["trace_valid"] and not report["domain_valid"]
    assert not report["integrity"]["integrity_verified"]
