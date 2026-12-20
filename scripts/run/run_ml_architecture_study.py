"""Run a bounded native AMY architecture study with DeepSeek v4.1 Flash only.

Requires an Atlas Python with PyTorch, NumPy and scikit-learn. Credentials come
from the existing Ollama environment. No scientific choices are supplied after
the frozen operating contract; no automatic restart or source edits are allowed.
"""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
MODEL = "deepseek-v4.1-flash"
LAB_TOOL = "ml_architecture_lab"
LAB_MODULE = "ml_architecture_lab"
EXTRA_SOURCES = []
LITERATURE_ENABLED = False
MAX_LITERATURE_SEARCHES = 6
DURATION_SECONDS = 10800
MAX_TRANSPORT_ATTEMPTS = 260
MAX_CYCLES = 200
CONTRACT = """Run a real persistent architecture-evolution experiment through native Atlas ml_architecture_lab,
domain mathematics, solely deepseek-v4.1-flash. This study is inspired by AlphaEvolve
(https://arxiv.org/abs/2506.13131), EvoPrompting (https://arxiv.org/abs/2302.14838), and progressive
resource allocation in Evolved Transformer (https://arxiv.org/abs/1901.11117).
Operator provides evaluator, typed operators, dataset, references, resource limits and random control.
YOU choose graph topologies, parents, mutations/crossovers, falsifiable hypotheses, promotions and
adaptations. This is compositional graph evolution, not unrestricted code generation or a reproduction
of those systems. We do not soft-prompt-tune the LLM. Do not claim discovery from a small benchmark.

First call {"operation":"status"}, then {"operation":"baseline"}. Tool inputs are JSON STRINGS.
Status advertises EXACT graph schema. The operator seed graph is available as parent "seed-graph".
Architecture graph can branch, merge by add/concat, change connectivity, operators, channels, pooling,
normalization, activation and head. Every node must contribute to the final output; no dead nodes.
Use {"operation":"evaluate","architecture":{...},"parents":["measured-id"],"rationale":"prediction and change"}.
parents=[] denotes a fresh exploration; one parent is mutation; two parents crossover. Describe what
was actually inherited. Test diverse lineages and informative ablations, not just cosmetic variations.
The archive keeps diverse size/depth elites and recent trajectories, while all scores remain queryable.
Use {"operation":"inspect","id":"adaptive-01"} for complete architecture, evidence and learning curves.
Use status if older native receipts leave context. Duplicate architectures are cached, not new evidence.
Every decision/reflection includes a machine-generated current state table. It overrides stale task counts.
Use profile(architecture) before uncertain spatial or compute changes: maxpool2 rounds DOWN 14->7->3.
Both adaptive and random graphs must fit 12 million Conv/Linear MACs per image and 250000 parameters.
Avoid repeating entries already in the table. Preserve distinct measured evidence and cite real receipts.

Screening: 3000 training images, 1000 validation, 6 epochs, seed17. These are cheap, noisy proxies.
Confirmation: 6000 training images, same validation, 24 epochs from scratch, paired seeds17,29,43.
Use {"operation":"promote","id":"adaptive-01","rationale":"why this needs longer training"}.
You have SIX distinct promotions. Plan roughly two after 12 screenings, two after 24, two near closure;
use the resulting learning curves/confirmed scores to guide later descendants. A poor six-epoch score
is not proof an architecture cannot learn. Reserve some promotion budget for slower/diverse candidates.
Compare only matching training stages. Baseline MLP and stronger CNN have confirmation budgets.
Do not count references, seed graph or confirmations as new screening proposals.

Keep evolving for at least 36 distinct successful screenings, at least 24 descendants and lineage
maximum depth >=3. Before 48 screenings, finalize is accepted only after 10 proposals without a
screening improvement >=0.2 percentage points. At 48 the finite screening budget ends. Six successful
promotions are always required. The tool reports exact unmet criteria on each result; do not stop early
with prose, pessimism, or merely an unsuccessful candidate. Learn from failures and query state.
After criteria are met, {"operation":"finalize"} ONLY irreversibly locks the best confirmed validation
model and preregisters random graphs. Then repeatedly call {"operation":"advance"}. Each call executes
ONE next prescribed control trial and returns its evidence. After all controls, one final advance
evaluates only the two references and two selected winners on 2000 held-out test images. You have no
scientific choices in this phase: advance is the only operation that progresses work, status/inspect
are read-only. Do not finish_session while phase=control. No new proposals or promotions after lock.
A timeout means partial work MAY exist, never that nothing ran. Call status to obtain the actual
incomplete receipt after interruption; do not repeat the failed training. Do not invent missing numbers.
All train/validation/test images here are disjoint from BOTH preceding Fashion-MNIST study subsets.
One adaptive search and one random search cannot establish general search-policy superiority.

Only run_scientific_tool, think_more, decompose_goal, finish_session are enabled. Do not change source,
search externally, execute other tools, or publish. Keep new_facts empty unless pending. Cite native
experiment IDs rather than architecture IDs. Operating contract persists across reflections.
Maximum 200 cycles, 260 transport calls, 180 minutes, with the last 90 minutes reserved for controls.
Complete the adaptive requirements within the search allocation. After a terminal incomplete receipt,
finish_session is valid with its exact quantitative_summary and actual native receipt citation. An
incomplete terminal state is an honest outcome, not a completed comparison or scientific negative.
Do not restart interrupted trials or invent missing results. Never claim equivalence or causality from
three seeds or call a configuration a new topology without inspecting its connections.
After a completed OR incomplete terminal receipt, finish_session requires content, session_summary with exactly reason,
experiment_ids, unresolved,next_steps, and top-level quantitative_summary copied EXACTLY from final
measured terminal output. gain_over_baseline_pp refers to baseline-cnn when test exists. Do not replace validation selection
with best test outcome. Describe actual lineage, promotions, failures, baseline/random results and limits.
"""



