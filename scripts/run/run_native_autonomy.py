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
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from core.execution_evidence import canonical, record_event, verify_run

MODEL = "qwen3.5:397b"
TOOLS = ["h2_rhf_certificate", "ssh_gap_certificate", "population_selection_certificate",
         "service_plasmaphysicsservice", "service_gravitationallensingservice", "service_quantumphysicsservice",
         "lean4_prove_certificate", "math_repository_discovery"]
LIMITS = {"duration_seconds": 3600, "max_cycles": 120, "max_transport_attempts": 200,
          "interval_seconds": 15, "reflection_interval": 8, "max_tokens": 6144,
          "num_ctx": 32768, "request_timeout_seconds": 90, "shutdown_grace_seconds": 180}
LAB = """Conduct an autonomous computational research session. Choose your own falsifiable questions,
scientific branch, hypotheses, parameters, controls, replications and next questions. Follow evidence;
keep refuted or unresolved ideas visible. You may plan subgoals and pivot. There is no operator-chosen
sequence, required numerical answer or novelty target to satisfy. Start with measurements early.
The session has at most 120 cognitive cycles and one hour, including reflections and mission changes.
Only run_scientific_tool, decompose_goal and think_more are enabled. Eight tools are available:

* h2_rhf_certificate (chemistry): tool_input JSON STRING with exactly distance_angstrom,
  a decimal STRING from 0.3 to 4.0. Fixed neutral singlet H2, RHF/STO-3G. Numerical consistency
  certificate, shared integral source; sampled values do not prove a continuous/global minimum.
* ssh_gap_certificate (registered chemistry; physics problem): JSON STRING with hoppings,
  odd-length list of 3..15 positive rational STRINGS <=10, iterations integer0..10,
  optional strategy='auto'. Finite open even chain with zero onsite. Certificate bounds GAP SQUARED;
  overlapping bounds can be inconclusive. No infinite-system or topological conclusion follows alone.
* population_selection_certificate (biology): JSON STRING with exactly p0,wAA,wAa,waa as
  rational STRINGS and generations integer1..4. 0<=p0<=1, 0<weights<=10. Ideal diploid viability
  selection; finite exact trajectories, no empirical/asymptotic conclusions without further proof.
* service_plasmaphysicsservice (physics): JSON STRING with operation='calculate_parameters',
  temperature (kelvin,1..1e8), density (m^-3,1..1e25), magnetic_field (tesla,nonzero,-10..10).
  Operational output with model-specific quantities; no integrated scientific certificate.
* service_gravitationallensingservice (physics): JSON STRING with action='analyze_microlensing',
  lens_mass_solar (0..1000], source_distance_kpc and lens_distance_kpc (0..100], lens<source,
  impact_parameter_au (0..100], relative_velocity_km_s (0..1000]. Ideal point-source model.
  Operational output, not an integrated scientific certificate. Only this action is enabled.
* service_quantumphysicsservice (physics): JSON STRING with operation and parameters object.
  operation='simulate_spin_evolution': Bx,By,Bz finite numbers in[-10,10]; initial |0>.
  operation='simulate_two_level_system': omega finite(0,10], gamma finite[0,10]; H=+omega*sigma_z/2,
  initial |0> is excited, hbar=1. Both operations require t_max(0,10], n_points integer3..101.
  Time and frequencies use the model's declared dimensionless units. Operational output only.
* lean4_prove_certificate (formal mathematics): JSON STRING with theorem_name and lean_code (up to 8192 chars),
  optional timeout_seconds (2..180). Invokes the Lean 4 kernel with Mathlib. Proves formal lemmas,
  checks type theory proofs, and verifies mathematical statements. Rejects unproven goals ('sorry')
  and custom axioms. Returns PROVEN status, Lean kernel verification, and AST diagnostics.
* math_repository_discovery (mathematics): JSON STRING with action ('search_packages', 'search_lemmas', or 'verify_and_ingest_lemma')
  and query or theorem details. Discovers open-source Lean 4 repositories and packages, verifies OSI permissive
  licenses (Apache-2.0, MIT, BSD), and kernel-verifies mathematical lemmas for the knowledge base.
All keys are exact; tool inputs must be JSON strings. Do not call undeclared service operations.
Resource or schema rejections are observations you can learn from. Keep the same laboratory limits
in any self-generated next mission. Only use synthetic/model inputs; no publications or messages.

Every synthesis should use think_more and add top-level assessment={"claims":[{"statement":"...",
"experiment_ids":["actual ID"],"status":"supported_within_model|refuted|unresolved",
"scope":"...","limitations":["..."]}],"next_question":"..."}. Do not invent IDs.
Distinguish your predictions from actual measurements and certificates from interpretation.
A completion phrase records only your own completion judgment, not an external scientific pass.
Use new_facts only for explicitly pending claims with real citations; self-confidence is not verification.
Before the last available cycle synthesize what was learned, what failed and what remains unresolved.
"""


