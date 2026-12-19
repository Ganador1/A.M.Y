"""Regression tests for 43dd53ad audit fixes, FrontierBoard, macOS RSS watchdog, and Lean tautology guards."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import pytest

from test_goal_focus import harness, start
from core import provenance
from core.frontier_board import FrontierBoard, classify_against_sota
from core.provenance import ProvenanceManager
from core.scientific_certificate_checks import (
    check_scientific_certificate,
    has_tautological_premise,
)
from sandbox.executor import SandboxExecutor


@pytest.mark.asyncio
async def test_truncation_recovery_scales_cap_cleanly(harness):
    engine = harness.heartbeat.reasoning
    engine.config["reasoner"]["max_tokens"] = 32768
    calls = []

    async def chat(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return {"done": True, "done_reason": "length", "message": {"content": '{"action_type":"experiment"}'}}
        return {
            "done": True,
            "done_reason": "stop",
            "message": {"content": '{"action_type":"think_more","content":"Recovered cleanly","new_facts":[]}'},
        }

    engine.client.chat = chat
    first = await engine.reason({}, {})
    second = await engine.reason({}, {})
    assert first["reasoning_failure"] == "output_truncated"
    assert "reasoning_failure" not in second
    assert calls[0]["max_tokens"] == 32768
    assert calls[1]["think"] is False
    assert calls[1]["max_tokens"] == 16384


@pytest.mark.asyncio
async def test_generate_experiment_code_never_leaks_thinking_prose(harness):
    engine = harness.heartbeat.reasoning
    engine.reasoner_think = True
    seen = []

    async def chat(**kwargs):
        seen.append(kwargs)
        return {
            "done": True,
            "done_reason": "length",
            "message": {"content": "", "thinking": "Need to write code first before printing."},
        }

    engine.client.chat = chat
    code = await engine.generate_experiment_code("Test hypothesis")
    assert seen[0]["think"] is False
    assert seen[0]["max_tokens"] == 4096
    assert "Need to write code" not in code
    assert "RuntimeError('empty_or_truncated_generated_code')" in code


@pytest.mark.asyncio
async def test_prompt_exposes_allowed_scientific_tools_frontier_board_and_pivot(harness, tmp_path):
    hb = harness.heartbeat
    board = FrontierBoard(
        tmp_path / "frontier_board.json",
        sota_baselines={"C_7^5": {"lower": 367, "upper": 401, "source": "Polak-Schrijver 2018"}},
    )
    board.record_verified_result(
        target="C_7^5",
        value=343,
        kind="lower_bound",
        cell="shannon-deep-05",
        experiment_id="exp_343",
        verifier="python+lean4",
        verified_independently=True,
        rate=343 ** (1 / 5),
    )
    hb._frontier_board = board
    hb.config["allowed_scientific_tools"] = ["lean4_prove_certificate", "graph_theory"]
    hb._cycles_without_verified_gain = 6

    await start(harness)
    await hb._think({"content": "Next step", "source": "goal_stack", "type": "goal"})

    sent = harness.transport.calls[-1]["messages"]
    sys_msg = sent[0]["content"]
    usr_msg = sent[1]["content"]
    assert "Enabled Scientific Tools" in sys_msg
    assert "graph_theory" in sys_msg
    assert "Shared Verified Frontier Board & SOTA Baselines" in usr_msg
    assert "BELOW_SOTA_REPRODUCTION" in usr_msg
    assert "MANDATORY STRATEGY PIVOT" in usr_msg


def test_frontier_board_rejects_unverified_and_classifies_rate_neutral(tmp_path):
    sota = {"C_7^5": {"lower": 367}, "C_7^10": {"lower": 135072}}
    board = FrontierBoard(tmp_path / "board.json", sota_baselines=sota)
    with pytest.raises(ValueError, match="unverified"):
        board.record_verified_result(
            target="C_7^6",
            value=1468,
            kind="lower_bound",
            cell="deep-05",
            experiment_id="bad_1468",
            verifier="none",
            verified_independently=False,
        )

    assert classify_against_sota(
        "C_7^10", 117649, "lower_bound", sota, rate=117649 ** 0.1, parent_rate=343 ** 0.2
    ) == "RATE_NEUTRAL_PRODUCT"
    assert classify_against_sota("C_7^5", 343, "lower_bound", sota) == "BELOW_SOTA_REPRODUCTION"
    assert classify_against_sota("C_7^5", 367, "lower_bound", sota) == "SOTA_MATCH"
    assert classify_against_sota("C_7^5", 368, "lower_bound", sota) == "NEW_SOTA_ADVANCE"

    assert board.record_dead_end(family="mod7_linear_k5", reason="Ceiling 343", cell="deep-05") is True
    assert board.record_dead_end(family="mod7_linear_k5", reason="Ceiling 343", cell="deep-03") is False


@pytest.mark.asyncio
async def test_sandbox_regex_refinements_and_security_preservations():
    ex = SandboxExecutor({"use_docker": False, "require_isolation": False})

    # Allowed method calls (.eval) and benign env var with 'token' in comment
    benign_code = (
        "# comment mentioning token budget\n"
        "import os\n"
        "os.environ['OMP_NUM_THREADS'] = '1'\n"
        "class Dummy:\n"
        "    def eval(self, x):\n"
        "        return x + 1\n"
        "print(Dummy().eval(41))\n"
    )
    ok_res = await ex.execute(benign_code, language="python")
    assert ok_res["success"] is True, ok_res
    assert ok_res["stdout"].strip() == "42"

    # Still blocked patterns
    for bad_code in (
        "print(eval('2+2'))",
        "exec('x=1')",
        "__import__('os').listdir('.')",
        "import builtins; builtins.exec('x=1')",
        "__builtins__.eval('2+2')",
        "import os; print(os.getenv('OLLAMA_API_KEY'))",
        "import os; print(dict(os.environ))",
        "open('.env').read()",
    ):
        bad_res = await ex.execute(bad_code, language="python")
        assert bad_res["success"] is False, f"Expected block for: {bad_code}"
        assert "Blocked by safety policy" in bad_res["stderr"]


@pytest.mark.asyncio
async def test_macos_rss_watchdog_kills_oversized_process():
    if sys.platform != "darwin":
        pytest.skip("macOS-specific RSS watchdog test")
    ex = SandboxExecutor({"use_docker": False, "require_isolation": False, "max_memory_mb": 64, "max_execution_time": 10})
    code = (
        "import time\n"
        "buf = bytearray(130 * 1024 * 1024)\n"
        "for i in range(0, len(buf), 4096):\n"
        "    buf[i] = 1\n"
        "time.sleep(3)\n"
        "print('SHOULD_NOT_FINISH')\n"
    )
    res = await ex.execute(code, language="python")
    assert res["success"] is False
    assert "RSS exceeded max_memory_mb" in res["stderr"], res


def test_lean4_tautological_premise_rejected_and_real_theorems_preserved():
    tautological_src = (
        "theorem bad_taut (a b c : Nat) (hform : a + b = c) : a + b = c := by\n"
        "  omega\n"
    )
    assert has_tautological_premise(tautological_src, "bad_taut") is True

    code_hash = hashlib.sha256(tautological_src.encode("utf-8")).hexdigest()
    cert_payload = {
        "problem": "Formal Theorem Verification (Lean 4)",
        "theorem_name": "bad_taut",
        "proven": True,
        "status": "PROVEN",
        "verified_by_lean_kernel": True,
        "uses_sorry": False,
        "introduces_axioms": False,
        "vacuous_redefinition": False,
        "named_declaration_verified": True,
        "return_code": 0,
        "success": True,
        "code_hash": code_hash,
    }
    audit = check_scientific_certificate(
        "lean4_prove_certificate",
        cert_payload,
        expected_input={"theorem_name": "bad_taut", "lean_code": tautological_src},
    )
    assert audit["valid"] is False
    assert any("tautological" in err for err in audit["errors"])

    genuine = "theorem add_swap (a b : Nat) : a + b = b + a := Nat.add_comm a b"
    assert has_tautological_premise(genuine, "add_swap") is False

    # Where the local campaign output is present (it is not distributed), also require zero false
    # positives across every theorem proven in pass-02 and pass-03-shannon.
    root = Path(__file__).resolve().parents[1] / "output" / "amy-portfolio-pass-20261209"
    checked = 0
    for campaign in ("pass-02", "pass-03-shannon"):
        audit_file = root / campaign / "sha256_manifest_and_audit.json"
        if not audit_file.exists():
            continue
        data = json.loads(audit_file.read_text(encoding="utf-8"))
        for cell in data.get("cells", []):
            for lc in cell.get("lean_certificates", []):
                if lc.get("proven") and lc.get("cert_audit_valid") and lc.get("theorem_lean_path"):
                    lp = Path(lc["theorem_lean_path"])
                    if lp.is_file():
                        src = lp.read_text(encoding="utf-8")
                        assert has_tautological_premise(src, str(lc.get("theorem_name") or "")) is False, (
                            f"False positive on genuine theorem {lp}"
                        )
                        checked += 1
    assert checked > 0 or not root.exists()


@pytest.mark.asyncio
async def test_certificate_gated_subgoal_completion_and_duplicate_detection(harness, tmp_path, monkeypatch):
    hb = harness.heartbeat
    monkeypatch.setattr(provenance, "_provenance", ProvenanceManager(tmp_path / "experiments"))
    stack, ids = await start(harness, children=1)
    goal_id = ids[0]

    # Plain python success must NOT complete subgoal
    await hb._learn(
        {"goal_id": goal_id, "action_type": "experiment", "complete_subgoal": True, "new_facts": [], "content": "ok"},
        {"type": "experiment", "result": {"success": True}},
    )
    assert stack.goals[goal_id].status.value == "active"

    # Verified input-bound scientific certificate + complete_subgoal=True DOES complete it
    lean_src = "theorem t_ok : 2 + 2 = 4 := by decide"
    code_hash = hashlib.sha256(lean_src.encode("utf-8")).hexdigest()
    req_input = json.dumps({"theorem_name": "t_ok", "lean_code": lean_src})
    cert_json = json.dumps({
        "problem": "Formal Theorem Verification (Lean 4)",
        "theorem_name": "t_ok",
        "proven": True,
        "status": "PROVEN",
        "verified_by_lean_kernel": True,
        "uses_sorry": False,
        "introduces_axioms": False,
        "vacuous_redefinition": False,
        "named_declaration_verified": True,
        "return_code": 0,
        "success": True,
        "code_hash": code_hash,
    })

    class FakeAtlasTools:
        async def run_scientific_tool(self, tool_name, tool_input, domain):
            return cert_json

    hb._atlas_tools = FakeAtlasTools()
    hb.config["allowed_scientific_tools"] = ["lean4_prove_certificate"]

    res1 = await hb._act_run_scientific_tool({
        "tool_name": "lean4_prove_certificate",
        "domain": "mathematics",
        "tool_input": req_input,
    })
    assert res1["success"] is True
    assert not res1["assessment"].get("duplicate_certificate")

    await hb._learn(
        {"goal_id": goal_id, "action_type": "run_scientific_tool", "complete_subgoal": True, "new_facts": [], "content": "proved"},
        res1,
    )
    assert stack.goals[goal_id].status.value == "completed"

    # Second identical submission must be tagged as duplicate_certificate
    res2 = await hb._act_run_scientific_tool({
        "tool_name": "lean4_prove_certificate",
        "domain": "mathematics",
        "tool_input": req_input,
    })
    assert res2["assessment"].get("duplicate_certificate") is True
    assert res2["assessment"].get("duplicate_of") == res1["experiment_id"]


@pytest.mark.asyncio
async def test_sota_host_verifier_rejects_bad_and_publishes_good_to_frontier_board(harness, tmp_path, monkeypatch):
    from core.sota_seeds.shannon_c7_sota import (
        POLAK_SCHRIJVER_367,
        POLAK_SCHRIJVER_367_FLAT,
        SHANNON_C7_SOTA_BASELINES,
        YU_GAO_PAIRS,
        YU_GAO_PH,
        YU_GAO_PV,
        YU_GAO_X,
    )

    hb = harness.heartbeat
    monkeypatch.setattr(provenance, "_provenance", ProvenanceManager(tmp_path / "experiments"))
    board = FrontierBoard(tmp_path / "frontier_board.json", sota_baselines=SHANNON_C7_SOTA_BASELINES)
    hb._frontier_board = board
    hb.config["cell_id"] = "sota-test"
    await start(harness)

    # 1. Invalid candidate (adjacent pair added) written to frontier_candidate.json MUST be rejected
    bad_verts = list(POLAK_SCHRIJVER_367_FLAT[:10]) + [POLAK_SCHRIJVER_367_FLAT[0] + 1]
    bad_code = (
        "import json\n"
        f"verts = {bad_verts!r}\n"
        "with open('frontier_candidate.json', 'w') as f:\n"
        "    json.dump({'candidate_type': 'c7_independent_set', 'dim': 5, 'vertices': verts}, f)\n"
        "print('WROTE_BAD')\n"
    )
    res_bad = await hb._act_experiment({"hypothesis": "Negative control candidate", "code": bad_code})
    assert res_bad["result"]["success"] is True
    assert res_bad["result"]["frontier_verification"][0]["valid"] is False
    assert "C_7^5:lower_bound" not in board.snapshot()["verified_records"]

    # 2. Valid Polak-Schrijver 367 + Yu Gao gadget written to frontier_candidate.json MUST verify & publish
    good_code = (
        "import json\n"
        f"I = {list(POLAK_SCHRIJVER_367)!r}\n"
        f"pairs = {list(YU_GAO_PAIRS)!r}\n"
        f"PH = {list(YU_GAO_PH)!r}\n"
        f"PV = {list(YU_GAO_PV)!r}\n"
        f"X = {list(YU_GAO_X)!r}\n"
        "with open('frontier_candidate.json', 'w') as f:\n"
        "    json.dump([{'candidate_type': 'c7_independent_set', 'dim': 5, 'vertices': I}, "
        "{'candidate_type': 'yu_gao_gadget', 'dim': 5, 'I': I, 'pairs': pairs, 'PH': PH, 'PV': PV, 'X': X}], f)\n"
        "with open('frontier_dead_end.json', 'w') as f:\n"
        "    json.dump({'family': 'test_family', 'reason': 'documented ceiling'}, f)\n"
        "print('WROTE_GOOD')\n"
    )
    res_good = await hb._act_experiment({"hypothesis": "Verify SOTA seed", "code": good_code})
    assert res_good["result"]["success"] is True
    fv = res_good["result"]["frontier_verification"]
    assert all(item["valid"] is True and item["accepted"] is True for item in fv)
    snap = board.snapshot()
    assert snap["verified_records"]["C_7^5:lower_bound"]["value"] == 367
    assert snap["verified_records"]["C_7^5:lower_bound"]["sota_status"] == "SOTA_MATCH"
    assert snap["verified_records"]["capacity_rate:lower_bound"]["sota_status"] == "SOTA_MATCH"
    assert any(de["family"] == "test_family" for de in snap["dead_ends"])


def test_pass05_sota_seeds_10d_verifier_and_multiworker_executor():
    from core.sota_seeds.shannon_c7_sota import (
        AMY_I10_367,
        AMY_I10_PAIRS,
        AMY_O322_M40,
        AMY_O322_X,
        POLAK_SCHRIJVER_367,
        YU_GAO_PAIRS,
        YU_GAO_PH,
        YU_GAO_PV,
        build_yu_gao_i12,
        c7_close,
        verify_c7_independent_set,
        verify_yu_gao_gadget,
    )

    g = verify_yu_gao_gadget(
        POLAK_SCHRIJVER_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, AMY_O322_X, dim=5, max_k=40
    )
    assert g["valid"] is True
    assert g["params"] == {"a": 367, "t": 8, "s": 367, "o": 322, "h": 26, "v": 19}
    assert g["best_M"] == str(AMY_O322_M40)
    assert g["beats_yu_gao_2026"] is True

    v10 = verify_c7_independent_set(AMY_I10_367, 5)
    assert v10["valid"] is True
    assert v10["size"] == 367
    assert v10["conflicts"] == 0
    assert len(AMY_I10_PAIRS) == 10
    assert len({r for r, _ in AMY_I10_PAIRS}) == 10
    i10_set = set(AMY_I10_367)
    for r, q in AMY_I10_PAIRS:
        assert r in i10_set and q not in i10_set
        nbrs = [w for w in AMY_I10_367 if c7_close(q, w)]
        assert nbrs == [r]

    i12 = build_yu_gao_i12(POLAK_SCHRIJVER_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, AMY_O322_X)
    assert len(i12) == 134753
    # Fast dim=10 (>2000 vertices) positive & single-conflict negative control
    subset = i12[:2500]
    ok10 = verify_c7_independent_set(subset, 10)
    assert ok10["valid"] is True and ok10["conflicts"] == 0
    v_bad = list(subset[0])
    v_bad[9] = (v_bad[9] + 1) % 7
    bad10 = verify_c7_independent_set(subset + [tuple(v_bad)], 10)
    assert bad10["valid"] is False and bad10["conflicts"] == 1

    ex = SandboxExecutor({"max_execution_time": 120, "max_cpu_workers": 3})
    assert ex.max_cpu_workers == 3


@pytest.mark.asyncio
async def test_pass07_max_think_reflection_and_tool_schema_discovery(harness, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from cognition.reflection import ReflectionModule

    hb = harness.heartbeat
    hb.config["inject_scientific_tool_schemas"] = True
    hb.config["allowed_actions"] = ["run_scientific_tool", "experiment", "think_more"]
    hb.config.pop("allowed_scientific_tools", None)

    class FakeCatalogAtlas:
        async def describe_tools(self):
            return [
                {"name": "h2_rhf_certificate", "domain": "chemistry", "input_format": "{\"distance_angstrom\":\"0.74\"}", "description": "RHF H2 cert"},
                {"name": "pyscf_hf_energy", "domain": "chemistry", "input_format": "O 0 0 0; H 0 0 0.96", "description": "PySCF HF"},
                {"name": "service_foo", "domain": "physics", "input_format": "str", "description": "Service stub"},
                {"name": "evidence_corroborate_bar", "domain": "physics", "input_format": "str", "description": "Corroborate stub"},
                {"name": "gnome_materials", "domain": "materials", "input_format": "str", "description": "Weak tool"},
                {"name": "bsd_elliptic_certificate", "domain": "mathematics", "input_format": "str", "description": "Legacy unverified"},
            ]

    hb._atlas_tools = FakeCatalogAtlas()
    schemas = await hb._get_scientific_tool_schemas()
    names = [s["name"] for s in schemas]
    assert names == ["h2_rhf_certificate", "pyscf_hf_energy"]

    prompt = hb.reasoning._build_reasoning_prompt(
        {"content": "Explore molecules", "source": "curiosity", "type": "explore"},
        {"current_goal": "Test", "scientific_tool_schemas": schemas},
        None,
    )
    sys_msg = prompt[0]["content"]
    assert "## Scientific Tool Schemas (exact domain & input_format)" in sys_msg
    assert 'h2_rhf_certificate (domain="chemistry")' in sys_msg
    assert 'pyscf_hf_energy (domain="chemistry")' in sys_msg

    # Verify ReflectionModule accepts think="max" and rejects numeric values
    mem_ep = SimpleNamespace(get_recent=AsyncMock(return_value=[{"event_type": "cognitive_cycle", "content": "x", "metadata": {}}]))
    mem_sem = SimpleNamespace(add_claim=AsyncMock())
    refl = ReflectionModule(mem_ep, mem_sem)
    calls = []

    async def fake_chat(**kwargs):
        calls.append(kwargs)
        return {"done": True, "done_reason": "stop", "message": {"content": json.dumps({
            "diagnosis": "ok", "insights": [], "new_subgoals": [], "knowledge_gaps": []
        })}}

    refl.reasoning_engine = SimpleNamespace(
        config={"reflection": {"max_tokens": 4096, "think": "max"}},
        client=SimpleNamespace(chat=fake_chat),
        reasoner_model="deepseek-v4.1-flash:1214",
        reasoner_ctx=1048576,
        reasoner_think="max",
    )
    await refl.reflect(SimpleNamespace(prune_low_confidence=AsyncMock()), SimpleNamespace(mission_id=None, goals={}, push_subgoal=AsyncMock()))
    assert len(calls) == 1 and calls[0]["think"] == "max"

    refl.reasoning_engine.config["reflection"]["think"] = 123
    bad = await refl.reflect(SimpleNamespace(prune_low_confidence=AsyncMock()), SimpleNamespace(mission_id=None, goals={}, push_subgoal=AsyncMock()))
    assert bad is None
    assert len(calls) == 1