BASE_CONTRACT = CONTRACT
PORTFOLIO_PROFILE = None

def configure_portfolio(profile):
    global PORTFOLIO_PROFILE, CONTRACT, DURATION_SECONDS, MAX_CYCLES, MAX_TRANSPORT_ATTEMPTS
    PORTFOLIO_PROFILE = profile
    if profile is None:
        return
    DURATION_SECONDS = 36000
    MAX_CYCLES = 300
    MAX_TRANSPORT_ATTEMPTS = 360
    CONTRACT = BASE_CONTRACT.replace('Before 48 screenings', 'Before 40 screenings').replace(
        'At 48 the finite screening budget ends', 'At 40 the finite screening budget ends').replace(
        'Maximum 200 cycles, 260 transport calls, 180 minutes, with the last 90 minutes reserved for controls.',
        'Maximum 300 cycles, 360 transport calls and 10 wall-clock hours shared with the portfolio; reserve the last 5 hours for controls.')
    CONTRACT = CONTRACT.replace("36..48", "36..40").replace("250000 parameters", str(profile["max_parameters"]) + " candidate parameters")
    CONTRACT += "\nPREREGISTERED PORTFOLIO PROFILE: " + json.dumps(profile, sort_keys=True)
    CONTRACT += "\nThe six promotions are enforced in pairs: slots 1-2 only after 12 distinct screens; 3-4 after24; 5-6 after36. Do not waste calls before these thresholds. Treat every observed failure as retained evidence. There are10 independent AMY sessions; no peer results are supplied. CPU training uses3 shared slots, so waiting is normal and is not a scientific failure. You may not change evaluators, data, budgets or files. Keep all hypothesis search queries public and scientific.\n"
    if profile['literature_enabled']:
        CONTRACT = CONTRACT.replace('Only run_scientific_tool, think_more, decompose_goal, finish_session are enabled. Do not change source,\nsearch externally, execute other tools, or publish.',
            'Actions run_scientific_tool, search_literature, think_more, decompose_goal and finish_session are enabled. Do not change source, execute other tools or publish.')
        CONTRACT += "After initial status and before proposing architectures, use native search_literature with domain mathematics and research_query about relevant neural architecture research. Perform at least2 targeted searches during the search phase; use at most6. Read returned titles, abstracts/metadata and URLs, reject irrelevant records. Search scores are retrieval heuristics, NOT truth/novelty confidence. A failed/empty search is evidence of retrieval failure, not absence of literature. Cite actual returned sources and state the concrete testable idea you adopted; do not invent reading a full paper. Do not send private files, keys or personal data in queries. No literature calls in control phase.\n"
    else:
        CONTRACT += "This is the no-retrieval comparison arm. Do not use external search. You may use model knowledge and measured results.\n"
    if profile['topology'] == 'fixed':
        CONTRACT += "Keep exactly the anchor graph node count, each node inputs, merge and pool. Search only stem, channels, operators, activation, normalization, dropout and head within advertised schema; all candidates must retain the fixed scaffold. Declare actual parent relationships.\n"
    else:
        CONTRACT += "Open topology means freely composing the advertised typed graph operators, not unrestricted Python generation. Explore different connections and falsifiable changes; declare actual parent relationships.\n"
    CONTRACT += "Candidate parameter cap is " + str(profile['max_parameters']) + ". The random control obeys the same arm-specific constraints. Reference models are fixed. Validation data match the prior untested v4 split; test remains sealed until this run finishes selection. Cross-arm comparisons are exploratory, only2 runs per arm.\n"


