#!/usr/bin/env python3
"""Run or resume A.M.Y.'s adaptive mathematical candidate frontier."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import resource
import shutil
import signal
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from cognition.math_discovery import (
    AdaptiveFrontier,
    CampaignLedger,
    CampaignProvenance,
    CampaignScheduler,
    CampaignStore,
    Claim,
    ClaimStatus,
    DifferenceBasisReplicationEvaluator,
    DiscoveryGatekeeper,
    MathematicalWorker,
    ResearchJob,
    ResearchRole,
    StructuralEvaluator,
    UnitDistanceReplicationEvaluator,
    UniversalPowerModulusEvaluator,
    VerificationStatus,
    candidate_from_result,
)
from cognition.math_discovery.storage import atomic_write
from core.model_broker import ModelBroker, get_global_request_gate
from core.ollama_client import OllamaCloudClient

try:
    from scripts.run.run_overnight_math_search import (
        ProcessLock,
        ResilientWorker,
        _model_manifest_digest,
        _run_dataset_tool,
    )
except ModuleNotFoundError:  # Direct ``python scripts/run/...`` execution.
    from run_overnight_math_search import (  # type: ignore[no-redef]
        ProcessLock,
        ResilientWorker,
        _model_manifest_digest,
        _run_dataset_tool,
    )


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "deepseek-v4-flash:0731-cloud"
DEFAULT_CAMPAIGN = "adaptive-universal-power-moduli-001"
DEFAULT_PROBLEM = (
    REPO_ROOT / "benchmarks/math_discovery/overnight/universal-power-modulus.problem.md"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _state_path(store: CampaignStore) -> Path:
    return store.path / "runtime" / "adaptive-frontier-state.json"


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
            pass


async def _wait_for_resources(store: CampaignStore) -> None:
    """Pause before a new generation if either disk is close to exhaustion."""

    while True:
        external = shutil.disk_usage(REPO_ROOT)
        internal = shutil.disk_usage("/")
        healthy = external.free >= 50 * 1024**3 and internal.free >= 5 * 1024**3
        _write_state(
            store,
            resource_status="healthy" if healthy else "paused",
            external_free_bytes=external.free,
            internal_free_bytes=internal.free,
        )
        if healthy:
            return
        await asyncio.sleep(60)


def _protocol(args: argparse.Namespace) -> dict[str, Any]:
    hint_text = getattr(args, "seed_hint_text", None)
    hint_sha256 = getattr(args, "seed_hint_sha256", None)
    role_models = {
        "constructor": _role_model(args, ResearchRole.CONSTRUCTOR),
        "explorer": _role_model(args, ResearchRole.EXPLORER),
        "falsifier": _role_model(args, ResearchRole.FALSIFIER),
        "reviewer": _role_model(args, ResearchRole.HOSTILE_REFEREE),
    }
    return {
        "schema_version": "2.0",
        "mode": "adaptive_mathematical_frontier",
        "model": args.model,
        "model_manifest_sha256": _model_manifest_digest(args.model),
        "role_models": role_models,
        "role_num_ctx": {
            "constructor": _role_num_ctx(args, ResearchRole.CONSTRUCTOR),
            "explorer": _role_num_ctx(args, ResearchRole.EXPLORER),
            "falsifier": _role_num_ctx(args, ResearchRole.FALSIFIER),
            "reviewer": _role_num_ctx(args, ResearchRole.HOSTILE_REFEREE),
        },
        "role_model_manifest_sha256": {
            role: _model_manifest_digest(model)
            for role, model in role_models.items()
        },
        "evaluator": args.evaluator,
        "max_generations": args.max_generations,
        "max_concurrency": 3,
        "proposals_per_generation": 3,
        "max_repairs_per_lineage": args.max_repairs,
        "plateau_patience": args.plateau_patience,
        "plateau_min_delta": args.plateau_min_delta,
        "success_score": args.success_score,
        "entropy_reset_threshold": args.entropy_reset_threshold,
        "max_tokens_per_job": args.max_tokens,
        "capsule_max_tokens": args.capsule_max_tokens,
        "num_ctx": args.num_ctx,
        "temperature": args.temperature,
        "think": args.think,
        "output_mode": args.output_mode,
        "seed_hint": (
            {
                "label": getattr(args, "seed_hint_label", None),
                "sha256": hint_sha256,
                "text": hint_text,
            }
            if hint_text
            else None
        ),
        "truth_policy": (
            "model reviews are heuristic; executable evidence is scoped and "
            "cryptographic integrity does not imply mathematical truth"
        ),
    }


def _validate_resume_protocol(store: CampaignStore, args: argparse.Namespace) -> None:
    recorded = json.loads((store.path / "protocol.json").read_text(encoding="utf-8"))
    requested = _protocol(args)
    immutable = (
        "model",
        "role_models",
        "role_num_ctx",
        "evaluator",
        "max_concurrency",
        "proposals_per_generation",
        "max_repairs_per_lineage",
        "max_tokens_per_job",
        "capsule_max_tokens",
        "num_ctx",
        "temperature",
        "think",
        "output_mode",
        "seed_hint",
    )
    mismatches = {
        key: {"recorded": recorded.get(key), "requested": requested.get(key)}
        for key in immutable
        if recorded.get(key) != requested.get(key)
    }
    if mismatches:
        raise ValueError(f"resume protocol mismatch: {mismatches}")


def _register_seed_hint(
    store: CampaignStore, args: argparse.Namespace
) -> str | None:
    """Retain the preregistered hint as an authorized, hash-addressed artifact."""

    hint_text = getattr(args, "seed_hint_text", None)
    expected_hash = getattr(args, "seed_hint_sha256", None)
    if not hint_text:
        return None
    hint_bytes = hint_text.encode("utf-8")
    observed_hash = hashlib.sha256(hint_bytes).hexdigest()
    if observed_hash != expected_hash:
        raise ValueError("preregistered seed hint changed after protocol creation")
    artifact = store.artifacts.write(
        "preregistered-seed-hint.md", hint_bytes, "text/markdown"
    )
    existing = next(
        (
            event
            for event in store.event_log.records()
            if event.get("event_type") == "frontier_seed_hint_registered"
        ),
        None,
    )
    if existing is None:
        store.event_log.append(
            "frontier_seed_hint_registered",
            {
                "label": getattr(args, "seed_hint_label", None),
                "sha256": observed_hash,
                "artifacts": [artifact],
                "access_policy": (
                    "proposal and mutation jobs only; hostile referees receive the "
                    "problem and candidate through normal dependency isolation"
                ),
            },
            actor="adaptive_frontier",
        )
    elif existing.get("payload", {}).get("sha256") != observed_hash:
        raise ValueError("campaign already registered a different seed hint")
    return observed_hash


def _event_payload(
    store: CampaignStore,
    event_type: str,
    *,
    generation: int,
) -> dict[str, Any] | None:
    return next(
        (
            event["payload"]
            for event in reversed(store.event_log.records())
            if event.get("event_type") == event_type
            and event.get("payload", {}).get("generation") == generation
        ),
        None,
    )


def _role_model(args: argparse.Namespace, role: ResearchRole) -> str:
    """Route mathematically distinct roles to independently selected models."""
    if role is ResearchRole.HOSTILE_REFEREE:
        return getattr(args, "reviewer_model", None) or args.model
    if role is ResearchRole.FALSIFIER:
        return getattr(args, "falsifier_model", None) or args.model
    if role in {ResearchRole.CONSTRUCTOR}:
        return getattr(args, "constructor_model", None) or args.model
    return getattr(args, "explorer_model", None) or args.model


def _role_num_ctx(args: argparse.Namespace, role: ResearchRole) -> int:
    """Use each remote model's actual context ceiling when roles are mixed."""
    if role is ResearchRole.HOSTILE_REFEREE:
        return getattr(args, "reviewer_num_ctx", None) or args.num_ctx
    if role is ResearchRole.FALSIFIER:
        return getattr(args, "falsifier_num_ctx", None) or args.num_ctx
    if role is ResearchRole.CONSTRUCTOR:
        return getattr(args, "constructor_num_ctx", None) or args.num_ctx
    return getattr(args, "explorer_num_ctx", None) or args.num_ctx


