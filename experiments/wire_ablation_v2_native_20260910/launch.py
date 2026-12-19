"""Bounded, unattended AMY.start session; models choose all scientific actions.

The operator supplies a laboratory contract and hard resource limits only.
No random mission table, injected answer, hot patch or automatic restart.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import resource
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from core.execution_evidence import canonical, record_event, verify_run

MODEL = 'deepseek-v4-flash:0731'
WIRE = 'tool_calls'
from experiments.wire_ablation_v2_native_20260910.lab_tools import TOOLS, LaboratoryTools
LIMITS = {'duration_seconds': 480, 'max_cycles': 8, 'max_transport_attempts': 16, 'interval_seconds': 10, 'reflection_interval': 8, 'max_tokens': 8192, 'num_ctx': 32768, 'request_timeout_seconds': 120, 'shutdown_grace_seconds': 180, 'reflection_max_tokens': 8192}
LAB = 'Compare warm simplex and interior-point search from the same seed on 1920 cells, retaining exact certificates and ranking.'
CONTRACT = Path(__file__).with_name('contract.txt').read_text()
LAB_KIND = 'mathematics'
VALIDATE = None

def configure(model, task, wire):
    global MODEL, WIRE, LAB_KIND, LAB, CONTRACT, TOOLS, LaboratoryTools, VALIDATE
    MODEL=model;LAB_KIND=task;WIRE=wire
    if wire not in ("tool_calls","compact_json"): raise ValueError("Unknown wire interface")
    if task=='biology':
        from experiments.wire_ablation_v2_native_20260910.bio_lab import TOOLS, LaboratoryTools
        from experiments.wire_ablation_v2_native_20260910.bio_validator import validate
        LAB='Design and compare three exact finite population-genetics experiments, preserving predictions and provenance.'
        CONTRACT=Path(__file__).with_name('bio_contract.txt').read_text()
    elif task=='mathematics':
        LAB='Compare warm simplex and interior-point search from the same seed on 1920 cells, retaining exact certificates and ranking.'
        CONTRACT=Path(__file__).with_name('contract.txt').read_text()
        from experiments.wire_ablation_v2_native_20260910.lab_tools import TOOLS, LaboratoryTools
        from experiments.wire_ablation_v2_native_20260910.validator import validate
    else: raise ValueError('Unknown task')
    VALIDATE=validate


def write_json(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(canonical(obj) + b"\n")
    os.replace(tmp, path)


def journal(directory, event, **fields):
    path = directory / "observer.jsonl"
    previous = ""
    if path.exists():
        lines = path.read_bytes().splitlines()
        previous = json.loads(lines[-1])["sha256"] if lines else ""
    entry = {"event": event, "utc": datetime.now(timezone.utc).isoformat(), "previous_sha256": previous, **fields}
    entry["sha256"] = hashlib.sha256(canonical(entry)).hexdigest()
    with path.open("ab") as handle:
        handle.write(canonical(entry) + b"\n")


def checked_preflight(directory, phase):
    import importlib.util
    preflight_path = Path(__file__).with_name("preflight.py")
    declared = json.loads(Path(__file__).with_name("plan.json").read_bytes())
    if hashlib.sha256(preflight_path.read_bytes()).hexdigest() != declared["preflight_sha256"]:
        raise RuntimeError("Post-promotion preflight source changed")
    spec = importlib.util.spec_from_file_location("amy_post_promotion_preflight", preflight_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check_preflight(ROOT, Path(__file__).resolve(), directory, phase=phase)


def prepare(directory):
    directory=Path(directory).resolve()
    here=Path(__file__).resolve().parent
    plan=json.loads((here/'plan.json').read_text())
    expected=next((r for r in plan['cells'] if directory==here/'campaign-01'/r['cell']),None)
    if expected is None or (MODEL,LAB_KIND,WIRE)!=(expected['model'],expected['task'],expected['interface']):
        raise ValueError('Session identity/model/task not registered in the frozen plan')
    preflight = checked_preflight(directory, "prepare")
    from amy import load_config, _evidence_config
    directory.mkdir(parents=True, exist_ok=False)
    protocol = {"schema": "amy.native_autonomy.protocol.v1", "task": LAB_KIND, "mission": LAB, "operating_contract": CONTRACT, "limits": LIMITS,
                "model": MODEL, "allowed_tools": TOOLS, "native_entrypoint": "amy.AMY.start", "decision_interface": WIRE,
                "operator_selects": ["laboratory contract", "resource limits", "model", "initial mission"],
                "AMY_selects": ["questions", "hypotheses", "tool/input", "subgoals", "replication", "pivot", "synthesis"],
                "no_hot_edits": True, "no_restarts": True, "memory": "fresh at start, continuous within session",
                "measurement": ["raw transport completion for every call including reflection/mission generation",
                    "completed cycles and failed cycles", "tool/input diversity and consecutive exact repetitions",
                    "post-error actions observed without operator input", "certificates separate from operational outputs",
                    "self-declared mission transitions separate from independently evaluated conclusions",
                    "reference existence separate from semantic correctness", "automatic internal loop interventions recorded"],
                "success_threshold": None,
                "known_runtime_limits_under_observation": [
                    "reflection rejects explicit done=false or length before parsing; missing completion metadata remains legacy-compatible; auxiliary mission parsing remains under observation",
                    "persistent operating contract survives mission rollover; interpretation and chronology remain unverified",
                    "receipt prompt window may omit entries beyond64 or48000characters"],
                "scope": "Exploratory autonomy profile; no universal autonomy, novelty or unrestricted-tool claim"}
    write_json(directory / "protocol.json", protocol)
    config = load_config(str(ROOT / "config.yaml"))
    if config["heartbeat"].get("experiment_receipt_projection") != "ssh_outward_decimal_v1":
        raise RuntimeError("Post-promotion SSH projection opt-in is required")
    config["mission"] = {"goal": LAB, "description": "Native continuous computational autonomy trial", "urgency": "medium"}
    config["heartbeat"].update(max_cycles=LIMITS["max_cycles"], base_interval_seconds=10,
        focused_interval_seconds=10, idle_interval_seconds=10, max_cycles_before_reflection=8,
        continuous_mission=True, operating_contract=CONTRACT, allowed_actions=["run_scientific_tool", "decompose_goal", "think_more", "finish_session"],
        allowed_scientific_tools=TOOLS, require_tool_certificate=False, require_session_synthesis_validation=True)
    config["llm"].update(total_timeout=120, read_timeout=120, max_concurrency=1,
                          tool_observation_mode="certified_summary", experiment_receipt_context=True, experiment_execution_catalog=True)
    for role in ("reasoner", "fast"):
        config["llm"][role].update(model=MODEL, max_tokens=8192, num_ctx=32768, temperature=.2, think=False)
    config["llm"].setdefault("reflection", {})["max_tokens"] = 8192
    config["atlas"]["model"] = MODEL
    config["memory"].update(namespace_by_mission=True, mission_namespace="continuous-session",
                             mission_memory_root=str(directory / "memory"))
    config["skills"].update(library_path=str(directory / "skills"), use_embedding_recall=False)
    config["research"].update(sources=[], download_pdfs=False)
    config["communication"].update(method="file", report_path=str(directory / "reports"), max_reports_per_day=0)
    sources = [Path(__file__).resolve(), Path(__file__).with_name("plan.json"),
               Path(__file__).with_name("catalog-receipt.json"), Path(__file__).with_name("catalog-response.json"),
               directory / "protocol.json", directory / "effective_config.json",
               directory / "preflight-prepare.json", directory / "preflight-execute.json",
               ROOT / "scripts/verify/audit_native_autonomy.py", ROOT / "scripts/verify/audit_autonomy_science.py",
               ROOT / "scripts/verify/snapshot_native_autonomy.py",
               ROOT / "scripts/verify/verify_native_science_run.py",
               ROOT / "atlas/app/ssh_certificate_tool.py", ROOT / "atlas/app/ssh_spectral_certificate.py",
               ROOT / "atlas/app/ssh_column_witness.py", ROOT / "atlas/app/population_selection_certificate.py",
               ROOT / "atlas/app/population_selection_verifier.py", ROOT / "atlas/app/core/real_matplotlib.py",
               ROOT / "atlas/app/core/base_service.py", ROOT / "atlas/app/security/misuse_guard.py",
               ROOT / "atlas/app/domains/service_locator.py", ROOT / "atlas/app/run_agent_with_tools_legacy.py",
               ROOT / "atlas/run_agent_with_tools.py",
               ROOT / "atlas/app/domains/neuroscience/services/neuroscience_light_service.py",
               ROOT / "atlas/app/domains/climate/services/climate_evidence_service.py",
               ROOT / "atlas/app/domains/climate/data_utils.py"]
    sources.extend(Path(path) for path in preflight["evidence_sources"])
    # Freeze dynamic service helpers too; no production source may change mid-run.
    for package in ("atlas/app/domains/physics", "atlas/app/services", "atlas/app/exceptions", "atlas/app/models"):
        sources.extend(sorted((ROOT / package).rglob("*.py")))
    config["evidence"] = {"enabled": True, "root": str(directory / "runs"),
                          "additional_sources": [str(p) for p in sources],
                          "autonomy_protocol_sha256": hashlib.sha256(canonical(protocol)).hexdigest()}
    write_json(directory / "effective_config.json", _evidence_config(config))
    preflight.update(effective_config_sha256=hashlib.sha256((directory / "effective_config.json").read_bytes()).hexdigest(),
                     protocol_sha256=hashlib.sha256((directory / "protocol.json").read_bytes()).hexdigest())
    write_json(directory / "preflight-prepare.json", preflight)
    return config


def limited_transport(original_transport, state, request_stop):
    """Bound every transport attempt, preserving messages and raw responses."""
    async def budget_transport(endpoint, payload, api_key):
        if payload.get("model") != MODEL or "kimi" in payload.get("model", "").lower():
            request_stop("undeclared_model_requested")
            record_event("operator.model_rejected", {"model": payload.get("model")})
            raise RuntimeError("Only the declared non-Kimi model is enabled")
        if state["transport_attempts"] >= LIMITS["max_transport_attempts"] or state["stop_reason"]:
            request_stop(state["stop_reason"] or "transport_attempt_limit")
            record_event("operator.transport_limit", {"attempts": state["transport_attempts"], "reason": state["stop_reason"]})
            raise RuntimeError("Declared autonomy resource limit reached")
        bounded = copy.deepcopy(payload)
        options = bounded.setdefault("options", {})
        options["num_ctx"] = min(options.get("num_ctx", LIMITS["num_ctx"]), LIMITS["num_ctx"])
        options["num_predict"] = min(options.get("num_predict", LIMITS["max_tokens"]), LIMITS["max_tokens"])
        if options != payload.get("options", {}):
            record_event("operator.request_limits", {"before": payload.get("options", {}), "after": options})
        state["transport_attempts"] += 1
        return await original_transport(endpoint=endpoint, payload=bounded, api_key=api_key)

    return budget_transport


async def execute(directory):
    preflight = checked_preflight(directory, "execute")
    write_json(directory / "preflight-execute.json", preflight)
    from amy import AMY
    from core.atlas_tools import AtlasTools
    import core.provenance as provenance
    config = json.loads((directory / "effective_config.json").read_bytes())
    if (directory / "result.json").exists() or (directory / "runs").exists():
        raise FileExistsError("An autonomy session may never restart in the same directory")
    provenance._provenance = provenance.ProvenanceManager(directory / "experiments")

    mind = AMY(config)
    mind.heartbeat._session_synthesis_validator = VALIDATE
    mind.heartbeat._atlas_tools = LaboratoryTools(output_root=directory/'studies',seconds=60)
    mind.heartbeat._atlas_tools.receipt_history=lambda: list(mind.heartbeat._tool_results_history)
    from experiments.wire_ablation_v2_native_20260910.adapter import install
    install(mind, wire=WIRE)
    started = time.monotonic()
    state = {"pid": os.getpid(), "started_utc": datetime.now(timezone.utc).isoformat(),
             "transport_attempts": 0, "stop_reason": None, "operator_decision_interventions": 0}
    original_transport = mind.reasoning.client._do_request

    def request_stop(reason):
        if state["stop_reason"] is None:
            state["stop_reason"] = reason
            state["stop_requested_elapsed_seconds"] = time.monotonic() - started
            journal(directory, "stop_requested", reason=reason)
        mind.heartbeat._running = False

    mind.reasoning.client._do_request = limited_transport(original_transport, state, request_stop)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, request_stop, "operator_signal_" + sig.name)
    journal(directory, "native_started", **state)
    native = asyncio.create_task(mind.start())
    failure = None
    try:
        while not native.done():
            elapsed = time.monotonic() - started
            if elapsed >= LIMITS["duration_seconds"]:
                request_stop("wall_clock_limit")
            if state["stop_reason"] and elapsed - state["stop_requested_elapsed_seconds"] > LIMITS["shutdown_grace_seconds"]:
                journal(directory, "native_cancelled_after_grace", reason=state["stop_reason"])
                native.cancel()
            status = {**state, "status": "running", "elapsed_seconds": elapsed,
                      "cycles_started": mind.heartbeat.ctx.cycle_number,
                      "evidence_path": getattr(mind, "evidence_path", None),
                      "reflection_count": mind.reflection._reflection_count,
                      "experiment_receipts": len(mind.heartbeat._experiment_receipts)}
            write_json(directory / "status.json", status)
            try:
                await asyncio.wait_for(asyncio.shield(native), timeout=5)
            except asyncio.TimeoutError:
                pass
        await native
    except BaseException as exc:
        failure = {"type": type(exc).__name__, "error": str(exc)}
    finally:
        if not native.done():
            native.cancel()
            await asyncio.gather(native, return_exceptions=True)
        path = getattr(mind, "evidence_path", None)
        result = {**state, "status": "finished", "elapsed_seconds": time.monotonic() - started,
                  "cycles_started": mind.heartbeat.ctx.cycle_number, "runtime_failure": failure,
                  "evidence_path": path, "integrity": verify_run(path) if path else None,
                  "reflection_count": mind.reflection._reflection_count,
                  "experiment_receipts": len(mind.heartbeat._experiment_receipts),
                  "stop_reason": state["stop_reason"] or "native_return_or_cycle_limit"}
        usage=resource.getrusage(resource.RUSAGE_SELF)
        result['local_process_resources']={'cpu_user_seconds':usage.ru_utime,'cpu_system_seconds':usage.ru_stime,
            'maximum_rss':usage.ru_maxrss,'rss_unit':'bytes' if sys.platform=='darwin' else 'KiB',
            'scope':'This AMY process only; includes local solver; excludes Ollama Cloud serving hardware.'}
        journal(directory, "native_finished", result=result)
        write_json(directory / "result.json", result)
        write_json(directory / "status.json", result)
    print(json.dumps(result), flush=True)
    return int(failure is not None or not (result.get("integrity") or {}).get("integrity_verified", False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--detach", action="store_true")
    args = parser.parse_args()
    directory = args.run_dir.resolve()
    if args.execute:
        return asyncio.run(execute(directory))
    prepare(directory)
    if args.detach:
        with (directory / "console.log").open("xb") as handle:
            process = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()),
                "--run-dir", str(directory), "--execute"], cwd=ROOT, stdout=handle,
                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        receipt = {"pid": process.pid, "directory": str(directory), "limits": LIMITS, "model": MODEL,
                   "started_utc": datetime.now(timezone.utc).isoformat(),
                   "launcher_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        write_json(directory / "launch-receipt.json", receipt)
        print(json.dumps(receipt), flush=True)
    else:
        print(json.dumps({"prepared": str(directory), "execute": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