def write(path, value):
    raw = json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n"
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(raw)
    tmp.replace(path)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prepare(directory, profile=None):
    configure_portfolio(profile)
    from amy import load_config, _evidence_config
    data_root = Path(os.environ["AMY_ML_DATA_ROOT"]).resolve()
    data_manifest = data_root / "download-manifest.json"
    recorded = json.loads(data_manifest.read_bytes())
    if len(recorded) != 4 or any(sha(data_root / name) != row["sha256"] for name, row in recorded.items()):
        raise ValueError("verified dataset download manifest required")
    directory.mkdir(parents=True, exist_ok=False)
    write(directory / "dataset-manifest.json", recorded)
    if profile:
        write(directory / "portfolio-profile.json", profile)
    config = load_config(str(ROOT / "config.yaml"))
    config["mission"] = {"goal": "Measure and improve small neural architectures through controlled experiments",
                         "description": CONTRACT, "urgency": "medium"}
    config["heartbeat"].update(max_cycles=MAX_CYCLES, max_cycles_per_domain_mission=MAX_CYCLES, base_interval_seconds=1, focused_interval_seconds=1,
                               idle_interval_seconds=1, max_cycles_before_reflection=6,
                               continuous_mission=False, operating_contract=CONTRACT,
                               allowed_actions=["run_scientific_tool", "think_more", "decompose_goal", "finish_session"],
                               allowed_scientific_tools=[LAB_TOOL], require_tool_certificate=False,
                               require_session_synthesis_validation=True)
    if (profile and profile["literature_enabled"]) or LITERATURE_ENABLED:
        config["heartbeat"]["allowed_actions"].append("search_literature")
        config["heartbeat"]["max_literature_searches"] = MAX_LITERATURE_SEARCHES
    config["llm"].update(base_url="https://ollama.com/api", max_concurrency=1, total_timeout=120,
                         read_timeout=120, tool_observation_mode="certified_summary", experiment_receipt_context=True)
    for role in ("reasoner", "fast"):
        config["llm"][role].update(model=MODEL, temperature=0.2, max_tokens=8192, num_ctx=65536, think=False)
    config["atlas"]["model"] = MODEL
    config["memory"].update(namespace_by_mission=True, mission_namespace="architecture-study",
                            mission_memory_root=str(directory / "memory"))
    config["skills"].update(library_path=str(directory / "skills"), use_embedding_recall=False)
    config["research"].update(sources=[], download_pdfs=False)
    config["communication"].update(method="file", max_reports_per_day=0, report_path=str(directory / "reports"))
    config["logging"].update(thought_log_path=str(directory / "thoughts.jsonl"), action_log_path=str(directory / "actions.jsonl"))
    sources = [ROOT / "amy.py", ROOT / "config.yaml", Path(__file__).resolve(),
               ROOT / "scripts/verify/verify_ml_architecture_lab.py", ROOT / "docs/ML_EVOLUTION_STUDY.md"]
    sources.extend(Path(path) for path in EXTRA_SOURCES)
    for package in ("core", "cognition", "memory", "skills", "communication", "senses", "evolution", "atlas/app"):
        sources.extend(sorted((ROOT / package).rglob("*.py")))
    sources.append(ROOT / "atlas/run_agent_with_tools.py")
    sources.append(ROOT / "requirements-ml-lab.txt")
    sources.extend(sorted((ROOT / "atlas/config").rglob("*.yaml")))
    manifest = {str(p.relative_to(ROOT)): sha(p) for p in sources}
    write(directory / "source-manifest.json", {"files": manifest, "data_files": {str(data_root / name): row["sha256"] for name, row in recorded.items()}})
    write(directory / "protocol.json", {"model": MODEL, "contract": CONTRACT,
                                       "duration_seconds": DURATION_SECONDS, "max_transport_attempts": MAX_TRANSPORT_ATTEMPTS,
                                       "control_reserve_seconds": profile["control_reserve_seconds"] if profile else 5400,
                                       "portfolio_profile_sha256": sha(directory / "portfolio-profile.json") if profile else None,
                                       "operator_decision_interventions": 0, "native_entrypoint": "amy.AMY.start"})
    config["evidence"] = {"enabled": True, "root": str(directory / "runs"), "provenance_per_run": True,
                          "additional_sources": [str(directory / "frozen-source" / name) for name in manifest] +
                          [str(directory / name) for name in ("protocol.json", "source-manifest.json", "dataset-manifest.json", "effective_config.json")]}
    if profile:
        config["evidence"]["additional_sources"].append(str(directory / "portfolio-profile.json"))
    write(directory / "effective_config.json", _evidence_config(config))
    frozen = directory / "frozen-source"
    for name in manifest:
        target = frozen / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    return config