def _job_settings(
    args: argparse.Namespace, role: ResearchRole | None = None
) -> dict[str, Any]:
    return {
        "model": _role_model(args, role) if role is not None else args.model,
        "max_tokens": args.max_tokens,
        "num_ctx": _role_num_ctx(args, role) if role is not None else args.num_ctx,
        "temperature": args.temperature,
        "think": args.think,
        "output_mode": args.output_mode,
        "capsule_max_tokens": args.capsule_max_tokens,
        "max_attempts": 4,
    }


def _seed_plan(
    generation: int,
    *,
    seed_hash: str | None,
    args: argparse.Namespace,
) -> list[dict[str, Any]]:
    hint_hash = getattr(args, "seed_hint_sha256", None)
    if args.evaluator == "unit_distance":
        directions = (
            (
                "affirmative_upper_bound_route",
                ResearchRole.EXPLORER,
                "Attempt a complete affirmative resolution. Identify the strongest "
                "incidence, energy, graph, or geometric mechanism available and track "
                "all constants and quantifiers. Abandon the route honestly if its "
                "bottleneck cannot reach the requested asymptotic bound.",
            ),
            (
                "negative_construction_route",
                ResearchRole.CONSTRUCTOR,
                "Attempt a complete negative resolution by constructing a scalable "
                "family of planar point sets. The construction must retain distinct "
                "points, control multiplicities, and prove the full asymptotic "
                "quantifiers rather than merely improve a finite example.",
            ),
            (
                "two_sided_adversarial_route",
                ResearchRole.FALSIFIER,
                "Stress-test both possible resolutions from scratch. Seek a structural "
                "obstruction to the proposed upper bound and also attack every proposed "
                "construction at injectivity, pair counting, constants, and passage to "
                "infinity. Commit to the side whose obligations can actually close.",
            ),
        )
        return [
            {
                "job": ResearchJob(
                    job_id=f"job_frontier_g{generation:02d}_b{slot}",
                    agent_id=f"agent_frontier_g{generation:02d}_b{slot}",
                    objective=objective,
                    role=role,
                    phase=f"frontier_generation_{generation:02d}_proposal",
                    branch_id=f"frontier-g{generation:02d}-b{slot}",
                    allowed_artifact_hashes=(hint_hash,) if hint_hash else (),
                    priority=10,
                    **_job_settings(args, role),
                ).to_dict(),
                "direction_id": direction,
                "parent_candidate_ids": [],
                "repair_count": 0,
            }
            for slot, (direction, role, objective) in enumerate(directions, 1)
        ]
    if args.evaluator == "difference_basis":
        directions = (
            (
                "singer_leech_product_route",
                ResearchRole.CONSTRUCTOR,
                "Find an explicit difference basis that beats ratio 8/3 and, when "
                "the preregistered hint supplies a stronger incumbent, strictly beat "
                "that incumbent rather than restating it. Explore a "
                "short interval difference basis A combined with a cyclic Singer "
                "difference set B through {a*m+b}. Return either one explicit list "
                "named basis=[...] or explicit A=[...], B=[...], m=integer. The exact "
                "evaluator cannot score pseudocode or an existence claim.",
            ),
            (
                "direct_combinatorial_search_route",
                ResearchRole.EXPLORER,
                "Construct an explicit list of distinct nonnegative integers whose "
                "positive differences cover the longest initial interval relative "
                "to the square of the list size. Treat any exact hinted construction "
                "as a baseline that must be mutated to a strictly lower ratio. Return "
                "the result literally as basis=[...]. "
                "Use combinatorial structure or hand-simulated local mutations; do "
                "not report a score you have not derived.",
            ),
            (
                "adversarial_exact_route",
                ResearchRole.FALSIFIER,
                "Independently seek an explicit difference basis beating both 8/3 "
                "and any exact incumbent in the registered hint while "
                "stress-testing duplicates, negative entries, and the first missing "
                "difference. Output a scorable basis=[...] or A/B/m product even if "
                "the attempted improvement fails; state the exact claimed coverage.",
            ),
        )
        return [
            {
                "job": ResearchJob(
                    job_id=f"job_frontier_g{generation:02d}_b{slot}",
                    agent_id=f"agent_frontier_g{generation:02d}_b{slot}",
                    objective=objective,
                    role=role,
                    phase=f"frontier_generation_{generation:02d}_proposal",
                    branch_id=f"frontier-g{generation:02d}-b{slot}",
                    allowed_artifact_hashes=(hint_hash,) if hint_hash else (),
                    priority=10,
                    **_job_settings(args, role),
                ).to_dict(),
                "direction_id": direction,
                "parent_candidate_ids": [],
                "repair_count": 0,
            }
            for slot, (direction, role, objective) in enumerate(directions, 1)
        ]
    exact_hashes = (seed_hash,) if seed_hash else ()
    constructive_objective = (
        "Use the authorized exact observations only as conjecture-forming data. "
        if seed_hash
        else "Work from the statement without a task-specific executable oracle. "
    ) + (
        "Infer one closed theorem and build a checkable lemma DAG that explains "
        "local obstructions and the passage from local to global."
    )
    adversarial_objective = (
        "Start from the exact observations and search aggressively for stronger "
        if seed_hash
        else "Search aggressively for stronger false variants and boundary failures. "
    ) + (
        "Use the surviving boundary between examples and counterexamples to state "
        "the sharp classification and a proof route."
    )
    entries = (
        (
            "structural_classification",
            ResearchRole.EXPLORER,
            (),
            (),
            "Work blindly from the statement. Seek a sharp structural classification, "
            "including existence, necessity, sufficiency and maximality. Prefer a "
            "conceptual invariant and expose every boundary assumption.",
        ),
        (
            "constructive_from_exact_data",
            ResearchRole.CONSTRUCTOR,
            exact_hashes,
            (),
            constructive_objective,
        ),
        (
            "adversarial_counterexample_route",
            ResearchRole.FALSIFIER,
            exact_hashes,
            (),
            adversarial_objective,
        ),
    )
    plan: list[dict[str, Any]] = []
    for slot, (direction, role, hashes, parents, objective) in enumerate(entries, 1):
        job = ResearchJob(
            job_id=f"job_frontier_g{generation:02d}_b{slot}",
            agent_id=f"agent_frontier_g{generation:02d}_b{slot}",
            objective=objective,
            role=role,
            phase=f"frontier_generation_{generation:02d}_proposal",
            branch_id=f"frontier-g{generation:02d}-b{slot}",
            allowed_artifact_hashes=hashes,
            priority=10,
            **_job_settings(args, role),
        )
        plan.append(
            {
                "job": job.to_dict(),
                "direction_id": direction,
                "parent_candidate_ids": list(parents),
                "repair_count": 0,
            }
        )
    return plan


