"""Verify a code-authoring ML run, including source revisions and bindings."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "atlas"))
os.environ.setdefault("AMY_ML_CODE_PROTOCOL", "pilot-v1")
with contextlib.redirect_stdout(sys.stderr):
    from app import ml_code_architecture_lab as code_lab

spec = importlib.util.spec_from_file_location(
    "frozen_ml_architecture_verifier", Path(__file__).with_name("verify_ml_architecture_lab.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


def verify(root: Path, retrain: bool = False) -> dict:
    root = Path(root)
    result = base.verify(root, retrain)
    if result.get("passed") is not True:
        return result
    try:
        index_path = root / "code-workspace/index.json"
        index = code_lab.lab.read_json(index_path) if index_path.exists() else {"schema": code_lab.SCHEMA, "revisions": []}
        assert index["schema"] == code_lab.SCHEMA
        receipt_path = root / "literature-receipts.jsonl"
        receipts = ([json.loads(line) for line in receipt_path.read_text().splitlines() if line.strip()]
                    if receipt_path.exists() else [])
        receipts_by_id = {row["id"]: row for row in receipts}
        assert len(receipts_by_id) == len(receipts), "unique literature receipts"
        checked = 0
        for row in index["revisions"]:
            folder = root / "code-workspace" / row["id"]
            source = folder / "candidate.py"
            raw = source.read_bytes()
            assert hashlib.sha256(raw).hexdigest() == row["source_sha256"], "candidate source hash"
            assert code_lab.compile_candidate(raw.decode("utf-8")) == row["architecture"], "compiled architecture"
            manifest = code_lab.lab.read_json(folder / "manifest.json")
            assert manifest == {**row, "evaluated_trial_id": None}, "immutable write manifest"
            if row["evaluated_trial_id"]:
                binding = code_lab.lab.read_json(folder / "evaluation-binding.json")
                assert binding["revision"] == row["id"] and binding["source_sha256"] == row["source_sha256"]
                assert binding["trial_id"] == row["evaluated_trial_id"] and binding["architecture"] == row["architecture"]
            for identifier in row.get("literature_receipts", []):
                assert identifier in receipts_by_id, "bound literature receipt exists"
                raw_receipt = json.dumps(receipts_by_id[identifier], sort_keys=True, separators=(",", ":")).encode()
                assert hashlib.sha256(raw_receipt).hexdigest() == row["literature_receipt_sha256"][identifier]
            checked += 1
        events = code_lab._code_events(root)
        failures = {}
        previous = None
        for event in events:
            assert event["previous_event_sha256"] == previous, "code event chain"
            claimed = event["event_sha256"]
            unsigned = {key: value for key, value in event.items() if key != "event_sha256"}
            assert hashlib.sha256(json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == claimed
            if event["outcome"] == "failure": failures[event["id"]] = event
            if event.get("recovery_of"):
                assert event["recovery_of"] in failures and failures[event["recovery_of"]]["operation"] == event["operation"]
            previous = claimed
        return {**result, "code_revision_checks": checked, "literature_receipt_checks": len(receipts),
                "code_event_checks": len(events), "recovery_metrics": code_lab._recovery_summary(root),
                "code_workspace_verified": True}
    except Exception as exc:
        return {**result, "passed": False, "code_workspace_verified": False,
                "code_error": type(exc).__name__ + ": " + str(exc)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--retrain", action="store_true")
    args = parser.parse_args()
    output = verify(args.root, args.retrain)
    print(json.dumps(output, indent=2))
    raise SystemExit(output.get("passed") is not True)