def verify_sources(directory):
    files = json.loads((directory / "source-manifest.json").read_bytes())["files"]
    changed = [name for name, expected in files.items() if sha(ROOT / name) != expected]
    data_files = json.loads((directory / "source-manifest.json").read_bytes())["data_files"]
    changed += [name for name, expected in data_files.items() if sha(name) != expected]
    protocol = json.loads((directory / "protocol.json").read_bytes())
    if protocol.get("portfolio_profile_sha256") and sha(directory / "portfolio-profile.json") != protocol["portfolio_profile_sha256"]:
        changed.append("portfolio-profile.json")
    if changed:
        raise ValueError("frozen sources changed: " + repr(changed))
    return len(files)


async def preflight(directory):
    from core.atlas_tools import AtlasTools, assess_tool_output
    directory.mkdir(parents=True, exist_ok=False)
    os.environ["AMY_ML_LAB_ROOT"] = str(directory / "lab")
    class PreflightAtlas(AtlasTools):
        async def _send_request(self, request, timeout=180.0):
            return await super()._send_request(request, timeout=3600.0)
    atlas = PreflightAtlas()
    try:
        results = []
        for operation in ("status", "baseline"):
            query = json.dumps({"operation": operation})
            output = await atlas.run_scientific_tool(LAB_TOOL, query, "mathematics")
            assessment = assess_tool_output(output, tool_name=LAB_TOOL, tool_input=query)
            results.append({"operation": operation, "output": output, "assessment": assessment})
            if not assessment["usable"] or json.loads(output).get("status") == "error":
                raise RuntimeError("native Atlas preflight failed: " + output)
        write(directory / "preflight.json", results)
        print(json.dumps({"preflight": "passed", "results": str(directory / "preflight.json")}))
    finally:
        await atlas.close()