def _adaptive_plan(
    generation: int,
    *,
    frontier: AdaptiveFrontier,
    seed_hash: str | None,
    entropy_reset_threshold: float,
    max_repairs: int,
    args: argparse.Namespace,
) -> list[dict[str, Any]]:
    elites = frontier.select_elites(
        limit=3,
        preserve_lineages=(
            args.evaluator == "unit_distance"
            and bool(getattr(args, "seed_hint_sha256", None))
        ),
    )
    if not elites:
        return _seed_plan(generation, seed_hash=seed_hash, args=args)
    history = frontier.generation_history()
    entropy = float(history[-1].get("family_entropy", 0.0)) if history else 0.0
    hint_hash = getattr(args, "seed_hint_sha256", None)
    plan: list[dict[str, Any]] = []

    repair_parent = next(
        (
            candidate
            for candidate in elites
            if candidate.obligations and candidate.repair_count < max_repairs
        ),
        elites[0],
    )
    if repair_parent.obligations and repair_parent.repair_count < max_repairs:
        obligations = "\n".join(f"- {item}" for item in repair_parent.obligations)
        repair_objective = (
            "Repair only the concrete referee obligations below. Preserve correct "
            "parts of the parent, but replace any invalid step with a checkable one. "
            "Return the complete revised claim and proof, not commentary about editing.\n"
            f"OBLIGATIONS:\n{obligations}"
        )
        repair_count = repair_parent.repair_count + 1
        repair_direction = "directed_obligation_repair"
    else:
        repair_objective = (
            "Strengthen the parent candidate at its weakest logical transition. "
            "Make every quantifier, constant dependency and limiting step independently "
            "checkable; do not broaden the theorem without proof."
        )
        repair_count = repair_parent.repair_count
        repair_direction = "rigor_strengthening_mutation"
    repair_job = ResearchJob(
        job_id=f"job_frontier_g{generation:02d}_b1",
        agent_id=f"agent_frontier_g{generation:02d}_b1",
        objective=repair_objective,
        role=ResearchRole.CONSTRUCTOR,
        phase=f"frontier_generation_{generation:02d}_mutation",
        branch_id=f"frontier-g{generation:02d}-b1",
        allowed_artifact_hashes=tuple(
            item
            for item in (seed_hash, hint_hash, repair_parent.artifact_hash)
            if item
        ),
        priority=10,
        **_job_settings(args, ResearchRole.CONSTRUCTOR),
    )
    plan.append(
        {
            "job": repair_job.to_dict(),
            "direction_id": repair_direction,
            "parent_candidate_ids": [repair_parent.candidate_id],
            "repair_count": repair_count,
        }
    )

    attack_parent = elites[1] if len(elites) > 1 else elites[0]
    if args.evaluator == "universal_power_modulus":
        attack_objective = (
            "Try to destroy the parent theorem or its proof with the smallest exact "
            "counterexample, especially at excluded primes, prime powers and boundary "
            "quantifiers. If it survives, mutate it into the sharpest statement that "
            "does survive and give the repaired proof mechanism."
        )
    elif args.evaluator == "unit_distance":
        attack_objective = (
            "Try to destroy the parent resolution at its asymptotic quantifiers, "
            "distinctness, injectivity, unit-pair multiplicity, constant dependencies, "
            "and passage to infinitely many sizes. If it survives, return the complete "
            "sharpened resolution; otherwise retain the decisive gap or counterexample."
        )
    elif args.evaluator == "difference_basis":
        attack_objective = (
            "Recompute the parent's first missing positive difference exactly, then "
            "change its explicit basis or A/B/m product to lower |basis|^2/k. Return "
            "the complete new literal construction, not only an algorithm or advice. "
            "Reject any mutation with duplicates, negative entries, or a coverage gap."
        )
    else:
        attack_objective = (
            "Try to destroy the parent theorem at its quantifiers, boundary cases and "
            "weakest implication. If it survives, return the complete sharpened result; "
            "otherwise retain the decisive gap or counterexample."
        )
    attack_job = ResearchJob(
        job_id=f"job_frontier_g{generation:02d}_b2",
        agent_id=f"agent_frontier_g{generation:02d}_b2",
        objective=attack_objective,
        role=ResearchRole.FALSIFIER,
        phase=f"frontier_generation_{generation:02d}_adversarial_mutation",
        branch_id=f"frontier-g{generation:02d}-b2",
        allowed_artifact_hashes=tuple(
            item
            for item in (seed_hash, hint_hash, attack_parent.artifact_hash)
            if item
        ),
        priority=5,
        **_job_settings(args, ResearchRole.FALSIFIER),
    )
    plan.append(
        {
            "job": attack_job.to_dict(),
            "direction_id": "adversarial_boundary_mutation",
            "parent_candidate_ids": [attack_parent.candidate_id],
            "repair_count": attack_parent.repair_count,
        }
    )

    if entropy < entropy_reset_threshold:
        reset_objective = (
            "The active frontier has collapsed onto one method family. Work blindly "
            "and derive the theorem through a genuinely different representation. "
            "Avoid copying the standard route; switch among geometric, algebraic, "
            "combinatorial, probabilistic, analytic or computational viewpoints and "
            "expose exactly where the new route could fail."
        )
        reset_role = ResearchRole.INDEPENDENT_REDERIVER
        reset_hashes: tuple[str, ...] = (hint_hash,) if hint_hash else ()
        reset_parents: list[str] = []
        reset_direction = "entropy_representation_reset"
        reset_repair = 0
    else:
        parent = elites[2] if len(elites) > 2 else elites[-1]
        reset_objective = (
            "Translate the parent result into a representation unlike its current "
            "proof, then independently re-establish or refute each implication. "
            "The output must be a complete candidate, with no appeal to consensus."
        )
        reset_role = ResearchRole.CONSTRUCTOR
        reset_hashes = tuple(
            item for item in (hint_hash, parent.artifact_hash) if item
        )
        reset_parents = [parent.candidate_id]
        reset_direction = "representation_shift_mutation"
        reset_repair = parent.repair_count
    reset_job = ResearchJob(
        job_id=f"job_frontier_g{generation:02d}_b3",
        agent_id=f"agent_frontier_g{generation:02d}_b3",
        objective=reset_objective,
        role=reset_role,
        phase=f"frontier_generation_{generation:02d}_diversity",
        branch_id=f"frontier-g{generation:02d}-b3",
        allowed_artifact_hashes=reset_hashes,
        priority=10,
        **_job_settings(args, reset_role),
    )
    plan.append(
        {
            "job": reset_job.to_dict(),
            "direction_id": reset_direction,
            "parent_candidate_ids": reset_parents,
            "repair_count": reset_repair,
        }
    )
    return plan


