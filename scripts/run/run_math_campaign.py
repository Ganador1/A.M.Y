#!/usr/bin/env python3
"""Run or resume an auditable A.M.Y mathematical discovery campaign."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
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
    MathematicalWorker,
    ResearchJob,
    ResearchRole,
)
from cognition.math_discovery.storage import atomic_write
from core.model_broker import ModelBroker, get_global_request_gate
from core.ollama_client import OllamaCloudClient


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "deepseek-v4-flash:0731-cloud"
CALIBRATION_PROBLEM = """Calibration theorem (not a novelty claim):

Prove or refute that for every prime integer p > 3, p^2 is congruent to 1
modulo 24. Give a proof with every divisibility step explicit and actively test
the boundary assumptions p prime and p > 3.
"""


def _think_value(value: str) -> bool | str:
    normalized = value.strip().lower()
    if normalized in {"false", "off", "no", "0"}:
        return False
    if normalized in {"true", "on", "yes", "1"}:
        return True
    if normalized in {"high", "max"}:
        return normalized
    raise argparse.ArgumentTypeError("think must be false, true, high, or max")


def _model_manifest_digest(model: str) -> str:
    if ":" not in model:
        return "unknown"
    name, tag = model.rsplit(":", 1)
    manifest = (
        Path.home()
        / ".ollama"
        / "models"
        / "manifests"
        / "registry.ollama.ai"
        / "library"
        / name
        / tag
    )
    try:
        return hashlib.sha256(manifest.read_bytes()).hexdigest()
    except OSError:
        return "unknown"


def _jobs(
    model: str,
    *,
    max_tokens: int,
    num_ctx: int,
    temperature: float,
    think: bool | str,
) -> list[ResearchJob]:
    shared: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "num_ctx": num_ctx,
        "temperature": temperature,
        "think": think,
    }
    independent = [
        ResearchJob(
            job_id="job_explorer",
            agent_id="agent_explorer",
            objective=(
                "Independently derive or refute every quantified candidate in the "
                "campaign problem. Make each logical dependency explicit."
            ),
            role=ResearchRole.EXPLORER,
            phase="independent_derivation",
            branch_id="route-residues",
            priority=10,
            **shared,
        ),
        ResearchJob(
            job_id="job_constructor",
            agent_id="agent_constructor",
            objective=(
                "Construct exact finite reductions, boundary cases, and deliberately "
                "nearby false variants. Do not infer universality from finite tests."
            ),
            role=ResearchRole.CONSTRUCTOR,
            phase="independent_construction",
            branch_id="route-construction",
            priority=10,
            **shared,
        ),
        ResearchJob(
            job_id="job_falsifier",
            agent_id="agent_falsifier",
            objective=(
                "Try to refute each exact quantified statement. Return the smallest "
                "concrete counterexample found and identify every unchecked case."
            ),
            role=ResearchRole.FALSIFIER,
            phase="independent_falsification",
            branch_id="audit-falsification",
            priority=5,
            **shared,
        ),
        ResearchJob(
            job_id="job_rederiver_a",
            agent_id="agent_rederiver_a",
            objective=(
                "Blindly rederive the result from the statement alone, using a direct "
                "proof or counterexample search. List an explicit lemma DAG."
            ),
            role=ResearchRole.INDEPENDENT_REDERIVER,
            phase="blind_rederivation",
            branch_id="route-independent",
            priority=10,
            **shared,
        ),
        ResearchJob(
            job_id="job_rederiver_b",
            agent_id="agent_rederiver_b",
            objective=(
                "Blindly solve the problem from scratch through an alternate "
                "representation. List the mechanism and all unresolved gaps."
            ),
            role=ResearchRole.INDEPENDENT_REDERIVER,
            phase="blind_rederivation_alternate",
            branch_id="route-independent-b",
            priority=10,
            **shared,
        ),
    ]
    synthesis = ResearchJob(
        job_id="job_synthesizer",
        agent_id="agent_synthesizer",
        objective=(
            "Reconcile all independent outputs into the smallest rigorously supported "
            "claim and one checkable proof; retain disagreements and gaps."
        ),
        role=ResearchRole.SYNTHESIZER,
        phase="synthesis",
        branch_id="main",
        dependencies=tuple(job.job_id for job in independent),
        priority=20,
        **shared,
    )
    return [*independent, synthesis]


def _create_claim_from_synthesis(store: CampaignStore) -> str | None:
    scheduler_states = CampaignScheduler(store, worker=None).states()
    synthesis = scheduler_states.get("job_synthesizer")
    if synthesis is None or synthesis.result is None:
        return None
    candidate = synthesis.result.get("parsed", {}).get("candidate_claim")
    if not candidate:
        return None
    ledger = CampaignLedger(store)
    existing = ledger.claims()
    if existing:
        return next(iter(existing))
    claim = Claim(
        statement=candidate,
        domain="elementary_number_theory",
        created_by_job="job_synthesizer",
        supporting_artifact_hashes=(
            synthesis.result["output_artifact"]["sha256"],
        ),
        truth_verified=False,
    )
    ledger.create_claim(claim)
    return claim.claim_id


def _ensure_preregistered_claim(
    store: CampaignStore,
    *,
    statement: str | None,
    domain: str,
) -> str | None:
    """Create the benchmark claim before workers run, or verify the resumed claim."""
    if statement is None:
        return None
    normalized = statement.strip()
    if not normalized:
        raise ValueError("candidate statement cannot be empty")
    ledger = CampaignLedger(store)
    existing = ledger.claims()
    if existing:
        claim = next(iter(existing.values()))
        if claim.statement != normalized or claim.domain != domain:
            raise ValueError(
                "resumed campaign claim does not match --candidate-statement/--domain"
            )
        return claim.claim_id
    claim = Claim(
        statement=normalized,
        domain=domain,
        created_by_job="job_protocol_candidate",
        truth_verified=False,
    )
    ledger.create_claim(claim)
    return claim.claim_id


async def run(args: argparse.Namespace) -> dict[str, Any]:
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
    llm_config = dict(config.get("llm", {}))
    llm_config["read_timeout"] = args.timeout
    llm_config["total_timeout"] = args.timeout
    campaign_root = Path(args.campaign_root).resolve()
    campaign_path = campaign_root / args.campaign_id
    if campaign_path.exists():
        if not args.resume:
            raise FileExistsError(
                f"campaign exists: {campaign_path}; pass --resume to continue it"
            )
        store = CampaignStore(campaign_root, args.campaign_id)
    else:
        problem = (
            Path(args.problem_file).read_text(encoding="utf-8")
            if args.problem_file
            else CALIBRATION_PROBLEM
        )
        store = CampaignStore.create(
            campaign_root,
            args.campaign_id,
            problem=problem,
            protocol={
                "schema_version": "1.0",
                "mode": "mathematical_discovery_calibration",
                "model": args.model,
                "max_concurrency": args.max_slots,
                "max_tokens_per_job": args.max_tokens,
                "num_ctx": args.num_ctx,
                "temperature": args.temperature,
                "think": args.think,
                "benchmark_id": args.benchmark_id,
                "candidate_statement": args.candidate_statement,
                "candidate_statement_sha256": (
                    hashlib.sha256(args.candidate_statement.strip().encode()).hexdigest()
                    if args.candidate_statement
                    else None
                ),
                "expected_answer_sha256": (
                    hashlib.sha256(Path(args.expected_answer_file).read_bytes()).hexdigest()
                    if args.expected_answer_file
                    else None
                ),
                "truth_policy": "provenance integrity is not mathematical truth",
            },
        )

    preregistered_claim_id = _ensure_preregistered_claim(
        store,
        statement=args.candidate_statement,
        domain=args.domain,
    )

    client = OllamaCloudClient(llm_config)
    broker = ModelBroker(client, max_concurrency=args.max_slots)
    worker = MathematicalWorker(
        store,
        broker,
        model_digests={args.model: _model_manifest_digest(args.model)},
    )
    scheduler = CampaignScheduler(store, worker, max_slots=args.max_slots)
    if not scheduler.states():
        scheduler.submit(
            _jobs(
                args.model,
                max_tokens=args.max_tokens,
                num_ctx=args.num_ctx,
                temperature=args.temperature,
                think=args.think,
            )
        )
    try:
        scheduler_summary = await scheduler.run()
    finally:
        broker_metrics = broker.metrics.to_dict()
        await broker.close()

    claim_id = preregistered_claim_id or _create_claim_from_synthesis(store)
    verification = CampaignProvenance(store).verify()
    gate_metrics = get_global_request_gate().metrics.to_dict()
    result = {
        **scheduler_summary,
        "claim_id": claim_id,
        "model": args.model,
        "model_manifest_sha256": _model_manifest_digest(args.model),
        "broker_metrics": broker_metrics,
        "global_gate_metrics": gate_metrics,
        "provenance": verification,
        "campaign_path": str(store.path),
        "truth_verified": False,
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    summary_path = store.path / "release" / f"run-summary-{stamp}.json"
    atomic_write(
        summary_path,
        json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True).encode()
        + b"\n",
    )
    result["summary_path"] = str(summary_path)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--campaign-root", default=str(REPO_ROOT / "campaigns"))
    parser.add_argument("--config", default=str(REPO_ROOT / "config.yaml"))
    parser.add_argument("--problem-file")
    parser.add_argument("--benchmark-id")
    parser.add_argument("--expected-answer-file")
    parser.add_argument("--candidate-statement")
    parser.add_argument("--domain", default="elementary_number_theory")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-slots", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--max-tokens", type=int, default=16384)
    parser.add_argument("--num-ctx", type=int, default=1_000_000)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--think", type=_think_value, default=True)
    parser.add_argument("--timeout", type=float, default=180.0)
    return parser


def main() -> None:
    result = asyncio.run(run(build_parser().parse_args()))
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
