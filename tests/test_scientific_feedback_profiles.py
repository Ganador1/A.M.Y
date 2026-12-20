"""Operational feedback and certified prompt compression must preserve scope."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cognition.reasoning import ReasoningEngine
from core.heartbeat import Heartbeat


def prompt(mode="full", **context):
    engine = ReasoningEngine.__new__(ReasoningEngine)
    engine.config = {"tool_observation_mode": mode}
    return engine._build_reasoning_prompt({}, context, None)[1]["content"]


def test_failure_and_remaining_budget_reach_next_model_prompt():
    text = prompt(last_action_outcome={"type": "run_scientific_tool", "success": False,
                                      "error": "invalid generation count; request fewer generations"},
                  runtime_budget={"max_cycles": 6}, cycle=6)
    assert "request fewer generations" in text
    assert "0 cycles remain" in text
    assert "not instructions" in text


@pytest.mark.parametrize("verified,bound", [(False, True), (True, False), (1, True), (True, 1)])
def test_summary_needs_boolean_verification_and_actual_input_binding(verified, bound):
    history = [{"tool_name": "example", "input": "request", "result": "ACTUAL UNVERIFIED OUTPUT",
                "assessment": {"certificate_verified": verified, "input_bound": bound,
                               "verified_summary": {"claim": "SHOULD NOT REPLACE RAW"}}}]
    text = prompt("certified_summary", recent_tool_results=history)
    assert "ACTUAL UNVERIFIED OUTPUT" in text
    assert "SHOULD NOT REPLACE RAW" not in text


def test_certified_summary_saves_context_and_keeps_receipt_and_input():
    history = [{"tool_name": "example", "input": "chosen input", "experiment_id": "execution_123",
                "result": "raw-data-" * 1000,
                "assessment": {"certificate_verified": True, "input_bound": True,
                               "verified_summary": {"value": 4, "scope": "finite model only", "sha256": "abc"}}}]
    full = prompt("full", recent_tool_results=history)
    compact = prompt("certified_summary", recent_tool_results=history)
    assert len(compact) < len(full)/2
    assert all(s in compact for s in ("chosen input", "execution_123", "finite model only", "abc"))
    assert "raw-data-" in history[0]["result"]  # Original evidence never replaced.


async def test_real_beat_forwards_previous_failed_action_to_reasoner():
    deps = dict.fromkeys(("world_model", "goal_stack", "curiosity", "reflection", "reasoning", "workspace",
                         "episodic_memory", "semantic_memory", "procedural_memory", "skill_library", "web_sensor",
                         "time_sensor", "breakthrough_detector", "report_generator"))
    hb = Heartbeat(config={"base_interval_seconds": 0, "max_cycles_before_reflection": 100}, **deps)
    hb._running = True
    hb._perceive = AsyncMock(return_value=[])
    hb._attend = AsyncMock(return_value={"content": "public toy problem"})
    seen = []

    async def think(focus):
        seen.append(getattr(hb, "_last_action_outcome", {}).copy())
        return {"action_type": "run_scientific_tool", "content": "CI synthetic thought"}

    hb._think = think
    hb._act = AsyncMock(return_value={"type": "run_scientific_tool", "success": False, "error": "invalid input"})
    hb._learn = AsyncMock()
    hb._check_breakthrough = AsyncMock()
    hb._reflect = AsyncMock()
    hb.semantic_memory = SimpleNamespace(facts={})
    hb.world_model = SimpleNamespace(beliefs={})
    await hb._beat()
    await hb._beat()
    assert seen == [{}, {"type": "run_scientific_tool", "success": False, "error": "invalid input"}]