def _load_or_create_proposal_plan(
    store: CampaignStore,
    frontier: AdaptiveFrontier,
    generation: int,
    *,
    seed_hash: str | None,
    args: argparse.Namespace,
) -> list[dict[str, Any]]:
    existing = _event_payload(
        store, "frontier_generation_planned", generation=generation
    )
    if existing is not None:
        return list(existing["entries"])
    if generation == 1:
        entries = _seed_plan(generation, seed_hash=seed_hash, args=args)
    else:
        entries = _adaptive_plan(
            generation,
            frontier=frontier,
            seed_hash=seed_hash,
            entropy_reset_threshold=args.entropy_reset_threshold,
            max_repairs=args.max_repairs,
            args=args,
        )
    store.event_log.append(
        "frontier_generation_planned",
        {"generation": generation, "entries": entries},
        actor="adaptive_frontier",
    )
    return entries


def _ingest_candidates(
    frontier: AdaptiveFrontier,
    scheduler: CampaignScheduler,
    generation: int,
    entries: list[dict[str, Any]],
) -> list[str]:
    states = scheduler.states()
    candidate_ids: list[str] = []
    existing_by_job = {
        candidate.source_job_id: candidate
        for candidate in frontier.candidates().values()
        if candidate.generation == generation
    }
    for entry in entries:
        job = ResearchJob.from_dict(entry["job"])
        if job.job_id in existing_by_job:
            candidate_ids.append(existing_by_job[job.job_id].candidate_id)
            continue
        state = states.get(job.job_id)
        if state is None or state.result is None:
            continue
        candidate = candidate_from_result(
            generation=generation,
            branch_id=job.branch_id,
            direction_id=entry["direction_id"],
            source_job_id=job.job_id,
            result=state.result,
            parent_candidate_ids=tuple(entry.get("parent_candidate_ids", ())),
            repair_count=int(entry.get("repair_count", 0)),
        )
        frontier.add(candidate)
        candidate_ids.append(candidate.candidate_id)
    return candidate_ids


