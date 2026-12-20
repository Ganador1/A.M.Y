#!/usr/bin/env python3
"""Adversarial SHA-256, Merkle, Provenance, and Scientific Audit for A.M.Y portfolio pass."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core.execution_evidence import verify_run  # noqa: E402
from core.provenance import ProvenanceManager  # noqa: E402
from core.scientific_certificate_checks import check_scientific_certificate  # noqa: E402
from scripts.verify.audit_native_autonomy import audit_run  # noqa: E402


def file_sha256(path: Path) -> dict | None:
    if not path.is_file():
        return None
    data = path.read_bytes()
    return {
        "path": str(path),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def audit_cell(cell_info: dict) -> dict:
    cell_name = cell_info["cell"]
    cell_dir = Path(cell_info["cell_dir"])
    run_dirs = sorted((cell_dir / "data" / "execution_evidence").glob("run_*"))

    evidence_summary = None
    merkle_verify = None
    native_audit = None
    if run_dirs:
        run_dir = run_dirs[-1]
        merkle_verify = verify_run(run_dir)
        native_audit = audit_run(run_dir)
        evidence_summary = {
            "run_dir": str(run_dir),
            "integrity_verified": bool(merkle_verify.get("integrity_verified")),
            "root_sha256": merkle_verify.get("root_sha256"),
            "event_count": merkle_verify.get("event_count"),
            "seal_file": file_sha256(run_dir / "seal.json"),
            "events_file": file_sha256(run_dir / "events.jsonl"),
        }

    # Verify every experiment directory under <cell_dir>/data/experiments
    exp_root = cell_dir / "data" / "experiments"
    prov_mgr = ProvenanceManager(base_dir=exp_root) if exp_root.exists() else None
    experiments = []
    lean_certificates = []
    domain_certificates = []
    python_experiments = []
    other_tool_calls = []

    if exp_root.exists() and prov_mgr is not None:
        for exp_dir in sorted(p for p in exp_root.iterdir() if p.is_dir()):
            exp_id = exp_dir.name
            v = prov_mgr.verify_experiment_id(exp_id)
            rec = v.get("record") or {}
            tool_name = (rec.get("tool") or {}).get("name", "unknown")
            tool_input = (rec.get("tool") or {}).get("input", "")
            raw_output = ""
            out_path = exp_dir / "output.txt"
            if out_path.is_file():
                raw_output = out_path.read_text(encoding="utf-8", errors="replace")

            exp_entry = {
                "experiment_id": exp_id,
                "tool_name": tool_name,
                "domain": rec.get("domain"),
                "success_recorded": (rec.get("tool") or {}).get("success"),
                "duration_seconds": (rec.get("tool") or {}).get("duration_seconds"),
                "journal_sequence": (rec.get("integrity") or {}).get("journal_sequence"),
                "provenance_verified": bool(v.get("integrity_verified")),
                "provenance_file": file_sha256(exp_dir / "provenance.json"),
                "output_file": file_sha256(out_path),
                "theorem_lean_file": file_sha256(exp_dir / "theorem.lean"),
            }
            experiments.append(exp_entry)

            if tool_name == "lean4_prove_certificate":
                cert_audit = check_scientific_certificate(
                    "lean4_prove_certificate", raw_output, expected_input=tool_input
                )
                lean_src = (exp_dir / "theorem.lean").read_text(encoding="utf-8", errors="replace") if (exp_dir / "theorem.lean").is_file() else ""
                parsed_out = {}
                try:
                    parsed_out = json.loads(raw_output)
                except Exception:
                    pass
                lean_certificates.append(
                    {
                        "experiment_id": exp_id,
                        "theorem_name": parsed_out.get("theorem_name"),
                        "status": parsed_out.get("status"),
                        "proven": parsed_out.get("proven"),
                        "uses_sorry": parsed_out.get("uses_sorry"),
                        "introduces_axioms": parsed_out.get("introduces_axioms"),
                        "cert_audit_valid": bool(cert_audit and cert_audit.get("valid")),
                        "cert_audit_errors": cert_audit.get("errors", []) if cert_audit else [],
                        "code_hash": parsed_out.get("code_hash"),
                        "theorem_lean_path": str(exp_dir / "theorem.lean") if (exp_dir / "theorem.lean").is_file() else None,
                        "theorem_lean_preview": lean_src[:1200],
                    }
                )
            elif tool_name == "sandbox_python":
                parsed_out = {}
                try:
                    parsed_out = json.loads(raw_output)
                except Exception:
                    pass
                python_experiments.append(
                    {
                        "experiment_id": exp_id,
                        "hypothesis": parsed_out.get("hypothesis", "")[:300],
                        "success": parsed_out.get("success"),
                        "stdout_preview": str(parsed_out.get("stdout", ""))[:1500],
                        "stderr_preview": str(parsed_out.get("stderr", ""))[:400],
                    }
                )
            else:
                if tool_name in (
                    "h2_rhf_certificate",
                    "ssh_gap_certificate",
                    "population_selection_certificate",
                ):
                    dom_audit = check_scientific_certificate(
                        tool_name, raw_output, expected_input=tool_input
                    )
                    domain_certificates.append(
                        {
                            "experiment_id": exp_id,
                            "tool_name": tool_name,
                            "valid": bool(dom_audit and dom_audit.get("valid")),
                            "input_bound": bool(dom_audit and dom_audit.get("input_bound")),
                            "certificate_kind": dom_audit.get("certificate_kind") if dom_audit else None,
                            "certificate_sha256": dom_audit.get("certificate_sha256") if dom_audit else None,
                            "errors": dom_audit.get("errors", []) if dom_audit else [],
                            "summary": dom_audit.get("summary") if dom_audit else None,
                        }
                    )
                other_tool_calls.append(
                    {
                        "experiment_id": exp_id,
                        "tool_name": tool_name,
                        "success_recorded": (rec.get("tool") or {}).get("success"),
                        "output_preview": raw_output[:800],
                    }
                )

    # Extract final thought / finish_session / assessment and LLM telemetry from native_audit + events
    cycles_completed = 0
    llm_calls = 0
    truncations = 0
    tokens_prompt = 0
    tokens_output = 0
    actions_tally: dict[str, int] = {}
    session_finish_payload = None
    last_thought_content = ""
    last_assessment = None
    inherited_blobs_payload = None
    rehydrated_payload = None

    if native_audit:
        metrics = native_audit.get("metrics") or {}
        cycles_completed = int(metrics.get("cycles_closed") or 0)
        actions_tally = dict(metrics.get("action_counts") or {})
        llm_calls = int(metrics.get("transport_attempts") or 0)
        truncations = int((metrics.get("completion_counts") or {}).get("incomplete") or 0)
        pc = metrics.get("provider_counters") or {}
        tokens_prompt = int((pc.get("prompt_eval_count") or {}).get("sum") or 0)
        tokens_output = int((pc.get("eval_count") or {}).get("sum") or 0)

    if run_dirs:
        run_dir = run_dirs[-1]
        for line in (run_dir / "events.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("kind") in (
                "run.session_finish",
                "reasoning.parsed_response",
                "heartbeat.act.end",
                "memory.inherited_blobs",
                "heartbeat.continuation_rehydrated",
            ):
                blob = run_dir / ev["payload"]["path"]
                payload = json.loads(blob.read_text(encoding="utf-8", errors="replace"))
                if ev["kind"] == "run.session_finish":
                    session_finish_payload = payload
                elif ev["kind"] == "memory.inherited_blobs":
                    inherited_blobs_payload = payload
                elif ev["kind"] == "heartbeat.continuation_rehydrated":
                    rehydrated_payload = payload
                elif ev["kind"] == "reasoning.parsed_response":
                    th = payload.get("thought") or {}
                    if th.get("content"):
                        last_thought_content = th["content"]
                    if isinstance(th.get("assessment"), dict):
                        last_assessment = th["assessment"]

    # Check memory & journal files
    mission_dir = cell_dir / "data" / "missions" / cell_info["slug"]
    artifacts = {
        "config_yaml": file_sha256(cell_dir / "config.yaml"),
        "provenance_journal": file_sha256(exp_root / "provenance_journal.jsonl"),
        "episodic_memory": file_sha256(mission_dir / "episodic_memory.jsonl"),
        "execution_receipts": file_sha256(mission_dir / "execution_receipts.jsonl"),
        "knowledge_graph": file_sha256(mission_dir / "knowledge_graph.json"),
        "reports": [file_sha256(p) for p in sorted((cell_dir / "reports").glob("*")) if p.is_file()],
        "papers": [file_sha256(p) for p in sorted((cell_dir / "papers").glob("*")) if p.is_file()],
        "missions_visited": (
            sorted(p.name for p in (cell_dir / "data" / "missions").iterdir() if p.is_dir())
            if (cell_dir / "data" / "missions").is_dir()
            else []
        ),
        "skills": [file_sha256(p) for p in sorted((cell_dir / "data" / "skill_library").rglob("*")) if p.is_file()],
    }

    all_prov_ok = all(e["provenance_verified"] for e in experiments) if experiments else False
    lean_proven_items = [l for l in lean_certificates if l["proven"] and l["cert_audit_valid"]]
    lean_proven_count = len(lean_proven_items)
    unique_lean_proven_count = len({(l.get("theorem_name"), l.get("code_hash")) for l in lean_proven_items})
    domain_cert_proven_count = sum(1 for d in domain_certificates if d["valid"] and d["input_bound"])
    cell_tools = cell_info.get("tools")
    off_domain_tools = (
        [
            o["tool_name"]
            for o in other_tool_calls
            if o["tool_name"] not in set(cell_tools)
        ]
        if isinstance(cell_tools, list)
        else []
    )

    inherited_exp_count = int((cell_info.get("inherited") or {}).get("inherited_experiments_count") or 0)
    new_experiments = [
        e for e in experiments if (e.get("journal_sequence") or 0) > inherited_exp_count
    ]
    new_exp_ids = {e["experiment_id"] for e in new_experiments}
    new_python_experiments = [p for p in python_experiments if p["experiment_id"] in new_exp_ids]
    new_lean_certificates = [l for l in lean_certificates if l["experiment_id"] in new_exp_ids]
    new_lean_proven_items = [l for l in new_lean_certificates if l["proven"] and l["cert_audit_valid"]]
    new_lean_proven = len(new_lean_proven_items)
    unique_new_lean_proven = len({(l.get("theorem_name"), l.get("code_hash")) for l in new_lean_proven_items})
    parent_root_sha = cell_info.get("parent_root_sha256")
    inherited_root_match = bool(
        parent_root_sha
        and inherited_blobs_payload
        and any(
            o.get("origin_root_sha256") == parent_root_sha
            for o in (inherited_blobs_payload.get("origins") or [])
        )
    )

    return {
        "cell": cell_name,
        "model": cell_info.get("model"),
        "parent_cell": cell_info.get("parent_cell"),
        "parent_root_sha256": parent_root_sha,
        "slug": cell_info["slug"],
        "title": cell_info["title"],
        "discipline": cell_info["discipline"],
        "cycles_completed": cycles_completed,
        "actions_tally": actions_tally,
        "llm_calls": llm_calls,
        "truncations": truncations,
        "tokens": {"prompt": tokens_prompt, "output": tokens_output},
        "continuation": {
            "inherited_experiments_count": inherited_exp_count,
            "inherited_root_match": inherited_root_match,
            "rehydrated": rehydrated_payload,
            "new_experiments_count": len(new_experiments),
            "new_python_experiments_count": len(new_python_experiments),
            "new_lean_calls_count": len(new_lean_certificates),
            "new_lean_proven_count": new_lean_proven,
            "unique_new_lean_proven_count": unique_new_lean_proven,
        },
        "evidence": evidence_summary,
        "all_experiments_count": len(experiments),
        "all_experiments_provenance_verified": all_prov_ok,
        "experiments": experiments,
        "python_experiments_count": len(python_experiments),
        "python_experiments": python_experiments,
        "lean_calls_count": len(lean_certificates),
        "lean_kernel_proven_and_bound_count": lean_proven_count,
        "unique_lean_kernel_proven_count": unique_lean_proven_count,
        "lean_certificates": lean_certificates,
        "domain_certificates_count": len(domain_certificates),
        "domain_certificates_proven_count": domain_cert_proven_count,
        "domain_certificates": domain_certificates,
        "other_tool_calls": other_tool_calls,
        "off_domain_tools_detected": off_domain_tools,
        "session_finish": session_finish_payload,
        "last_assessment": last_assessment,
        "last_thought_content": last_thought_content[:2500],
        "artifacts": artifacts,
    }


def audit_campaign(campaign_dir: Path) -> dict:
    campaign_dir = campaign_dir.resolve()
    plan = json.loads((campaign_dir / "campaign_plan.json").read_text(encoding="utf-8"))
    run_state = (
        json.loads((campaign_dir / "campaign_run.json").read_text(encoding="utf-8"))
        if (campaign_dir / "campaign_run.json").exists()
        else {}
    )

    cell_reports = [audit_cell(c) for c in plan["cells"]]
    for cr in cell_reports:
        rc_info = (run_state.get("cells") or {}).get(cr["cell"], {})
        cr["exit_code"] = rc_info.get("exit_code")
        cr["started_utc"] = rc_info.get("started_utc")
        cr["finished_utc"] = rc_info.get("finished_utc")

    report = {
        "schema": "amy.portfolio_pass.audit.v1",
        "campaign_dir": str(campaign_dir),
        "plan_file": file_sha256(campaign_dir / "campaign_plan.json"),
        "run_file": file_sha256(campaign_dir / "campaign_run.json"),
        "totals": {
            "cells": len(cell_reports),
            "clean_exit_0": sum(1 for r in cell_reports if r.get("exit_code") == 0),
            "merkle_verified": sum(
                1 for r in cell_reports if (r.get("evidence") or {}).get("integrity_verified")
            ),
            "provenance_verified_cells": sum(
                1 for r in cell_reports if r.get("all_experiments_provenance_verified")
            ),
            "total_experiments": sum(r["all_experiments_count"] for r in cell_reports),
            "total_python_experiments": sum(r["python_experiments_count"] for r in cell_reports),
            "total_lean_calls": sum(r["lean_calls_count"] for r in cell_reports),
            "total_lean_kernel_proven": sum(
                r["lean_kernel_proven_and_bound_count"] for r in cell_reports
            ),
            "unique_lean_kernel_proven_count": sum(
                r["unique_lean_kernel_proven_count"] for r in cell_reports
            ),
            "total_domain_certificates_proven": sum(
                r.get("domain_certificates_proven_count", 0) for r in cell_reports
            ),
            "total_llm_calls": sum(r["llm_calls"] for r in cell_reports),
            "total_truncations": sum(r["truncations"] for r in cell_reports),
            "off_domain_tools": sum(len(r["off_domain_tools_detected"]) for r in cell_reports),
        },
        "cells": cell_reports,
    }
    out_path = campaign_dir / "sha256_manifest_and_audit.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-dir", required=True, type=Path)
    args = parser.parse_args()
    rep = audit_campaign(args.campaign_dir)
    print(json.dumps({"totals": rep["totals"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