def strict_object(text):
    from scripts.verify.verify_native_science_run import strict_json
    if not isinstance(text, str) or len(text.encode()) > 8192:
        raise ValueError("tool_input must be a JSON string within 8192 bytes")
    obj = strict_json(text)
    if not isinstance(obj, dict):
        raise ValueError("tool_input must decode to an object")
    return obj


def keys(obj, required, optional=()):
    if not set(required) <= obj.keys() or obj.keys() - set(required) - set(optional):
        raise ValueError("required keys: " + ",".join(required) + "; optional: " + ",".join(optional))


def number(value, low, high, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high or (positive and value <= 0):
        raise ValueError(f"finite number in [{low},{high}]" + (" and positive" if positive else "") + " required")


def rational(value, low, high, *, positive=False):
    from scripts.verify.verify_native_science_run import input_rational
    if not isinstance(value, str):
        raise ValueError("rational STRING required")
    result = input_rational(value, bits=128, token_limit=40)
    if not low <= result <= high or (positive and result <= 0):
        raise ValueError("rational outside declared range")


def validate_tool_input(tool, text):
    """Resource/schema scope only, never a scientific result or chosen input."""
    if tool not in TOOLS:
        raise ValueError("tool outside autonomous laboratory")
    obj = strict_object(text)
    if tool == TOOLS[0]:
        keys(obj, ["distance_angstrom"])
        rational(obj["distance_angstrom"], Fraction(3, 10), 4)
    elif tool == TOOLS[1]:
        keys(obj, ["hoppings", "iterations"], ["strategy"])
        h = obj["hoppings"]
        if not isinstance(h, list) or not 3 <= len(h) <= 15 or len(h) % 2 != 1:
            raise ValueError("hoppings must have odd length3..15")
        for value in h:
            rational(value, 0, 10, positive=True)
        if type(obj["iterations"]) is not int or not 0 <= obj["iterations"] <= 10 or obj.get("strategy", "auto") != "auto":
            raise ValueError("iterations integer0..10 and strategy auto required")
    elif tool == TOOLS[2]:
        keys(obj, ["p0", "wAA", "wAa", "waa", "generations"])
        rational(obj["p0"], 0, 1)
        for key in ("wAA", "wAa", "waa"):
            rational(obj[key], 0, 10, positive=True)
        if type(obj["generations"]) is not int or not 1 <= obj["generations"] <= 4:
            raise ValueError("generations integer1..4 required")
    elif tool == TOOLS[3]:
        keys(obj, ["operation", "temperature", "density", "magnetic_field"])
        if obj["operation"] != "calculate_parameters":
            raise ValueError("only calculate_parameters enabled")
        number(obj["temperature"], 1, 1e8)
        number(obj["density"], 1, 1e25)
        number(obj["magnetic_field"], -10, 10)
        if obj["magnetic_field"] == 0:
            raise ValueError("nonzero magnetic_field required")
    elif tool == TOOLS[4]:
        fields = {"lens_mass_solar": 1000, "source_distance_kpc": 100, "lens_distance_kpc": 100,
                  "impact_parameter_au": 100, "relative_velocity_km_s": 1000}
        keys(obj, ["action", *fields])
        if obj["action"] != "analyze_microlensing":
            raise ValueError("only analyze_microlensing enabled")
        for key, maximum in fields.items():
            number(obj[key], 0, maximum, positive=True)
        if obj["lens_distance_kpc"] >= obj["source_distance_kpc"]:
            raise ValueError("lens_distance_kpc must be below source_distance_kpc")
    elif tool == TOOLS[5]:
        keys(obj, ["operation", "parameters"])
        p = obj["parameters"]
        if not isinstance(p, dict):
            raise ValueError("parameters object required")
        if obj["operation"] == "simulate_spin_evolution":
            keys(p, ["Bx", "By", "Bz", "t_max", "n_points"])
            for k in ("Bx", "By", "Bz"):
                number(p[k], -10, 10)
        elif obj["operation"] == "simulate_two_level_system":
            keys(p, ["omega", "gamma", "t_max", "n_points"])
            number(p["omega"], 0, 10, positive=True)
            number(p["gamma"], 0, 10)
        else:
            raise ValueError("only spin_evolution or two_level_system enabled")
        number(p["t_max"], 0, 10, positive=True)
        if type(p["n_points"]) is not int or not 3 <= p["n_points"] <= 101:
            raise ValueError("n_points integer3..101 required")
    elif tool == "lean4_prove_certificate":
        keys(obj, ["theorem_name", "lean_code"], ["timeout_seconds"])
        if not isinstance(obj["theorem_name"], str) or not obj["theorem_name"].strip():
            raise ValueError("theorem_name non-empty string required")
        if not isinstance(obj["lean_code"], str) or not obj["lean_code"].strip():
            raise ValueError("lean_code non-empty string required")
        if len(obj["lean_code"]) > 8192:
            raise ValueError("lean_code exceeds 8192 characters")
        if "timeout_seconds" in obj:
            if type(obj["timeout_seconds"]) is not int or not 2 <= obj["timeout_seconds"] <= 300:
                raise ValueError("timeout_seconds integer 2..300 required")
    elif tool == "math_repository_discovery":
        keys(obj, ["action"], ["query", "theorem_name", "lean_code", "provenance_repo", "license", "verify_with_kernel", "max_results"])
        if obj["action"] not in ("search_packages", "search_lemmas", "verify_and_ingest_lemma"):
            raise ValueError("action must be search_packages, search_lemmas, or verify_and_ingest_lemma")
        if obj["action"] in ("search_packages", "search_lemmas") and "query" not in obj:
            raise ValueError("query string required for search actions")
    return obj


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


def prepare(directory, model=MODEL, limits=None):
    from amy import load_config, _evidence_config
    effective_limits = dict(LIMITS)
    if limits:
        effective_limits.update(limits)
    directory.mkdir(parents=True, exist_ok=False)
    protocol = {"schema": "amy.native_autonomy.protocol.v1", "mission": LAB, "limits": effective_limits,
                "model": model, "allowed_tools": TOOLS, "native_entrypoint": "amy.AMY.start",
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
                    "auxiliary reflection/mission parsers may accept an incomplete raw response; auditor must detect it",
                    "native mission rollover replaces current_goal and may lose the initial laboratory instructions",
                    "receipt prompt window may omit entries beyond64 or48000characters"],
                "scope": "Exploratory autonomy profile; no universal autonomy, novelty or unrestricted-tool claim"}
    write_json(directory / "protocol.json", protocol)
    config = load_config(str(ROOT / "config.yaml"))
    config["mission"] = {"goal": LAB, "description": "Native continuous computational autonomy trial", "urgency": "medium"}
    hb_updates = dict(
        base_interval_seconds=15, focused_interval_seconds=15, idle_interval_seconds=15,
        max_cycles_before_reflection=8, continuous_mission=True,
        allowed_actions=["run_scientific_tool", "decompose_goal", "think_more"],
        allowed_scientific_tools=TOOLS, require_tool_certificate=False
    )
    if effective_limits.get("max_cycles") is not None:
        hb_updates["max_cycles"] = effective_limits["max_cycles"]
    else:
        config["heartbeat"].pop("max_cycles", None)
    config["heartbeat"].update(hb_updates)
    config["llm"].update(total_timeout=90, read_timeout=90, max_concurrency=1,
                          tool_observation_mode="certified_summary", experiment_receipt_context=True)
    for role in ("reasoner", "fast"):
        config["llm"][role].update(model=model, max_tokens=6144, num_ctx=32768, temperature=.2, think=False)
    config["atlas"]["model"] = model
    config["memory"].update(namespace_by_mission=True, mission_namespace="continuous-session",
                             mission_memory_root=str(directory / "memory"))
    config["skills"].update(library_path=str(directory / "skills"), use_embedding_recall=False)
    config["research"].update(sources=[], download_pdfs=False)
    config["communication"].update(method="file", report_path=str(directory / "reports"), max_reports_per_day=0)
    sources = [Path(__file__).resolve(), directory / "protocol.json", directory / "effective_config.json",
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
               ROOT / "atlas/app/domains/climate/data_utils.py",
               ROOT / "atlas/app/millennium_tools.py",
               ROOT / "atlas/app/extended_science_tools.py"]
    # Freeze dynamic service helpers too; no production source may change mid-run.
    for package in ("atlas/app/domains/physics", "atlas/app/services", "atlas/app/exceptions", "atlas/app/models"):
        sources.extend(sorted((ROOT / package).rglob("*.py")))
    config["evidence"] = {"enabled": True, "root": str(directory / "runs"),
                          "additional_sources": [str(p) for p in sources],
                          "autonomy_protocol_sha256": hashlib.sha256(canonical(protocol)).hexdigest()}
    write_json(directory / "effective_config.json", _evidence_config(config))
    return config