def _load_or_create_review_plan(
    store: CampaignStore,
    frontier: AdaptiveFrontier,
    generation: int,
    *,
    args: argparse.Namespace,
) -> list[dict[str, Any]]:
    existing = _event_payload(store, "frontier_reviews_planned", generation=generation)
    if existing is not None:
        return list(existing["entries"])
    candidates = sorted(
        (
            candidate
            for candidate in frontier.candidates().values()
            if candidate.generation == generation
        ),
        key=lambda item: item.candidate_id,
    )[:3]
    entries = []
    for index, candidate in enumerate(candidates, 1):
        job = ResearchJob(
            job_id=f"job_frontier_g{generation:02d}_review_{index}",
            agent_id=f"agent_frontier_g{generation:02d}_review_{index}",
            objective=(
                "Act as a hostile referee, not a coauthor. Check the exact candidate "
                "against the campaign statement. Return supported only if every "
                "quantifier and implication is justified. Put each repairable failure "
                "as one concrete obligation in gaps; if false, retain an exact "
                "counterexample and use refutes_branch=true. Do not improve the proof. "
                "For unit-distance reviews, enforce these fixed sanity checks: "
                "I(P,{unit circles centered at P})=2*nu(P), so O(n^(4/3)) is "
                "asymptotically weaker than n^(1+C/log log n) and does not resolve "
                "the target; the square grid has four oriented unit step vectors and "
                "2(n-sqrt(n)) unordered nearest-neighbor unit pairs, while the Erdos "
                "superlinear lower bound uses chosen longer steps, not nearest-grid "
                "edges. A diagnosis that one route fails is not a resolution of the "
                "original problem."
            ),
            role=ResearchRole.HOSTILE_REFEREE,
            phase=f"frontier_generation_{generation:02d}_review",
            branch_id=candidate.branch_id,
            dependencies=(candidate.source_job_id,),
            priority=5,
            **_job_settings(args, ResearchRole.HOSTILE_REFEREE),
        )
        entries.append({"candidate_id": candidate.candidate_id, "job": job.to_dict()})
    store.event_log.append(
        "frontier_reviews_planned",
        {"generation": generation, "entries": entries},
        actor="adaptive_frontier",
    )
    return entries