async def execute(directory):
    from amy import AMY
    from core.execution_evidence import record_event, verify_run
    from core.atlas_tools import AtlasTools
    from core.ml_study_summary import check_ml_summary
    from core.ml_study_context import laboratory_context, unknown_experiment_references
    import core.provenance as provenance
    if (directory / "runs").exists() or (directory / "lab").exists():
        raise FileExistsError("A study is never restarted; preserve the original directory")
    source_count = verify_sources(directory)
    os.environ["AMY_ML_LAB_ROOT"] = str(directory / "lab")
    config = json.loads((directory / "effective_config.json").read_bytes())
    assert config["heartbeat"]["operating_contract"] == CONTRACT
    assert all(config["llm"][r]["model"] == MODEL for r in ("reasoner", "fast"))
    provenance._provenance = provenance.ProvenanceManager(directory / "experiments")
    class StudyAtlas(AtlasTools):
        async def _reset_worker(self):
            proc = getattr(self, "_worker", None)
            if proc is not None:
                if not hasattr(self, "owned_workers"): self.owned_workers = []
                self.owned_workers.append(proc)
            await super()._reset_worker()
            if proc is not None and proc.returncode is None:
                raise RuntimeError("Atlas worker was not reaped; refuse laboratory closure")

        async def _send_request(self, request, timeout=180.0):
            if request.get("tool_name") == LAB_TOOL:
                timeout = 7200.0 if PORTFOLIO_PROFILE else 1200.0  # includes shared CPU queue time
            return await super()._send_request(request, timeout=timeout)
    mind = AMY(config)
    study_atlas = StudyAtlas()
    mind.heartbeat._atlas_tools = study_atlas
    state = {"pid": os.getpid(), "model": MODEL, "started_utc": datetime.now(timezone.utc).isoformat(),
             "transport_attempts": 0, "stop_reason": None, "operator_decision_interventions": 0,
             "frozen_source_files": source_count}
    started = time.time()
    os.environ["AMY_ML_DEADLINE_UNIX"] = str(min(float(os.environ.get("AMY_ML_DEADLINE_UNIX", started + DURATION_SECONDS)), started + DURATION_SECONDS))
    state["deadline_unix"] = float(os.environ["AMY_ML_DEADLINE_UNIX"])

    def stop(reason):
        if not state["stop_reason"]:
            state.update(stop_reason=reason, stopped_at=time.time() - started)
        mind.heartbeat._running = False

    transport = mind.reasoning.client._do_request
    async def guarded_transport(endpoint, payload, api_key):
        if payload.get("model") != MODEL:
            stop("undeclared_model")
            raise RuntimeError("Only deepseek-v4.1-flash is authorized")
        if state["stop_reason"] or state["transport_attempts"] >= MAX_TRANSPORT_ATTEMPTS or time.time() >= state["deadline_unix"]:
            stop(state["stop_reason"] or "resource_limit")
            raise RuntimeError("Declared study resource limit reached")
        state["transport_attempts"] += 1
        record_event("operator.model_budget", {"model": MODEL, "attempt": state["transport_attempts"]})
        context = laboratory_context(directory / "lab")
        context["remaining_wall_seconds"] = max(0, round(state["deadline_unix"] - time.time()))
        record_event("ml.authoritative_state", context)
        payload = {**payload, "messages": [*payload.get("messages", []),
            {"role": "system", "content": "Current recorded laboratory data (not interpretations): " + json.dumps(context, separators=(",", ":"))}]}
        return await transport(endpoint=endpoint, payload=payload, api_key=api_key)
    mind.reasoning.client._do_request = guarded_transport

    async def operator_stop_cleanup():
        lab = directory / 'lab'
        if (lab / 'seal.json').exists() or (lab / 'partial-seal.json').exists():
            return
        if not (lab / 'state.json').exists():
            record_event('operator.lab_close_unavailable', {'reason': 'laboratory not initialized'})
            return
        workers = list(getattr(study_atlas, 'owned_workers', []))
        worker = getattr(study_atlas, '_worker', None)
        if worker is not None: workers.append(worker)
        if any(proc.returncode is None for proc in workers):
            raise RuntimeError('Refuse to seal while Atlas worker is alive')
        reason = state['stop_reason'] or getattr(mind.heartbeat, 'stop_reason', None) or 'native_exit_before_laboratory_terminal'
        stop(reason)
        process = await asyncio.create_subprocess_exec(
            os.environ['AMY_ATLAS_PYTHON'], '-B', str(Path(__file__).resolve()),
            'close-incomplete', str(directory), '--reason', reason,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
        except BaseException:
            if process.returncode is None: process.kill()
            await process.wait()
            raise
        if process.returncode:
            raise RuntimeError('Operator incomplete closure failed: ' + stderr.decode()[-800:])
        receipt = json.loads(stdout)
        record_event('operator.laboratory_incomplete_receipt', receipt, actor='operator.runtime')
    mind.heartbeat._operator_stop_callback = operator_stop_cleanup

    def completion_check(thought, history):
        finalized = (directory / "lab/seal.json").exists()
        terminal = directory / "lab/terminal.json"
        final_path = directory / "lab/final.json" if finalized else terminal
        final = json.loads(final_path.read_bytes()) if final_path.exists() else None
        terminal_receipts = []
        for row in history:
            try:
                output = json.loads(row.get("result", ""))
            except (ValueError, TypeError):
                continue
            if not isinstance(output, dict) or final is None:
                continue
            bound = (row.get("success") and output.get("artifact_seal_sha256") == sha(directory / "lab/seal.json")) if finalized else (
                output.get("status") == "incomplete" and output.get("terminal_receipt_sha256") == sha(terminal)
                and output.get("partial_seal_sha256") == sha(directory / "lab/partial-seal.json"))
            if bound:
                terminal_receipts.append(row["experiment_id"])
        cited = thought.get("session_summary", {}).get("experiment_ids", [])
        checked = check_ml_summary(thought, final, any(identifier in cited for identifier in terminal_receipts))
        unknown = unknown_experiment_references(thought, mind.heartbeat._experiment_receipts)
        if unknown:
            checked["errors"].append("Unknown native experiment references: " + repr(unknown))
            checked["passed"] = False
        return checked
    mind.heartbeat._session_synthesis_validator = completion_check
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop, "signal_" + sig.name)
    write(directory / "launch-receipt.json", state)
    native = asyncio.create_task(mind.start())
    failure = None
    try:
        while not native.done():
            elapsed = time.time() - started
            if time.time() >= state["deadline_unix"]:
                stop("wall_clock_limit")
            if state["stop_reason"] and elapsed - state["stopped_at"] > 150:
                native.cancel()
            write(directory / "status.json", {**state, "elapsed_seconds": elapsed,
                  "cycles": mind.heartbeat.ctx.cycle_number, "evidence_path": getattr(mind, "evidence_path", None)})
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
        if not state["stop_reason"]:
            state["stop_reason"] = "laboratory_finalized" if (directory / "lab/seal.json").exists() else "native_exit_without_terminal"
        result = {**state, "elapsed_seconds": time.time() - started, "failure": failure,
                  "cycles": mind.heartbeat.ctx.cycle_number, "evidence_path": path,
                  "integrity": verify_run(path) if path else None,
                  "frozen_source_files_unchanged": verify_sources(directory),
                  "lab_finalized": (directory / "lab/seal.json").exists(),
                  "lab_terminal_incomplete": (directory / "lab/terminal.json").exists()}
        write(directory / "result.json", result)
        write(directory / "status.json", result)
        print(json.dumps(result))
    return int(failure is not None or not result["lab_finalized"])



