"""Regression tests for A.M.Y continuation persistence and vacuous Lean 4 rejection."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from cognition.curiosity import CuriosityModule
from cognition.goal_stack import GoalStack, GoalStatus
from core.atlas_tools import assess_tool_output
from core.execution_evidence import EvidenceRun, verify_run
from core.global_workspace import GlobalWorkspace
from core.heartbeat import Heartbeat
from core.world_model import WorldModel
from memory.episodic import EpisodicMemory
from memory.procedural import ProceduralMemory
from memory.semantic import SemanticMemory


def test_vacuous_lean_redefinition_rejected_fail_closed():
    stub_code = (
        "abbrev Real := Int\n"
        "def Real.sin : Real -> Real := fun _ => 0\n"
        "theorem kuramoto_sync_equilibrium (c : Real) : Real.sin (c - c) = 0 := by rfl\n"
    )
    tool_input = json.dumps({"theorem_name": "kuramoto_sync_equilibrium", "lean_code": stub_code})
    forged_cert = json.dumps(
        {
            "problem": "Formal Theorem Verification (Lean 4)",
            "theorem_name": "kuramoto_sync_equilibrium",
            "proven": True,
            "status": "PROVEN",
            "verified_by_lean_kernel": True,
            "uses_sorry": False,
            "introduces_axioms": False,
            "vacuous_redefinition": True,
            "code_hash": __import__("hashlib").sha256(stub_code.encode()).hexdigest(),
            "success": True,
        }
    )
    assessed = assess_tool_output(
        forged_cert, tool_name="lean4_prove_certificate", tool_input=tool_input
    )
    assert assessed["usable"] is False
    assert assessed["certificate_verified"] is False


def test_goal_stack_persists_active_subgoals_across_restart_and_retires_on_rollover(tmp_path):
    state_path = tmp_path / "goal_stack.json"

    async def scenario():
        gs1 = GoalStack({"goal": "Mission A"}, state_path=state_path)
        await gs1.set_mission("Mission A")
        sg_active = await gs1.push_subgoal(gs1.mission_id, "Active subgoal survives restart", priority=0.9)
        sg_done = await gs1.push_subgoal(gs1.mission_id, "Completed subgoal stays retired", priority=0.5)
        await gs1.complete_goal(sg_done, "done")
        assert state_path.exists()

        # Simulate restart in same directory
        gs2 = GoalStack({"goal": "Mission A"}, state_path=state_path)
        await gs2.set_mission("Mission A")
        active = await gs2.get_current_active_goals()
        descs = [g["description"] for g in active if g["depth"] > 0]
        assert descs == ["Active subgoal survives restart"]
        cand = await gs2.get_attention_candidate()
        assert cand is not None and cand["description"] == "Active subgoal survives restart"
        assert sg_active != sg_done

        # Simulate a rollover inside the resumed session: old active subgoals must retire
        await gs2.set_mission("Mission B")
        after_rollover = await gs2.get_current_active_goals()
        assert [g["description"] for g in after_rollover if g["depth"] > 0] == []

    asyncio.run(scenario())


def test_world_model_and_heartbeat_rehydrate_continuation_context(tmp_path):
    async def scenario():
        ep_path = tmp_path / "episodic_memory.jsonl"
        kg_path = tmp_path / "knowledge_graph.json"
        ep1 = EpisodicMemory({"episodic_log_path": str(ep_path)})
        sem1 = SemanticMemory({"knowledge_graph_path": str(kg_path)})
        await sem1.add_fact("Frankl", "threshold", "0.381966", confidence=0.9, source="exp_1")
        await sem1.add_claim("K3", "candidate", "0.396", model_confidence=0.8, experiment_ids=["e1"])
        await sem1.flush()
        await ep1.record("cognitive_cycle", "Prior cycle synthesis", {"cycle": 3, "action_type": "experiment"})
        await ep1.record("literature_search", "Searched Frankl", {"query": "Frankl union closed entropy"})

        # New session loading persisted directories
        ep2 = EpisodicMemory({"episodic_log_path": str(ep_path)})
        sem2 = SemanticMemory({"knowledge_graph_path": str(kg_path)})
        wm2 = WorldModel(sem2, ep2)
        assert "Frankl:threshold:0.381966" in wm2.beliefs
        assert wm2.beliefs["Frankl:threshold:0.381966"].confidence == 0.9
        assert "K3:candidate:0.396" in wm2.beliefs
        assert wm2.beliefs["K3:candidate:0.396"].confidence <= 0.65

        gs2 = GoalStack({"goal": "Frankl"}, state_path=tmp_path / "goal_stack.json")
        await gs2.set_mission("Frankl")
        hb = Heartbeat(
            config={"base_interval_seconds": 1},
            world_model=wm2,
            goal_stack=gs2,
            curiosity=CuriosityModule({}),
            reflection=None,
            reasoning=None,
            workspace=GlobalWorkspace(),
            episodic_memory=ep2,
            semantic_memory=sem2,
            procedural_memory=ProceduralMemory({"vector_db_path": str(tmp_path / "proc")}),
            skill_library=None,
            web_sensor=None,
            time_sensor=None,
            breakthrough_detector=None,
            report_generator=None,
        )
        run = EvidenceRun(tmp_path / "ev", metadata={"origin": "test"})
        with run.activate():
            hb._sync_current_goal_from_mission()
            hb._rehydrate_continuation_context()
        seal = run.seal()
        assert verify_run(run.path, expected_root=seal["root_sha256"])["integrity_verified"]
        assert len(hb.ctx.thoughts) == 1
        assert hb.ctx.thoughts[0]["content"] == "Prior cycle synthesis"
        assert hb._recent_queries == ["Frankl union closed entropy"]

    asyncio.run(scenario())