def _review_and_score(
    frontier: AdaptiveFrontier,
    scheduler: CampaignScheduler,
    generation: int,
    review_entries: list[dict[str, Any]],
    *,
    evaluator: Any,
) -> None:
    states = scheduler.states()
    reviews: dict[str, dict[str, Any]] = {}
    for entry in review_entries:
        candidate_id = entry["candidate_id"]
        job = ResearchJob.from_dict(entry["job"])
        state = states.get(job.job_id)
        review = state.result.get("parsed", {}) if state and state.result else None
        if review is not None:
            reviews[candidate_id] = review
            frontier.record_review(
                candidate_id,
                review_job_id=job.job_id,
                review=review,
            )
    for candidate in list(frontier.candidates().values()):
        if candidate.generation != generation or candidate.score is not None:
            continue
        review = reviews.get(candidate.candidate_id)
        score = frontier.score(candidate.candidate_id, evaluator, review=review)
        if evaluator.name == "difference-basis-replication-v1" and (
            "strict_improvement=true" not in score.evidence
        ):
            frontier.set_status(candidate.candidate_id, "discarded")
            continue
        exact_construction_passed = (
            evaluator.name == "difference-basis-replication-v1"
            and score.rigor == 1.0
        )
        if (
            review
            and review.get("verdict") == "refuted"
            and not exact_construction_passed
        ):
            frontier.set_status(candidate.candidate_id, "refuted")


def _snapshot(
    store: CampaignStore,
    frontier: AdaptiveFrontier,
    broker: ModelBroker,
    *,
    status: str,
    generation: int,
    decision: dict[str, Any],
) -> None:
    candidates = list(frontier.candidates().values())
    ranked = sorted(
        (
            candidate
            for candidate in candidates
            if candidate.score is not None
            and candidate.status not in {"duplicate", "refuted", "discarded"}
            and candidate.verdict != "refuted"
        ),
        key=lambda item: item.score.total,
        reverse=True,
    )
    _write_state(
        store,
        status=status,
        generation=generation,
        generations_completed=len(frontier.generation_history()),
        candidate_count=len(candidates),
        top_candidates=[candidate.to_dict() for candidate in ranked[:3]],
        stop_decision=decision,
        broker_metrics=broker.metrics.to_dict(),
        global_gate_metrics=get_global_request_gate().metrics.to_dict(),
        integrity=CampaignProvenance(store).verify(),
    )


