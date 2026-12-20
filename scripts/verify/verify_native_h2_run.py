#!/usr/bin/env python3
"""Offline audit of the recorded AMY decision -> H2 tool -> learning chain.

This checks local records, never provider identity or scientific novelty. It does
not replay AMY's JSON repair: executable decisions must bind to complete raw JSON.
"""
from __future__ import annotations

import argparse
import copy
from fractions import Fraction
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.execution_evidence import canonical, verify_run
# Load the pure numerical checker directly. Importing atlas.app would execute
# the server package initializer and make offline replay depend on unrelated
# web/cache/model packages. The retained checker itself needs only NumPy.
_oracle_spec = importlib.util.spec_from_file_location(
    "amy_h2_offline_oracle", ROOT / "atlas/app/h2_rhf_verifier.py",
)
_oracle = importlib.util.module_from_spec(_oracle_spec)
_oracle_spec.loader.exec_module(_oracle)
SCHEMA = _oracle.SCHEMA
verify_h2_rhf_certificate = _oracle.verify_h2_rhf_certificate


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def reject(value):
        raise ValueError(f"nonfinite JSON value: {value}")

    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)
    canonical(value)  # Also rejects exponent overflow to infinity.
    return value


def same(left, right):
    """Type-sensitive JSON equality (True must not equal 1)."""
    return canonical(left) == canonical(right)


def canonical_distance_input(raw):
    """Independent exact binding to the producer's rational input convention."""
    request = strict_json(raw)
    if not isinstance(request, dict) or len(request) != 1:
        raise ValueError("tool input must specify one distance")
    unit, value = next(iter(request.items()))
    if unit not in {"distance_angstrom", "distance_bohr"} or isinstance(value, bool):
        raise ValueError("unsupported distance unit or value")
    if not isinstance(value, (str, int, float)):
        raise ValueError("distance must be a string or number")
    text = str(value).strip()
    if len(text) > 64:
        raise ValueError("distance input too long")
    return {unit: str(Fraction(text))}


def raw_action_json(content):
    """Accept complete JSON or one complete Markdown fence; never repair it."""
    fenced = re.fullmatch(r"\s*```(?:json)?\s*\n(.*?)\n```\s*", content, re.DOTALL)
    return strict_json(fenced.group(1) if fenced else content), "complete_fence" if fenced else "json"