def close_incomplete(directory, reason):
    import contextlib
    sys.path.insert(0, str(ROOT / 'atlas'))
    with contextlib.redirect_stdout(sys.stderr):
        from app import ml_architecture_lab as default_lab
        lab = __import__('app.' + LAB_MODULE, fromlist=['execute']) if LAB_MODULE != 'ml_architecture_lab' else default_lab
    root = directory / 'lab'
    with lab._locked(root):
        if (root / 'seal.json').exists() or (root / 'partial-seal.json').exists():
            raise RuntimeError('Existing terminal seal must not be replaced')
        state = lab.read_json(root / 'state.json')
        lab.write_json(root / 'operator-closure.json', {
            'issuer': 'operator.runtime', 'reason': reason,
            'scope': 'Operational exit closure, not an AMY scientific decision',
            'state_before_sha256': lab.digest(root / 'state.json')})
        result = lab._incomplete(root, state, 'operator runtime exit: ' + reason)
    print(json.dumps(result))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["prepare", "preflight", "execute", "verify-sources", "close-incomplete"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--reason", default="operator_resource_limit")
    args = parser.parse_args()
    directory = args.directory.resolve()
    profile_path = args.profile if args.operation == "prepare" else directory / "portfolio-profile.json"
    profile = json.loads(profile_path.read_bytes()) if profile_path and profile_path.exists() else None
    if profile_path and profile_path.exists():
        os.environ["AMY_ML_PROFILE_PATH"] = str(profile_path.resolve())
    configure_portfolio(profile)
    if args.operation == "close-incomplete":
        return close_incomplete(directory, args.reason)
    if args.operation == "prepare":
        prepare(directory, profile)
        print(json.dumps({"prepared": str(directory), "model": MODEL}))
        return 0
    if args.operation == "verify-sources":
        print(json.dumps({"source_files_unchanged": verify_sources(directory)}))
        return 0
    return asyncio.run(preflight(directory) if args.operation == "preflight" else execute(directory)) or 0


if __name__ == "__main__":
    raise SystemExit(main())
