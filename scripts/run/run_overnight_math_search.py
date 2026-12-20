#!/usr/bin/env python3
"""Run or resume A.M.Y.'s long, checkpointed mathematical search campaign."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from cognition.math_discovery import (
    CampaignLedger,
    CampaignProvenance,
    CampaignScheduler,
    CampaignStore,
    Claim,
    ClaimStatus,
    DiscoveryGatekeeper,
    MathematicalWorker,
    ResearchJob,
    ResearchRole,
    ToolResult,
    VerificationStatus,
    Z3Runner,
)
from cognition.math_discovery.storage import atomic_write
from cognition.math_discovery.power_moduli import predicted_modulus
from cognition.math_discovery.tools.recording import ToolRecorder
from core.model_broker import ModelBroker, get_global_request_gate
from core.ollama_client import OllamaCloudClient


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "deepseek-v4-flash:0731-cloud"
DEFAULT_CAMPAIGN = "overnight-universal-power-moduli-001"
THEMES = (
    "infer a closed classification from sparse observations without overfitting",
    "derive the prime-level necessary and sufficient conditions",
    "prove why no prime square can divide the universal modulus",
    "prove sufficiency using finite fields and combine coprime factors",
    "prove necessity by constructing witnesses for excluded primes",
    "establish maximality rather than merely finding one valid modulus",
    "audit even and odd exponents and all boundary assumptions",
    "extend checks from nonnegative inputs to every integer input",
    "attack the conjecture with prime-power and doubled-modulus variants",
    "compare polynomial, group-theoretic and residue-class proof routes",
    "design a Lean formalization plan without executing generated code",
    "perform a hostile end-to-end audit and list every remaining gap",
)
CANONICAL_CLAIM = (
    "For every integer k ≥ 2, the greatest positive integer M such that "
    "n^k ≡ n (mod M) for every integer n equals the product of all primes p "
    "such that p − 1 divides k − 1."
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _model_manifest_digest(model: str) -> str:
    if ":" not in model:
        return "unknown"
    name, tag = model.rsplit(":", 1)
    path = (
        Path.home()
        / ".ollama/models/manifests/registry.ollama.ai/library"
        / name
        / tag
    )
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "unknown"


class ProcessLock:
    def __init__(self, path: Path):
        self.path = path
        self.pid = os.getpid()

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _attempt in range(2):
            try:
                descriptor = os.open(
                    self.path,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                    0o600,
                )
            except FileExistsError:
                try:
                    prior = json.loads(self.path.read_text(encoding="utf-8"))
                    prior_pid = int(prior["pid"])
                    os.kill(prior_pid, 0)
                except (KeyError, OSError, ValueError, json.JSONDecodeError):
                    self.path.unlink(missing_ok=True)
                    continue
                raise RuntimeError(
                    f"campaign already has a live coordinator process: {prior_pid}"
                )
            else:
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    json.dump({"pid": self.pid, "started_at": _utc_now()}, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                return
        raise RuntimeError("could not acquire campaign process lock")

    def release(self) -> None:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            if int(value.get("pid", -1)) == self.pid:
                self.path.unlink(missing_ok=True)
        except (OSError, ValueError, json.JSONDecodeError):
            pass


class ResilientWorker:
    """Retry transient worker failures slowly before consuming scheduler attempts."""

    def __init__(
        self,
        worker: MathematicalWorker,
        store: CampaignStore,
        *,
        retry_delays: tuple[float, ...] = (15.0, 30.0, 60.0, 120.0, 240.0),
    ):
        self.worker = worker
        self.store = store
        self.retry_delays = retry_delays

    async def run(self, job: ResearchJob, **kwargs: Any):
        for retry_index in range(len(self.retry_delays) + 1):
            try:
                return await self.worker.run(job, **kwargs)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if retry_index >= len(self.retry_delays):
                    raise
                delay = self.retry_delays[retry_index]
                self.store.event_log.append(
                    "worker_retry_wait",
                    {
                        "job_id": job.job_id,
                        "scheduler_attempt": kwargs.get("attempt"),
                        "internal_retry": retry_index + 1,
                        "delay_seconds": delay,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                    actor=job.agent_id,
                )
                await asyncio.sleep(delay)


def _state_path(store: CampaignStore) -> Path:
    return store.path / "runtime" / "overnight-state.json"


def _validate_resume_protocol(store: CampaignStore, args: argparse.Namespace) -> None:
    protocol = json.loads((store.path / "protocol.json").read_text(encoding="utf-8"))
    expected = {
        "model": args.model,
        "rounds": args.rounds,
        "max_tokens_per_job": args.max_tokens,
        "num_ctx": args.num_ctx,
        "temperature": args.temperature,
        "think": args.think,
        "output_mode": args.output_mode,
        "capsule_max_tokens": args.capsule_max_tokens,
        "max_concurrency": 3,
    }
    legacy_defaults = {
        "output_mode": "direct_json",
        "capsule_max_tokens": 8192,
    }
    mismatches = {
        key: {
            "recorded": protocol.get(key, legacy_defaults.get(key)),
            "requested": value,
        }
        for key, value in expected.items()
        if protocol.get(key, legacy_defaults.get(key)) != value
    }
    if mismatches:
        raise ValueError(f"resume protocol mismatch: {mismatches}")


def _write_state(store: CampaignStore, **updates: Any) -> None:
    path = _state_path(store)
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        current = {}
    current.update(updates)
    current.update(
        {
            "campaign_id": store.campaign_id,
            "pid": os.getpid(),
            "updated_at": _utc_now(),
            "max_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }
    )
    atomic_write(
        path,
        json.dumps(current, indent=2, ensure_ascii=False, sort_keys=True).encode()
        + b"\n",
    )


async def _heartbeat(store: CampaignStore, stop: asyncio.Event) -> None:
    while not stop.is_set():
        _write_state(store, heartbeat="alive")
        try:
            await asyncio.wait_for(stop.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            continue


def _memory_free_percent() -> int | None:
    try:
        output = subprocess.run(
            ["memory_pressure", "-Q"],
            capture_output=True,
            check=False,
            text=True,
            timeout=5,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"free percentage:\s*(\d+)%", output)
    return int(match.group(1)) if match else None


async def _wait_for_resources(store: CampaignStore) -> None:
    while True:
        external = shutil.disk_usage(REPO_ROOT)
        internal = shutil.disk_usage("/")
        memory = _memory_free_percent()
        healthy = (
            external.free >= 50 * 1024**3
            and internal.free >= 5 * 1024**3
            and (memory is None or memory >= 20)
        )
        if healthy:
            _write_state(
                store,
                resource_status="healthy",
                external_free_bytes=external.free,
                internal_free_bytes=internal.free,
                memory_free_percent=memory,
            )
            return
        _write_state(
            store,
            status="waiting_for_resources",
            resource_status="paused",
            external_free_bytes=external.free,
            internal_free_bytes=internal.free,
            memory_free_percent=memory,
        )
        await asyncio.sleep(60)


def _event_for_job(store: CampaignStore, job_id: str) -> dict[str, Any] | None:
    return next(
        (
            event
            for event in reversed(store.event_log.records())
            if event["event_type"] == "tool_call"
            and event["payload"].get("job_id") == job_id
        ),
        None,
    )


def _tool_result_from_event(event: dict[str, Any]) -> ToolResult:
    payload = event["payload"]
    metadata = payload.get("metadata", {})
    return ToolResult(
        tool_name=payload["tool_name"],
        status=VerificationStatus(payload["result_status"]),
        job_id=payload["job_id"],
        agent_id=payload["agent_id"],
        summary=metadata.get("summary", payload["result_status"]),
        event_hash=event["event_hash"],
        artifacts=tuple(payload["artifacts"]),
        exit_code=payload.get("exit_code"),
        duration_seconds=payload.get("duration_seconds", 0.0),
        counterexample=metadata.get("counterexample"),
        metadata=metadata,
    )


async def _run_dataset_tool(
    store: CampaignStore,
    *,
    job_id: str,
    mode: str,
    max_exponent: int,
    integer_bound: int,
) -> ToolResult:
    existing = _event_for_job(store, job_id)
    if existing is not None:
        return _tool_result_from_event(existing)
    script = REPO_ROOT / "scripts/diagnostics/universal_power_moduli.py"
    argv = [
        sys.executable,
        str(script),
        "--max-exponent",
        str(max_exponent),
        "--integer-bound",
        str(integer_bound),
        "--mode",
        mode,
    ]
    started = asyncio.get_running_loop().time()
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=REPO_ROOT,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    duration = asyncio.get_running_loop().time() - started
    try:
        payload = json.loads(stdout)
        valid = process.returncode == 0 and (
            mode == "observations" or payload.get("all_rows_match") is True
        )
    except (json.JSONDecodeError, UnicodeError):
        payload = {}
        valid = False
    status = VerificationStatus.PROVEN if valid else VerificationStatus.ERROR
    return ToolRecorder(store).record(
        job_id=job_id,
        agent_id="agent_exact_dataset",
        tool_name="exact_power_modulus_dataset",
        command=" ".join(argv),
        stdin=b"",
        stdout=stdout,
        stderr=stderr,
        exit_code=process.returncode,
        duration_seconds=duration,
        status=status,
        summary=(
            f"exact {mode} table generated for k=2..{max_exponent} and "
            f"n=-{integer_bound}..{integer_bound}"
            if valid
            else "exact power-modulus dataset generation failed"
        ),
        metadata={
            "mode": mode,
            "max_exponent": max_exponent,
            "integer_bound": integer_bound,
            "row_count": len(payload.get("rows", [])),
            "universal_claim_verified": False,
        },
    )


def _round_jobs(
    round_index: int,
    *,
    model: str,
    context_hashes: tuple[str, ...],
    max_tokens: int,
    num_ctx: int,
    temperature: float,
    think: bool | str,
    output_mode: str = "direct_json",
    capsule_max_tokens: int = 8192,
) -> list[ResearchJob]:
    theme = THEMES[(round_index - 1) % len(THEMES)]
    pass_index = ((round_index - 1) // len(THEMES)) + 1
    prefix = f"job_night_r{round_index:02d}"
    shared: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "num_ctx": num_ctx,
        "temperature": temperature,
        "think": think,
        "output_mode": output_mode,
        "capsule_max_tokens": capsule_max_tokens,
        "max_attempts": 4,
    }
    independent = [
        ResearchJob(
            job_id=f"{prefix}_explorer",
            agent_id=f"agent_night_r{round_index:02d}_explorer",
            objective=(
                f"Pass {pass_index}, theme: {theme}. Work blindly from the problem "
                "statement. Derive a precise classification and proof mechanism."
            ),
            role=ResearchRole.EXPLORER,
            phase=f"overnight_round_{round_index:02d}_blind",
            branch_id=f"night-r{round_index:02d}-explorer",
            priority=10,
            **shared,
        ),
        ResearchJob(
            job_id=f"{prefix}_rederiver",
            agent_id=f"agent_night_r{round_index:02d}_rederiver",
            objective=(
                f"Pass {pass_index}, theme: {theme}. Independently solve from "
                "scratch through a representation unlike the obvious residue table."
            ),
            role=ResearchRole.INDEPENDENT_REDERIVER,
            phase=f"overnight_round_{round_index:02d}_rederive",
            branch_id=f"night-r{round_index:02d}-rederiver",
            priority=10,
            **shared,
        ),
        ResearchJob(
            job_id=f"{prefix}_constructor",
            agent_id=f"agent_night_r{round_index:02d}_constructor",
            objective=(
                f"Pass {pass_index}, theme: {theme}. Use the authorized exact table "
                "and prior synthesis as data, state one sharp theorem, and construct "
                "its lemma DAG without treating finite agreement as proof."
            ),
            role=ResearchRole.CONSTRUCTOR,
            phase=f"overnight_round_{round_index:02d}_construct",
            branch_id=f"night-r{round_index:02d}-constructor",
            allowed_artifact_hashes=context_hashes,
            priority=10,
            **shared,
        ),
        ResearchJob(
            job_id=f"{prefix}_falsifier",
            agent_id=f"agent_night_r{round_index:02d}_falsifier",
            objective=(
                f"Pass {pass_index}, theme: {theme}. Attack the sharpest candidate "
                "available. Test excluded primes, prime powers, doubled moduli and "
                "boundary exponents; retain exact witnesses and unresolved gaps."
            ),
            role=ResearchRole.FALSIFIER,
            phase=f"overnight_round_{round_index:02d}_falsify",
            branch_id=f"night-r{round_index:02d}-falsifier",
            allowed_artifact_hashes=context_hashes,
            priority=5,
            **shared,
        ),
        ResearchJob(
            job_id=f"{prefix}_formalizer",
            agent_id=f"agent_night_r{round_index:02d}_formalizer",
            objective=(
                f"Pass {pass_index}, theme: {theme}. Design exact formal proof "
                "obligations and a Lean-compatible theorem decomposition. Do not "
                "claim compilation and do not request execution of generated code."
            ),
            role=ResearchRole.FORMALIZER,
            phase=f"overnight_round_{round_index:02d}_formalize",
            branch_id=f"night-r{round_index:02d}-formalizer",
            allowed_artifact_hashes=context_hashes,
            priority=15,
            **shared,
        ),
    ]
    synthesis = ResearchJob(
        job_id=f"{prefix}_synthesizer",
        agent_id=f"agent_night_r{round_index:02d}_synthesizer",
        objective=(
            f"Pass {pass_index}, theme: {theme}. Reconcile all five fresh outputs "
            "with prior evidence. Return one exact candidate classification, a proof "
            "outline separating necessity/sufficiency/maximality, counterexamples to "
            "stronger variants, and every remaining gap. Never assert novelty or "
            "formal verification."
        ),
        role=ResearchRole.SYNTHESIZER,
        phase=f"overnight_round_{round_index:02d}_synthesis",
        branch_id=f"night-r{round_index:02d}-synthesis",
        dependencies=tuple(job.job_id for job in independent),
        allowed_artifact_hashes=context_hashes,
        priority=20,
        **shared,
    )
    return [*independent, synthesis]


def _latest_synthesis(
    scheduler: CampaignScheduler,
    *,
    through_round: int,
) -> tuple[str, dict[str, Any]] | None:
    states = scheduler.states()
    for round_index in range(through_round, 0, -1):
        job_id = f"job_night_r{round_index:02d}_synthesizer"
        state = states.get(job_id)
        if state is not None and state.result is not None:
            return job_id, state.result
    return None


def _latest_formula_synthesis(
    scheduler: CampaignScheduler,
    *,
    through_round: int,
) -> tuple[str, dict[str, Any]] | None:
    states = scheduler.states()
    for round_index in range(through_round, 0, -1):
        job_id = f"job_night_r{round_index:02d}_synthesizer"
        state = states.get(job_id)
        if state is None or state.result is None:
            continue
        candidate = state.result.get("parsed", {}).get("candidate_claim")
        if _candidate_recovers_formula(candidate):
            return job_id, state.result
    return None


def _candidate_recovers_formula(candidate: str | None) -> bool:
    if not candidate:
        return False
    normalized = (
        candidate.lower()
        .replace("−", "-")
        .replace("∏", "product")
        .replace("\\prod", "product")
        .replace(" ", "")
        .replace("\\mid", "divides")
    )
    return all(
        marker in normalized
        for marker in ("prime", "product", "p-1", "k-1")
    ) and ("divid" in normalized or "|" in normalized)


async def _run_z3_samples(store: CampaignStore) -> list[ToolResult]:
    results = []
    for exponent in (3, 5, 7, 9, 11):
        job_id = f"job_night_z3_k{exponent}"
        existing = _event_for_job(store, job_id)
        if existing is not None:
            results.append(_tool_result_from_event(existing))
            continue
        modulus = predicted_modulus(exponent)
        multiplication = " ".join("r" for _ in range(exponent))
        source = f"""