def limited_transport(original_transport, state, request_stop, model=None, limits=None):
    """Bound every transport attempt, preserving messages and raw responses."""
    target_model = model or MODEL
    target_limits = limits or LIMITS
    async def budget_transport(endpoint, payload, api_key):
        if payload.get("model") != target_model or "kimi" in payload.get("model", "").lower():
            request_stop("undeclared_model_requested")
            record_event("operator.model_rejected", {"model": payload.get("model")})
            raise RuntimeError(f"Only the declared non-Kimi model ({target_model}) is enabled")
        if (target_limits.get("max_transport_attempts") is not None and state["transport_attempts"] >= target_limits["max_transport_attempts"]) or state["stop_reason"]:
            request_stop(state["stop_reason"] or "transport_attempt_limit")
            record_event("operator.transport_limit", {"attempts": state["transport_attempts"], "reason": state["stop_reason"]})
            raise RuntimeError("Declared autonomy resource limit reached")
        bounded = copy.deepcopy(payload)
        options = bounded.setdefault("options", {})
        options["num_ctx"] = min(options.get("num_ctx", target_limits["num_ctx"]), target_limits["num_ctx"])
        options["num_predict"] = min(options.get("num_predict", target_limits["max_tokens"]), target_limits["max_tokens"])
        if options != payload.get("options", {}):
            record_event("operator.request_limits", {"before": payload.get("options", {}), "after": options})
        state["transport_attempts"] += 1
        return await original_transport(endpoint=endpoint, payload=bounded, api_key=api_key)

    return budget_transport