def verify_native_h2_run(directory, *, expected_root=None):
    path = Path(directory).resolve()
    integrity = verify_run(path, expected_root=expected_root)
    report = {
        "schema": "amy.native_h2_chain_audit.v1", "run_path": str(path),
        "integrity": integrity, "trace_valid": False, "numeric_valid": False,
        "causal_checks": [], "calls": [], "decisions": [], "h2_certificates": [],
        "native_attribution": {"consistent_with_recorded_native_path": False,
                               "provider_identity_authenticated": False,
                               "local_actor_identity_authenticated": False},
        "limitations": [
            "Local recorded causal consistency is not authenticated execution or provider identity.",
            "H2 verification recomputes numerical identities using the supplied integrals; no rigorous energy bound.",
            "A memory snapshot records state, not truth or proof of model comprehension.",
            "Model action JSON repairs are not reproduced or silently accepted by this verifier.",
        ],
    }
    if not integrity["integrity_verified"]:
        return report

    def check(name, valid, **context):
        report["causal_checks"].append({"check": name, "valid": bool(valid), **context})
        return bool(valid)

    def read_ref(ref):
        if not isinstance(ref, dict) or not re.fullmatch(r"blobs/[0-9a-f]{64}\.bin", ref.get("path", "")):
            raise ValueError("invalid body reference")
        raw = (path / ref["path"]).read_bytes()
        if len(raw) != ref["size_bytes"] or hashlib.sha256(raw).hexdigest() != ref["sha256"]:
            raise ValueError("body reference does not match bytes")
        return raw

    events = [strict_json(line) for line in (path / "events.jsonl").read_bytes().splitlines()]
    payloads = {event["sequence"]: strict_json(read_ref(event["payload"])) for event in events}
    spans = {}
    for event in events:
        if event["kind"].endswith(".begin"):
            spans[event["span_id"]] = {"begin": event, "input": payloads[event["sequence"]]["input"]}
        elif event["kind"].endswith(".end"):
            spans[event["span_id"]].update(end=event, result=payloads[event["sequence"]])

    def kind(span):
        return span["begin"]["kind"][:-6]

    def ancestor(span, expected):
        parent = span["begin"]["parent_id"]
        while parent in spans:
            current = spans[parent]
            if kind(current) == expected:
                return current
            parent = current["begin"]["parent_id"]
        return None

    def children(parent, expected):
        return [span for span in spans.values() if kind(span) == expected
                and span["begin"]["parent_id"] == parent["begin"]["span_id"]]

    def output(span):
        return span["result"].get("output") if span else None

    def singleton(parent, expected):
        found = children(parent, expected)
        check("one_"+expected, len(found) == 1, parent_id=parent["begin"]["span_id"])
        return found[0] if len(found) == 1 else None

    # Include every HTTP attempt, not only the successful model decisions.
    envelopes = {}
    for span in spans.values():
        if kind(span) != "llm.transport":
            continue
        sid = span["begin"]["span_id"]
        decision, cycle = ancestor(span, "reasoning.decision"), ancestor(span, "heartbeat.cycle")
        retained = output(span) or {}
        receipt = retained.get("receipt", {})
        item = {"span_id": sid, "parent_id": span["begin"]["parent_id"],
                "decision_id": decision["begin"]["span_id"] if decision else None,
                "cycle": cycle["input"].get("cycle") if cycle else None,
                "status": span["result"].get("status"), "http_status": receipt.get("status_code"),
                "error_type": span["result"].get("error_type"), "error": span["result"].get("error"),
                "model": span["input"].get("payload", {}).get("model"),
                "response_body_sha256": receipt.get("response_body", {}).get("sha256")}
        report["calls"].append(item)
        try:
            if receipt.get("request_body"):
                request = strict_json(read_ref(receipt["request_body"]))
                check("wire_request_matches_payload", same(request, span["input"].get("payload")), call_id=sid)
            if receipt.get("response_body"):
                raw = read_ref(receipt["response_body"])
                item["response_bytes"] = len(raw)
                if receipt.get("status_code") == 200:
                    envelope = strict_json(raw)
                    envelopes[sid] = envelope
                    check("raw_response_matches_decoded", same(envelope, retained.get("response")), call_id=sid)
                    item.update(done=envelope.get("done"), done_reason=envelope.get("done_reason"))
            if span["result"].get("status") == "returned":
                check("returned_http_has_raw_receipts", bool(receipt.get("request_body")) and sid in envelopes, call_id=sid)
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
            check("transport_receipt_readable", False, call_id=sid, error=str(exc))

    cycles = [span for span in spans.values() if kind(span) == "heartbeat.cycle"]
    check("has_cognitive_cycles", bool(cycles))
    for cycle in cycles:
        cycle_no, cycle_id = cycle["input"].get("cycle"), cycle["begin"]["span_id"]
        think = singleton(cycle, "heartbeat.think")
        act = singleton(cycle, "heartbeat.act")
        learn = singleton(cycle, "heartbeat.learn")
        decision = singleton(think, "reasoning.decision") if think else None
        if not all((think, act, learn, decision)):
            continue
        thought = output(decision)
        item = {"cycle": cycle_no, "span_id": decision["begin"]["span_id"],
                "parent_id": decision["begin"]["parent_id"], "cycle_id": cycle_id,
                "thought": thought, "action_type": (thought or {}).get("action_type"),
                "tool_calls": [], "memory_snapshots": []}
        report["decisions"].append(item)
        context = {"cycle": cycle_no, "decision_id": item["span_id"]}
        check("reasoning_input_matches_cycle_focus", same(decision["input"].get("focus"), think["input"].get("focus"))
              and same(decision["input"].get("context", {}).get("cycle"), cycle_no), **context)
        check("decision_think_act_identical", same(thought, output(think))
              and same(thought, act["input"].get("thought")), **context)
        check("decision_precedes_action", decision["end"]["sequence"] < act["begin"]["sequence"], **context)
        attempts = children(decision, "llm.transport")
        check("decision_has_model_attempt", bool(attempts), **context)
        returned = [attempt for attempt in attempts if attempt["result"].get("status") == "returned"]
        if returned:
            attempt = returned[-1]
            envelope = envelopes.get(attempt["begin"]["span_id"], {})
            incomplete = envelope.get("done") is False or envelope.get("done_reason") == "length"
            if incomplete:
                check("incomplete_model_action_rejected", thought.get("action_type") == "think_more"
                      and thought.get("error") == "incomplete_model_response" and not children(act, "atlas.scientific_tool"), **context)
            else:
                check("accepted_model_response_complete", envelope.get("done") is True, **context)
                try:
                    message = envelope["message"]
                    raw_content = message.get("content", "")
                    if not raw_content.strip():
                        raw_content = message.get("thinking", "")
                    parsed, item["raw_action_format"] = raw_action_json(raw_content)
                    if not isinstance(parsed, dict):
                        raise ValueError("raw model action must be an object")
                    enriched = copy.deepcopy(parsed)
                    focus = decision["input"].get("focus", {})
                    enriched.update(source=focus.get("source", "unknown"),
                                    focus_content=focus.get("content", "")[:200],
                                    cycle=decision["input"].get("context", {}).get("cycle", 0))
                    enriched.setdefault("action_type", "think_more")
                    if isinstance(parsed.get("action_details"), dict):
                        enriched.update(parsed["action_details"])
                    check("raw_action_matches_executed_decision", same(enriched, thought), **context)
                    parsed_events = [event for event in events if event["kind"] == "reasoning.parsed_response"
                                     and event["parent_id"] == item["span_id"]]
                    check("raw_action_matches_parse_event", len(parsed_events) == 1 and same(
                        payloads[parsed_events[0]["sequence"]].get("thought"), parsed), **context)
                except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
                    check("raw_action_independently_parseable", False, error=str(exc), **context)
        else:
            check("failed_transport_does_not_execute_tool", thought.get("action_type") == "think_more"
                  and not children(act, "atlas.scientific_tool"), **context)

        action_result = output(act)
        check("learning_receives_exact_action", same(learn["input"].get("thought"), thought)
              and same(learn["input"].get("action_result"), action_result), **context)
        check("action_precedes_learning", act["end"]["sequence"] < learn["begin"]["sequence"], **context)
        snapshots = [event for event in events if event["kind"] == "memory.snapshot"
                     and event["parent_id"] == learn["begin"]["span_id"]]
        check("learning_snapshot_present", len(snapshots) == 1, **context)
        for event in snapshots:
            snapshot = payloads[event["sequence"]]
            check("snapshot_matches_cycle", snapshot.get("cycle") == cycle_no
                  and snapshot.get("state") == "after_learning", **context)
            item["memory_snapshots"].append({"sequence": event["sequence"], "parent_id": event["parent_id"],
                                             "payload_sha256": event["payload"]["sha256"]})

        tools = children(act, "atlas.scientific_tool")
        if thought.get("action_type") == "run_scientific_tool" and action_result.get("success") is True:
            check("successful_action_has_one_tool_call", len(tools) == 1, **context)
        if tools:
            check("tool_was_model_selected", thought.get("action_type") == "run_scientific_tool", **context)
        for tool in tools:
            tool_id, supplied = tool["begin"]["span_id"], tool["input"]
            item["tool_calls"].append(tool_id)
            check("tool_call_matches_decision", supplied.get("tool_name") == thought.get("tool_name")
                  and same(supplied.get("tool_input"), thought.get("tool_input"))
                  and supplied.get("domain") == thought.get("domain", "mathematics"), tool_id=tool_id, **context)
            if supplied.get("tool_name") != "h2_rhf_certificate":
                check("tool_within_h2_audit_scope", False, tool_id=tool_id, **context)
                continue
            entry = {"cycle": cycle_no, "tool_id": tool_id, "parent_id": tool["begin"]["parent_id"],
                     "tool_input": supplied.get("tool_input"), "numeric_valid": None, "status": None}
            report["h2_certificates"].append(entry)
            try:
                certificate = strict_json(output(tool))
                check("tool_result_matches_action_result", same(output(tool), action_result.get("result")), tool_id=tool_id)
                entry["status"] = certificate.get("status")
                if certificate.get("status") == "error":
                    entry["error"] = certificate.get("error")
                    check("tool_error_not_accepted", action_result.get("success") is False, tool_id=tool_id)
                    continue
                if certificate.get("schema") != SCHEMA:
                    raise ValueError("unsupported H2 schema")
                audit = verify_h2_rhf_certificate(certificate)
                entry.update(numeric_valid=audit.get("valid") is True, independent_verification=audit,
                             distance_angstrom=certificate.get("geometry", {}).get("distance_angstrom"),
                             energy_hartree=certificate.get("state", {}).get("total_energy"))
                expected_input = canonical_distance_input(supplied["tool_input"])
                entry["exact_rational_input"] = expected_input
                check("certificate_bound_to_exact_tool_input", same(certificate.get("input"), expected_input), tool_id=tool_id)
                audits = [verification for verification in children(act, "atlas.certificate_verification")
                          if same(verification["input"].get("certificate"), certificate)]
                check("one_bound_runtime_verification", len(audits) == 1, tool_id=tool_id)
                if len(audits) == 1:
                    verification = audits[0]
                    entry["verification_id"] = verification["begin"]["span_id"]
                    check("verification_follows_tool", tool["end"]["sequence"] < verification["begin"]["sequence"], tool_id=tool_id)
                    check("runtime_audit_matches_recomputation", same(output(verification), audit), tool_id=tool_id)
                if action_result.get("success") is True:
                    check("accepted_h2_is_verified", certificate.get("status") == "verified_numerical_consistency"
                          and audit.get("valid") is True, tool_id=tool_id)
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
                entry.update(numeric_valid=False, error=str(exc))
                check("h2_certificate_parseable", False, tool_id=tool_id, error=str(exc))

    # No orphan H2 tools or decisions outside a cognitive cycle can be omitted.
    decision_ids = {item["span_id"] for item in report["decisions"]}
    check("all_decisions_linked_to_cycles", all(span["begin"]["span_id"] in decision_ids
          for span in spans.values() if kind(span) == "reasoning.decision"))
    tool_ids = {sid for item in report["decisions"] for sid in item["tool_calls"]}
    check("all_tools_linked_to_decisions", all(span["begin"]["span_id"] in tool_ids
          for span in spans.values() if kind(span) == "atlas.scientific_tool"))
    report["trace_valid"] = all(item["valid"] for item in report["causal_checks"])
    numeric = [item["numeric_valid"] for item in report["h2_certificates"] if item["numeric_valid"] is not None]
    report["numeric_valid"] = bool(numeric) and all(numeric)
    metadata = payloads[events[0]["sequence"]].get("metadata", {})
    lifecycle_linked = all(ancestor(cycle, "amy.lifecycle") is not None for cycle in cycles)
    fixture = metadata.get("fixture") is True or metadata.get("origin") == "hermetic_test"
    report["native_attribution"].update(
        declared_entrypoint=metadata.get("entrypoint"), fixture=fixture,
        lifecycle_linked=lifecycle_linked,
        consistent_with_recorded_native_path=report["trace_valid"] and lifecycle_linked and not fixture
        and metadata.get("entrypoint") == "amy.AMY.start",
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--expected-root")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = verify_native_h2_run(args.directory, expected_root=args.expected_root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        report = {"trace_valid": False, "numeric_valid": False, "error": f"{type(exc).__name__}: {exc}"}
    serialized = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)+"\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized)
    else:
        print(serialized, end="")
    return 0 if report["trace_valid"] and report["numeric_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
