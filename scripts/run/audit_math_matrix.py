#!/usr/bin/env python3
"""Audit sealed mathematical calibration campaigns as one reproducible matrix."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from cognition.math_discovery import CampaignLedger, CampaignProvenance, CampaignStore
from cognition.math_discovery.storage import atomic_write


REPO_ROOT = Path(__file__).resolve().parents[2]


def _expected_verdict(expected: dict[str, Any]) -> str | None:
    value = expected.get("expected_verdict")
    return str(value).lower() if value is not None else None


def audit_case(case: dict[str, Any], *, campaign_root: Path) -> dict[str, Any]:
    campaign_id = str(case["campaign_id"])
    expected_path = (REPO_ROOT / str(case["expected_file"])).resolve()
    expected_bytes = expected_path.read_bytes()
    expected = json.loads(expected_bytes)
    expected_hash = hashlib.sha256(expected_bytes).hexdigest()
    store = CampaignStore(campaign_root, campaign_id)
    protocol = json.loads((store.path / "protocol.json").read_text(encoding="utf-8"))
    claims = CampaignLedger(store).claims()
    if len(claims) != 1:
        raise ValueError(f"{campaign_id} must contain exactly one claim")
    claim = next(iter(claims.values()))
    events = store.event_log.records()
    verdicts = [
        event["payload"]["result"]["parsed"]["verdict"]
        for event in events
        if event["event_type"] == "job_completed"
    ]
    tool_statuses = [
        event["payload"]["result_status"]
        for event in events
        if event["event_type"] == "tool_call"
    ]
    expected_verdict = _expected_verdict(expected)
    expected_tool_status = expected.get("expected_tool_status")
    verdict_match = (
        expected_verdict is None
        or bool(verdicts)
        and all(verdict == expected_verdict for verdict in verdicts)
    )
    tool_match = (
        expected_tool_status is None
        or bool(tool_statuses)
        and expected_tool_status in tool_statuses
    )
    hash_match = protocol.get("expected_answer_sha256") == expected_hash
    claim_status_match = claim.status.value == case["expected_claim_status"]
    provenance = CampaignProvenance(store).verify()
    passed = all(
        (
            hash_match,
            claim_status_match,
            verdict_match,
            tool_match,
            provenance["integrity_verified"],
        )
    )
    return {
        "benchmark_id": case["benchmark_id"],
        "campaign_id": campaign_id,
        "class": case["class"],
        "passed": passed,
        "sealed_hash_match": hash_match,
        "expected_claim_status": case["expected_claim_status"],
        "actual_claim_status": claim.status.value,
        "claim_status_match": claim_status_match,
        "claim_truth_verified": claim.truth_verified,
        "verification_method": claim.verification_method,
        "expected_verdict": expected_verdict,
        "llm_verdict_counts": dict(sorted(Counter(verdicts).items())),
        "llm_verdict_match": verdict_match,
        "expected_tool_status": expected_tool_status,
        "tool_statuses": tool_statuses,
        "tool_status_match": tool_match,
        "event_count": provenance["event_chain"]["event_count"],
        "ledger_event_count": provenance["ledger_chain"]["event_count"],
        "artifact_count": provenance["artifact_count"],
        "integrity_verified": provenance["integrity_verified"],
    }


def audit_matrix(matrix_path: Path, *, campaign_root: Path) -> dict[str, Any]:
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    cases = [audit_case(case, campaign_root=campaign_root) for case in matrix["cases"]]
    return {
        "matrix_id": matrix["matrix_id"],
        "schema_version": matrix["schema_version"],
        "passed": all(case["passed"] for case in cases),
        "case_count": len(cases),
        "passed_cases": sum(case["passed"] for case in cases),
        "cases": cases,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--matrix",
        default=str(REPO_ROOT / "benchmarks/math_discovery/pilots/matrix-v2.json"),
    )
    parser.add_argument("--campaign-root", default=str(REPO_ROOT / "campaigns"))
    parser.add_argument("--output")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    result = audit_matrix(
        Path(args.matrix).resolve(),
        campaign_root=Path(args.campaign_root).resolve(),
    )
    encoded = json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if args.output:
        atomic_write(Path(args.output).resolve(), encoded.encode())
    print(encoded, end="")
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