async def execute(directory):
    from amy import AMY
    from core.atlas_tools import AtlasTools
    import core.provenance as provenance
    config = json.loads((directory / "effective_config.json").read_bytes())
    protocol = json.loads((directory / "protocol.json").read_bytes()) if (directory / "protocol.json").exists() else {}
    target_model = protocol.get("model", MODEL)
    target_limits = protocol.get("limits", LIMITS)
    if (directory / "result.json").exists() or (directory / "runs").exists():
        raise FileExistsError("An autonomy session may never restart in the same directory")
    provenance._provenance = provenance.ProvenanceManager(directory / "experiments")

    class GuardedAtlasTools(AtlasTools):
        async def run_scientific_tool(self, tool_name, tool_input, domain="medicine"):
            try:
                validate_tool_input(tool_name, tool_input)
            except ValueError as exc:
                record_event("operator.lab_input_rejected", {"tool_name": tool_name, "tool_input": tool_input, "error": str(exc)})
                return "Error: autonomous laboratory contract: " + str(exc)
            return await super().run_scientific_tool(tool_name, tool_input, domain)

    mind = AMY(config)
    mind.heartbeat._atlas_tools = GuardedAtlasTools()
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

    mind.reasoning.client._do_request = limited_transport(original_transport, state, request_stop, model=target_model, limits=target_limits)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, request_stop, "operator_signal_" + sig.name)
    journal(directory, "native_started", **state)
    native = asyncio.create_task(mind.start())
    failure = None
    try:
        while not native.done():
            elapsed = time.monotonic() - started
            if target_limits.get("duration_seconds") is not None and elapsed >= target_limits["duration_seconds"]:
                request_stop("wall_clock_limit")
            if state["stop_reason"] and elapsed - state["stop_requested_elapsed_seconds"] > target_limits["shutdown_grace_seconds"]:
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
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--duration", type=int, default=None)
    parser.add_argument("--max-cycles", type=int, default=None)
    args = parser.parse_args()
    directory = args.run_dir.resolve()
    if args.execute:
        return asyncio.run(execute(directory))
    custom_limits = {}
    if args.duration:
        custom_limits["duration_seconds"] = args.duration
    if args.max_cycles:
        custom_limits["max_cycles"] = args.max_cycles
        custom_limits["max_transport_attempts"] = max(args.max_cycles * 2, LIMITS["max_transport_attempts"])
    prepare(directory, model=args.model, limits=custom_limits or None)
    effective_limits = {**LIMITS, **custom_limits}
    if args.detach:
        with (directory / "console.log").open("xb") as handle:
            process = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()),
                "--run-dir", str(directory), "--execute"], cwd=ROOT, stdout=handle,
                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        receipt = {"pid": process.pid, "directory": str(directory), "limits": effective_limits, "model": args.model,
                   "started_utc": datetime.now(timezone.utc).isoformat(),
                   "launcher_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        write_json(directory / "launch-receipt.json", receipt)
        print(json.dumps(receipt), flush=True)
    else:
        print(json.dumps({"prepared": str(directory), "model": args.model, "limits": effective_limits, "execute": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