(set-logic NIA)
(declare-const r Int)
(assert (<= 0 r))
(assert (< r {modulus}))
(assert (not (= (mod (* {multiplication}) {modulus}) (mod r {modulus}))))
"""
        results.append(
            await Z3Runner(store, timeout_seconds=20, memory_mb=256).prove_unsat(
                source,
                job_id=job_id,
                agent_id="agent_night_z3",
            )
        )
    return results


async def run(args: argparse.Namespace) -> dict[str, Any]:
    campaign_root = Path(args.campaign_root).resolve()
    problem_path = Path(args.problem_file).resolve()
    campaign_path = campaign_root / args.campaign_id
    if campaign_path.exists():
        store = CampaignStore(campaign_root, args.campaign_id)
        _validate_resume_protocol(store, args)
    else:
        store = CampaignStore.create(
            campaign_root,
            args.campaign_id,
            problem=problem_path.read_text(encoding="utf-8"),
            protocol={
                "schema_version": "1.0",
                "mode": "long_mathematical_rediscovery",
                "research_question": "classify universal power congruence moduli",
                "model": args.model,
                "model_manifest_sha256": _model_manifest_digest(args.model),
                "rounds": args.rounds,
                "jobs_per_round": 6,
                "planned_llm_jobs": args.rounds * 6,
                "max_concurrency": 3,
                "max_attempts_per_job": 4,
                "max_tokens_per_job": args.max_tokens,
                "num_ctx": args.num_ctx,
                "temperature": args.temperature,
                "think": args.think,
                "output_mode": args.output_mode,
                "capsule_max_tokens": args.capsule_max_tokens,
                "seed_data_blind_to_explorer_and_rederiver": True,
                "generated_lean_execution": "forbidden_unattended",
                "truth_policy": "finite agreement is not universal proof",
            },
        )

    _write_state(store, status="initializing", rounds_planned=args.rounds)
    seed = await _run_dataset_tool(
        store,
        job_id="job_night_seed_observations",
        mode="observations",
        max_exponent=96,
        integer_bound=512,
    )
    if seed.status is not VerificationStatus.PROVEN:
        raise RuntimeError("seed observation generation failed")
    seed_hash = next(
        artifact["sha256"]
        for artifact in seed.artifacts
        if artifact["name"].endswith("stdout.bin")
    )

    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
    llm_config = dict(config.get("llm", {}))
    llm_config.update(
        {
            "max_concurrency": 3,
            "read_timeout": args.timeout,
            "total_timeout": args.timeout,
        }
    )
    client = OllamaCloudClient(llm_config)
    broker = ModelBroker(client, max_concurrency=3)
    mathematical_worker = MathematicalWorker(
        store,
        broker,
        model_digests={args.model: _model_manifest_digest(args.model)},
    )
    worker = ResilientWorker(mathematical_worker, store)
    scheduler = CampaignScheduler(store, worker, max_slots=3)
    stop_heartbeat = asyncio.Event()
    heartbeat_task = asyncio.create_task(_heartbeat(store, stop_heartbeat))
    try:
        for round_index in range(1, args.rounds + 1):
            await _wait_for_resources(store)
            prior = _latest_synthesis(scheduler, through_round=round_index - 1)
            context = [seed_hash]
            if prior is not None:
                artifact = prior[1].get("output_artifact", {})
                if artifact.get("sha256"):
                    context.append(artifact["sha256"])
            jobs = _round_jobs(
                round_index,
                model=args.model,
                context_hashes=tuple(context),
                max_tokens=args.max_tokens,
                num_ctx=args.num_ctx,
                temperature=args.temperature,
                think=args.think,
                output_mode=args.output_mode,
                capsule_max_tokens=args.capsule_max_tokens,
            )
            scheduler.submit(jobs)
            _write_state(
                store,
                status="running",
                current_round=round_index,
                rounds_completed=round_index - 1,
            )
            summary = await scheduler.run()
            latest = _latest_synthesis(scheduler, through_round=round_index)
            _write_state(
                store,
                status="checkpointed",
                current_round=round_index,
                rounds_completed=round_index,
                scheduler_summary=summary,
                latest_synthesis_job=latest[0] if latest else None,
                broker_metrics=broker.metrics.to_dict(),
                global_gate_metrics=get_global_request_gate().metrics.to_dict(),
            )
            if round_index == 12:
                checkpoint_z3 = await _run_z3_samples(store)
                _write_state(
                    store,
                    checkpoint_z3_statuses=[
                        result.status.value for result in checkpoint_z3
                    ],
                )
    finally:
        stop_heartbeat.set()
        await heartbeat_task
        await broker.close()

    await _wait_for_resources(store)
    final_exact = await _run_dataset_tool(
        store,
        job_id="job_night_final_exact",
        mode="verify",
        max_exponent=192,
        integer_bound=1024,
    )
    z3_results = await _run_z3_samples(store)
    latest = _latest_synthesis(scheduler, through_round=args.rounds)
    recovered = _latest_formula_synthesis(scheduler, through_round=args.rounds)
    ledger = CampaignLedger(store)
    formula_recovered = recovered is not None
    claim_id = None
    if recovered is not None:
        claims = ledger.claims()
        if claims:
            claim_id = next(iter(claims))
        else:
            claim = Claim(
                statement=CANONICAL_CLAIM,
                domain="elementary_number_theory",
                created_by_job=recovered[0],
                supporting_artifact_hashes=(
                    recovered[1]["output_artifact"]["sha256"],
                ),
            )
            ledger.create_claim(claim)
            claim_id = claim.claim_id
    if claim_id and formula_recovered:
        claim = ledger.claims()[claim_id]
        if claim.status is ClaimStatus.PROPOSED:
            decision = DiscoveryGatekeeper(store).computational((final_exact,))
            if decision.passed:
                DiscoveryGatekeeper(store).apply(
                    claim_id,
                    decision,
                    reviewer_job_id="job_night_exact_gate",
                )

    provenance = CampaignProvenance(store).verify()
    claims = {key: value.to_dict() for key, value in ledger.claims().items()}
    result = {
        "campaign_id": store.campaign_id,
        "status": "completed",
        "rounds_completed": args.rounds,
        "planned_llm_jobs": args.rounds * 6,
        "formula_recovered": formula_recovered,
        "latest_synthesis_job": latest[0] if latest else None,
        "claim_id": claim_id,
        "claims": claims,
        "final_exact": final_exact.to_dict(),
        "z3_statuses": [item.status.value for item in z3_results],
        "provenance": provenance,
        "campaign_path": str(store.path),
    }
    atomic_write(
        store.path / "release" / "overnight-final-summary.json",
        json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True).encode()
        + b"\n",
    )
    _write_state(store, status="completed", final_summary=result)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-id", default=DEFAULT_CAMPAIGN)
    parser.add_argument("--campaign-root", default=str(REPO_ROOT / "campaigns"))
    parser.add_argument(
        "--problem-file",
        default=str(
            REPO_ROOT
            / "benchmarks/math_discovery/overnight/universal-power-modulus.problem.md"
        ),
    )
    parser.add_argument("--config", default=str(REPO_ROOT / "config.yaml"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--rounds", type=int, default=36)
    parser.add_argument("--max-tokens", type=int, default=16384)
    parser.add_argument("--num-ctx", type=int, default=1_048_576)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--think", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument(
        "--output-mode",
        choices=("direct_json", "reason_then_capsule"),
        default="reason_then_capsule",
    )
    parser.add_argument("--capsule-max-tokens", type=int, default=8192)
    parser.add_argument("--timeout", type=float, default=1800.0)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.rounds < 1:
        raise SystemExit("--rounds must be positive")
    if args.num_ctx < 1 or args.max_tokens < 1 or args.capsule_max_tokens < 1:
        raise SystemExit("token budgets must be positive")
    os.environ["AMY_MAX_CONCURRENT_LLM_CALLS"] = "3"
    lock = ProcessLock(Path(args.campaign_root).resolve() / f".{args.campaign_id}.lock")
    lock.acquire()
    try:
        result = asyncio.run(run(args))
        print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    finally:
        lock.release()


if __name__ == "__main__":
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    main()
