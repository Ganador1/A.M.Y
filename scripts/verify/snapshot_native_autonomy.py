"""Take a read-only, immutable operational + scientific autonomy snapshot."""
from pathlib import Path
import argparse
from collections import Counter
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.verify.audit_native_autonomy import audit_run, markdown
from scripts.verify.audit_autonomy_science import audit_scientific_result


def snapshot(session, destination):
    status = json.loads((session / "status.json").read_bytes())
    directory = Path(status["evidence_path"])
    expected = (status.get("integrity") or {}).get("root_sha256")
    operational = audit_run(directory, expected_root=expected)
    if not operational["prefix"]["chain_and_payload_hashes_valid"]:
        raise ValueError("Retained event prefix failed integrity checks")
    lines = directory.joinpath("events.jsonl").read_bytes().splitlines(keepends=True)
    raw = b"".join(lines[:operational["prefix"]["complete_event_count"]])
    if hashlib.sha256(raw).hexdigest() != operational["prefix"]["sha256"]:
        raise ValueError("Previously observed event prefix changed")
    started = {}
    results = []
    for line in raw.splitlines():
        event = json.loads(line)
        kind = event["kind"]
        if kind not in ("atlas.scientific_tool.begin", "atlas.scientific_tool.end"):
            continue
        blob = (directory / event["payload"]["path"]).read_bytes()
        if hashlib.sha256(blob).hexdigest() != event["payload"]["sha256"]:
            raise ValueError("Tool payload changed after operational audit")
        payload = json.loads(blob)
        if kind.endswith(".begin"):
            started[event["span_id"]] = payload["input"]
        else:
            tool = started.pop(event["span_id"])
            raw_output = payload.get("output")
            check = audit_scientific_result(tool["tool_name"], tool["tool_input"], raw_output)
            results.append({"span_id": event["span_id"], "end_event_hash": event["event_hash"],
                            "tool_name": tool["tool_name"], "tool_input": tool["tool_input"],
                            "output_payload_sha256": event["payload"]["sha256"], "audit": check})
    destination.mkdir(parents=True, exist_ok=False)
    science = {"results": results, "pending_tool_spans": len(started),
               "counts": dict(Counter(row["audit"]["status"] for row in results)),
               "scope": "Independent checks of actually executed model instances; not verification of prose, novelty or empirical truth."}
    report = {"status_observation": status, "operational": operational, "science": science,
              "observer_changes_to_agent": 0,
              "source_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [Path(__file__).resolve(), ROOT / "scripts/verify/audit_native_autonomy.py",
                                          ROOT / "scripts/verify/audit_autonomy_science.py"]}}
    destination.joinpath("snapshot.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    destination.joinpath("REPORT.md").write_text(markdown(operational) + "\n\nOráculos de resultados ejecutados: `" +
        json.dumps(science["counts"]) + "`. Las conclusiones del modelo deben analizarse por separado.\n")
    print(json.dumps({"snapshot": str(destination), "cycles": operational["metrics"]["cycles_closed"],
                      "transport_attempts": operational["metrics"]["transport_attempts"], "science": science["counts"],
                      "provisional": operational["provisional"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("session", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    snapshot(args.session.resolve(), args.destination.resolve())
