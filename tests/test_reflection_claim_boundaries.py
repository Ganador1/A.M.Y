"""Legacy reflection may retain hypotheses but cannot certify its own prose."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cognition.reflection import ReflectionModule
from core.execution_evidence import EvidenceRun, verify_run
from memory.episodic import EpisodicMemory
from memory.semantic import SemanticMemory


def setup(tmp_path, patterns=None):
    episodic = EpisodicMemory({"episodic_log_path": str(tmp_path / "episodes.jsonl")})
    semantic = SemanticMemory({"knowledge_graph_path": str(tmp_path / "graph.json")})
    reflection = ReflectionModule(episodic, semantic)
    if patterns is not None:
        reflection.reasoning_engine = object()
        reflection._extract_patterns_llm = AsyncMock(return_value=patterns)
    world = SimpleNamespace(prune_low_confidence=AsyncMock())
    goals = SimpleNamespace(mission_id=None, push_subgoal=AsyncMock())
    return episodic, semantic, reflection, world, goals


def insight(confidence=.99, experiment_ids=None):
    return {"topic": "arithmetic", "content": "2+2=5", "confidence": confidence,
            "experiment_ids": experiment_ids or []}


async def test_false_reflection_repeated_with_existing_reference_stays_unverified(tmp_path):
    patterns = {"insights": [insight(experiment_ids=["present-in-episode", "fabricated", "present-in-episode", 12])]}
    ep, sem, ref, world, goals = setup(tmp_path, patterns)
    await ep.record("experiment", "2+2=4", {"experiment_id": "present-in-episode", "certificate_verified": True})
    # This event is a fixture, deliberately not a verified native receipt.
    # Even an actually existing certificate cannot establish the false claim.
    for _ in range(6):
        await ref.reflect(world, goals)
    await sem.flush()
    loaded = SemanticMemory({"knowledge_graph_path": str(tmp_path / "graph.json")})
    assert loaded.facts == {}
    assert await loaded.get_high_confidence() == []
    claim, = loaded.claims.values()
    assert claim["object"] == "2+2=5" and 2+2 != 5
    assert claim["times_reported"] == 6 and "confidence" not in claim
    assert claim["verification_status"] == "unverified_model_claim"
    assert claim["interpretation_verified"] is False
    assert all(o["experiment_ids"] == ["present-in-episode", "fabricated"] for o in claim["observations"])
    assert all(o["known_experiment_ids"] == [] for o in claim["observations"])


async def test_reflection_preserves_existing_fact_without_reinforcing_it(tmp_path):
    ep, sem, ref, world, goals = setup(tmp_path, {"insights": [insight()]})
    await ep.record("cognitive_cycle", "unverified repeated assertion")
    await sem.add_fact("arithmetic", "insight", "2+2=5", confidence=.2, source="historical")
    before = copy.deepcopy(sem.facts)
    for _ in range(6):
        await ref.reflect(world, goals)
    assert sem.facts == before
    assert next(iter(sem.claims.values()))["times_reported"] == 6


async def test_heuristic_fallback_retains_observations_as_claims(tmp_path):
    ep, sem, ref, world, goals = setup(tmp_path)
    for _ in range(2):
        await ep.record("research", "model text", {"query": "cosmology"})
    await ep.record("error", "synthetic execution error")
    await ref.reflect(world, goals)
    assert not sem.facts
    assert {c["subject"] for c in sem.claims.values()} == {"research_focus", "system_health"}
    assert all(c["interpretation_verified"] is False for c in sem.claims.values())


@pytest.mark.parametrize("confidence", [float("nan"), float("inf"), -1, 2, True, "certain"])
async def test_invalid_confidence_is_unknown_and_evidence_remains_finite(tmp_path, confidence):
    ep, sem, ref, world, goals = setup(tmp_path, {"insights": [insight(confidence)]})
    await ep.record("cognitive_cycle", "fixture")
    evidence = EvidenceRun(tmp_path / "evidence", metadata={"kind": "synthetic_claim_QA", "model_calls": 0})
    with evidence.activate():
        await ref.reflect(world, goals)
    seal = evidence.seal()
    assert verify_run(evidence.path, expected_root=seal["root_sha256"])["integrity_verified"]
    records = [json.loads(line) for line in evidence.events_path.read_text().splitlines()]
    claim_ends = [r for r in records if r["kind"] == "reflection.claim_recording.end"]
    assert len(claim_ends) == 1
    payload = json.loads((evidence.path / claim_ends[0]["payload"]["path"]).read_text())
    claim = payload["output"]
    assert claim["observations"][-1]["model_confidence"] is None
    assert claim["interpretation_verified"] is False
    assert sem.facts == {}


@pytest.mark.parametrize("insights", [None, "not-a-list", [None, 7, "not-a-dict"]])
async def test_malformed_insight_container_cannot_create_fact(tmp_path, insights):
    ep, sem, ref, world, goals = setup(tmp_path, {"insights": insights})
    await ep.record("cognitive_cycle", "fixture")
    await ref.reflect(world, goals)
    assert not sem.facts and not sem.claims


async def test_prompt_labels_interpretations_and_self_estimates(tmp_path, monkeypatch):
    ep, sem, ref, world, goals = setup(tmp_path)
    await ep.record("cognitive_cycle", "fixture")
    client = SimpleNamespace(chat=AsyncMock(return_value={"message": {"content": '{"insights": []}'}}))
    ref.reasoning_engine = SimpleNamespace(client=client, reasoner_model="fixture-no-network", reasoner_ctx=1000)
    monkeypatch.setattr("core.ollama_client._load_env", lambda: None)
    await ref.reflect(world, goals)
    messages = client.chat.call_args.kwargs["messages"]
    prompt = "\n".join(m["content"] for m in messages)
    assert "not verified facts" in prompt and "self-estimate" in prompt
    assert "existing experiment IDs do not verify" in prompt
    assert '"experiment_ids": []' in prompt
    assert not sem.facts