async def run(args: argparse.Namespace) -> dict[str, Any]:
    campaign_root = Path(args.campaign_root).resolve()
    campaign_path = campaign_root / args.campaign_id
    if campaign_path.exists():
        store = CampaignStore(campaign_root, args.campaign_id)
        _validate_resume_protocol(store, args)
    else:
        store = CampaignStore.create(
            campaign_root,
            args.campaign_id,
            problem=Path(args.problem_file).resolve().read_text(encoding="utf-8"),
            protocol=_protocol(args),
        )
    _register_seed_hint(store, args)
    _write_state(store, status="initializing", heartbeat="alive")

    seed_hash: str | None = None
    if args.evaluator == "universal_power_modulus":
        seed = await _run_dataset_tool(
            store,
            job_id="job_frontier_seed_observations",
            mode="observations",
            max_exponent=96,
            integer_bound=512,
        )
        if seed.status is not VerificationStatus.PROVEN:
            raise RuntimeError("exact seed observation generation failed")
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
    configured_models = {
        args.model,
        _role_model(args, ResearchRole.CONSTRUCTOR),
        _role_model(args, ResearchRole.EXPLORER),
        _role_model(args, ResearchRole.FALSIFIER),
        _role_model(args, ResearchRole.HOSTILE_REFEREE),
    }
    worker = ResilientWorker(
        MathematicalWorker(
            store,
            broker,
            model_digests={
                model: _model_manifest_digest(model) for model in configured_models
            },
        ),
        store,
    )
    scheduler = CampaignScheduler(store, worker, max_slots=3)
    frontier = AdaptiveFrontier(store)
    if args.evaluator == "universal_power_modulus":
        evaluator = UniversalPowerModulusEvaluator()
    elif args.evaluator == "unit_distance":
        evaluator = UnitDistanceReplicationEvaluator()
    elif args.evaluator == "difference_basis":
        evaluator = DifferenceBasisReplicationEvaluator()
    else:
        evaluator = StructuralEvaluator()
    stop_heartbeat = asyncio.Event()
    heartbeat_task = asyncio.create_task(_heartbeat(store, stop_heartbeat))
    decision: dict[str, Any] = {"stop": False, "reason": "continue"}
    last_generation = 0
    try:
        for generation in range(1, args.max_generations + 1):
            last_generation = generation
            if frontier.generation_completed(generation):
                decision = frontier.stop_decision(
                    patience=args.plateau_patience,
                    min_delta=args.plateau_min_delta,
                    success_score=args.success_score,
                )
                if decision["stop"]:
                    break
                continue
            await _wait_for_resources(store)
            _write_state(store, status="running", generation=generation)
            proposal_entries = _load_or_create_proposal_plan(
                store,
                frontier,
                generation,
                seed_hash=seed_hash,
                args=args,
            )
            scheduler.submit(
                [ResearchJob.from_dict(entry["job"]) for entry in proposal_entries]
            )
            await scheduler.run()
            candidate_ids = _ingest_candidates(
                frontier, scheduler, generation, proposal_entries
            )
            if not candidate_ids:
                decision = {"stop": True, "reason": "generation_produced_no_candidates"}
                break

            review_entries = _load_or_create_review_plan(
                store, frontier, generation, args=args
            )
            scheduler.submit(
                [ResearchJob.from_dict(entry["job"]) for entry in review_entries]
            )
            await scheduler.run()
            _review_and_score(
                frontier,
                scheduler,
                generation,
                review_entries,
                evaluator=evaluator,
            )
            frontier.mark_duplicates(generation=generation)
            frontier.complete_generation(generation)
            decision = frontier.stop_decision(
                patience=args.plateau_patience,
                min_delta=args.plateau_min_delta,
                success_score=args.success_score,
            )
            _snapshot(
                store,
                frontier,
                broker,
                status="checkpointed",
                generation=generation,
                decision=decision,
            )
            if decision["stop"]:
                break
    finally:
        stop_heartbeat.set()
        await heartbeat_task
        await broker.close()

    if not decision["stop"]:
        decision = {"stop": True, "reason": "generation_budget_exhausted"}
    stop_payload = {"generation": last_generation, **decision}
    latest_stop = next(
        (
            event.get("payload", {})
            for event in reversed(store.event_log.records())
            if event.get("event_type") == "frontier_search_stopped"
        ),
        None,
    )
    if latest_stop != stop_payload:
        store.event_log.append(
            "frontier_search_stopped",
            stop_payload,
            actor="adaptive_frontier",
        )

    final_exact = None
    if args.evaluator == "universal_power_modulus":
        final_exact = await _run_dataset_tool(
            store,
            job_id="job_frontier_final_exact",
            mode="verify",
            max_exponent=192,
            integer_bound=1024,
        )
    elites = frontier.select_elites(limit=3)
    claim_id = None
    if (
        final_exact is not None
        and elites
        and elites[0].score
        and elites[0].score.objective >= 0.95
    ):
        ledger = CampaignLedger(store)
        claims = ledger.claims()
        if claims:
            claim_id = next(iter(claims))
        else:
            claim = Claim(
                statement=elites[0].claim,
                domain="elementary_number_theory",
                created_by_job=elites[0].source_job_id,
                supporting_artifact_hashes=(elites[0].artifact_hash,),
            )
            ledger.create_claim(claim)
            claim_id = claim.claim_id
        claim = ledger.claims()[claim_id]
        if (
            claim.status is ClaimStatus.PROPOSED
            and final_exact.status is VerificationStatus.PROVEN
        ):
            gatekeeper = DiscoveryGatekeeper(store)
            gatekeeper.apply(
                claim_id,
                gatekeeper.computational((final_exact,)),
                reviewer_job_id="job_frontier_exact_gate",
            )

    result = {
        "campaign_id": store.campaign_id,
        "status": "completed",
        "stop_decision": decision,
        "generations_completed": len(frontier.generation_history()),
        "candidate_count": len(frontier.candidates()),
        "elite_candidate_ids": [candidate.candidate_id for candidate in elites],
        "top_score": elites[0].score.to_dict() if elites and elites[0].score else None,
        "claim_id": claim_id,
        "final_exact": final_exact.to_dict() if final_exact is not None else None,
        "provenance": CampaignProvenance(store).verify(),
        "campaign_path": str(store.path),
    }
    atomic_write(
        store.path / "release" / "adaptive-frontier-final-summary.json",
        json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True).encode()
        + b"\n",
    )
    _write_state(
        store,
        status="completed",
        heartbeat="stopped",
        stop_decision=decision,
        final_summary=result,
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-id", default=DEFAULT_CAMPAIGN)
    parser.add_argument("--campaign-root", default=str(REPO_ROOT / "campaigns"))
    parser.add_argument("--problem-file", default=str(DEFAULT_PROBLEM))
    parser.add_argument(
        "--seed-hint-file",
        help=(
            "preregistered Markdown hint retained by SHA-256 and exposed only to "
            "proposal/mutation agents"
        ),
    )
    parser.add_argument(
        "--seed-hint-label",
        help="stable human-readable label for the preregistered hint",
    )
    parser.add_argument("--config", default=str(REPO_ROOT / "config.yaml"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--constructor-model",
        help="optional model used for constructor jobs; defaults to --model",
    )
    parser.add_argument(
        "--explorer-model",
        help="optional model used for explorer/rederiver jobs; defaults to --model",
    )
    parser.add_argument(
        "--falsifier-model",
        help="optional model used for falsifier jobs; defaults to --model",
    )
    parser.add_argument(
        "--reviewer-model",
        help="optional model used for hostile referee jobs; defaults to --model",
    )
    parser.add_argument("--constructor-num-ctx", type=int)
    parser.add_argument("--explorer-num-ctx", type=int)
    parser.add_argument("--falsifier-num-ctx", type=int)
    parser.add_argument("--reviewer-num-ctx", type=int)
    parser.add_argument(
        "--evaluator",
        choices=(
            "universal_power_modulus",
            "unit_distance",
            "difference_basis",
            "structural",
        ),
        default="universal_power_modulus",
    )
    parser.add_argument("--max-generations", type=int, default=12)
    parser.add_argument("--max-repairs", type=int, default=3)
    parser.add_argument("--plateau-patience", type=int, default=3)
    parser.add_argument("--plateau-min-delta", type=float, default=0.015)
    parser.add_argument("--success-score", type=float, default=0.84)
    parser.add_argument("--entropy-reset-threshold", type=float, default=0.55)
    parser.add_argument("--max-tokens", type=int, default=16384)
    parser.add_argument("--capsule-max-tokens", type=int, default=8192)
    parser.add_argument("--num-ctx", type=int, default=1_048_576)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--think", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument(
        "--output-mode",
        choices=("direct_json", "reason_then_capsule"),
        default="reason_then_capsule",
    )
    parser.add_argument("--timeout", type=float, default=1800.0)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.seed_hint_file:
        hint_path = Path(args.seed_hint_file).resolve()
        hint_bytes = hint_path.read_bytes()
        args.seed_hint_text = hint_bytes.decode("utf-8")
        args.seed_hint_sha256 = hashlib.sha256(hint_bytes).hexdigest()
        args.seed_hint_label = args.seed_hint_label or hint_path.stem
    else:
        args.seed_hint_text = None
        args.seed_hint_sha256 = None
        args.seed_hint_label = None
    if args.max_generations < 1 or args.max_repairs < 0:
        raise SystemExit("generation and repair budgets must be nonnegative")
    if not 0.0 <= args.entropy_reset_threshold <= 1.0:
        raise SystemExit("--entropy-reset-threshold must be between zero and one")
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
