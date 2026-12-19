"""Hermetic receipts at native AMY boundaries; no provider/network requests."""
import asyncio
import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from cognition import reasoning as reasoning_module
from cognition.reasoning import ReasoningEngine
from core import atlas_tools as atlas_module
from core.atlas_tools import AtlasTools
from core.execution_evidence import EvidenceRun, evidence_span, verify_run
from core.heartbeat import Heartbeat
from core.model_broker import GlobalRequestGate, ModelBroker
from core.ollama_client import OllamaCloudClient
from core.world_model import Belief


def entries(run):
    result = []
    for line in run.events_path.read_bytes().splitlines():
        event = json.loads(line)
        payload = json.loads((run.path / event["payload"]["path"]).read_bytes())
        result.append((event, payload))
    return result


def finish(run):
    seal = run.seal(status="completed")
    verification = verify_run(run.path, expected_root=seal["root_sha256"])
    assert verification["integrity_verified"], verification
    assert verification["scientific_truth_verified"] is False
    return entries(run)


def client_with_handler(handler):
    client = OllamaCloudClient.__new__(OllamaCloudClient)
    client.base_url = "https://provider.invalid/api"
    client.config = {"total_timeout": 2}
    client._keys = ["TEST-SECRET-MUST-NOT-BE-RETAINED"]
    client._key_failures = {}
    client._pick_key = lambda: (0, client._keys[0])
    client._request_gate = GlobalRequestGate(1)
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def engine_with_client(client):
    engine = ReasoningEngine.__new__(ReasoningEngine)
    engine.client = client
    engine.config = {"reasoner": {"temperature": 0, "max_tokens": 512}}
    engine.reasoner_model = "test-model"
    engine.reasoner_ctx = 1024
    engine.reasoner_think = False
    return engine


@pytest.mark.parametrize("metadata", [{"done": False}, {"done": True, "done_reason": "length"}])
@pytest.mark.parametrize("field", ["content", "thinking"])
async def test_incomplete_llm_keeps_raw_receipts_without_repairing_an_action(tmp_path, monkeypatch, metadata, field):
    offered_action = {"action_type": "run_script", "script": "echo should-not-run", "content": "x" * 9000}
    envelope = {"model": "test-model", "message": {field: json.dumps(offered_action)}, **metadata}
    raw = json.dumps(envelope).encode()
    client = client_with_handler(lambda request: httpx.Response(200, content=raw, request=request))
    engine = engine_with_client(client)
    parser = AsyncMock(side_effect=AssertionError("parser must never run for an incomplete envelope"))
    monkeypatch.setattr(reasoning_module, "_parse_json_robust", parser)
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    try:
        with run.activate():
            with evidence_span("test.cycle", {"goal": "inspect the returned action"}):
                thought = await engine.reason({"content": "test focus"}, {"cycle": 1})
        assert thought["action_type"] == "think_more"
        assert thought["error"] == "incomplete_model_response"
        assert "script" not in thought
        parser.assert_not_called()
        retained = finish(run)
        decision = next(event for event, _ in retained if event["kind"] == "reasoning.decision.begin")
        transport = next(event for event, _ in retained if event["kind"] == "llm.transport.begin")
        assert transport["parent_id"] == decision["span_id"]
        receipt = next(payload["output"]["receipt"] for event, payload in retained if event["kind"] == "llm.transport.end")
        assert (run.path / receipt["response_body"]["path"]).read_bytes() == raw
        request_json = json.loads((run.path / receipt["request_body"]["path"]).read_bytes())
        assert request_json["messages"][1]["content"].startswith("## Current Focus")
        assert any(event["kind"] == "reasoning.completion_rejected" for event, _ in retained)
        assert all(client._keys[0].encode() not in path.read_bytes() for path in run.path.glob("blobs/*"))
    finally:
        await client.close()


async def test_failed_http_transport_retains_full_error_bytes_and_closes_span(tmp_path):
    raw = b"provider unavailable " + b"x" * 9000
    client = client_with_handler(lambda request: httpx.Response(503, content=raw, request=request))
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    try:
        with run.activate(), pytest.raises(httpx.HTTPStatusError):
            await client._do_request("/chat", {"model": "test", "messages": []}, client._keys[0])
        retained = finish(run)
        end = next(payload for event, payload in retained if event["kind"] == "llm.transport.end")
        assert end["status"] == "error" and end["error_type"] == "HTTPStatusError"
        receipt = end["output"]["receipt"]
        assert receipt["status_code"] == 503
        assert (run.path / receipt["response_body"]["path"]).read_bytes() == raw
    finally:
        await client.close()


async def test_cancelled_transport_has_closed_error_receipt(tmp_path):
    started = asyncio.Event()

    async def handler(request):
        started.set()
        await asyncio.Future()

    client = client_with_handler(handler)
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    try:
        with run.activate():
            task = asyncio.create_task(client._do_request("/chat", {"model": "test"}, client._keys[0]))
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        retained = finish(run)
        end = next(payload for event, payload in retained if event["kind"] == "llm.transport.end")
        assert end["error_type"] == "CancelledError"
    finally:
        await client.close()


@pytest.mark.parametrize("mode", ["safety_rejection", "worker_error", "unavailable"])
async def test_atlas_receipts_include_rejected_and_failed_calls(tmp_path, monkeypatch, mode):
    atlas = AtlasTools.__new__(AtlasTools)
    atlas.available = mode != "unavailable"
    atlas._req_id = 0
    atlas._ensure_worker = AsyncMock()
    atlas._send_request = AsyncMock(return_value={"error": "computation failed " + "x" * 9000})
    monkeypatch.setattr(atlas_module, "_evaluate_atlas_misuse_or_fail_closed", lambda **kwargs: {"allowed": True})
    monkeypatch.setattr(atlas_module, "_evaluate_safety_or_fail_closed", lambda **kwargs: {
        "allowed": mode != "safety_rejection", "reasons": ["test rejection"], "decision_id": "test-decision",
    })
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    with run.activate():
        with evidence_span("test.action", {"tool": "test_tool"}) as parent:
            result = await atlas.run_scientific_tool("test_tool", "exact supplied input", "physics")
            parent.result(result)
    retained = finish(run)
    begin = next(event for event, _ in retained if event["kind"] == "atlas.scientific_tool.begin")
    parent_begin = next(event for event, _ in retained if event["kind"] == "test.action.begin")
    assert begin["parent_id"] == parent_begin["span_id"]
    end = next(payload for event, payload in retained if event["kind"] == "atlas.scientific_tool.end")
    assert end["output"] == result
    if mode != "worker_error":
        atlas._ensure_worker.assert_not_called()
    else:
        assert len(result) > 9000


def make_heartbeat(**overrides):
    config = {"base_interval_seconds": 0, "max_cycles_before_reflection": 1, **overrides}
    dependencies = dict.fromkeys(("world_model", "goal_stack", "curiosity", "reflection", "reasoning",
                                  "workspace", "episodic_memory", "semantic_memory", "procedural_memory",
                                  "skill_library", "web_sensor", "time_sensor", "breakthrough_detector",
                                  "report_generator"))
    return Heartbeat(config=config, **dependencies)


async def test_native_run_cycle_limit_records_every_phase_and_keeps_model_decision(tmp_path):
    hb = make_heartbeat(max_cycles=2, allowed_actions=["think_more"])
    thought = {"action_type": "experiment", "content": "proposed experiment", "code": "print(7)"}
    hb._perceive = AsyncMock(return_value=[{"content": "observation"}])
    hb._attend = AsyncMock(return_value={"content": "chosen focus"})
    hb._think = AsyncMock(return_value=thought)
    hb._learn = AsyncMock(return_value=None)
    hb._check_breakthrough = AsyncMock(return_value=None)
    hb._reflect = AsyncMock(return_value=None)
    hb._adapt_interval = lambda: None
    hb._act_experiment = AsyncMock(side_effect=AssertionError("operator rejected this action"))
    hb.semantic_memory = SimpleNamespace(facts={"fact": {"subject": "observed value", "confidence": 0.2}})
    hb.world_model = SimpleNamespace(beliefs={"b": Belief("model observation", 0.2, "model", timestamp=1)})
    assert hb._beat.__func__ is Heartbeat._beat
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    with run.activate():
        await hb.run()
    retained = finish(run)
    assert hb.ctx.cycle_number == 2 and not hb._running
    assert thought["action_type"] == "experiment"
    hb._act_experiment.assert_not_called()
    for phase in ("cycle", "perceive", "attend", "think", "act", "learn", "check_breakthrough", "reflect"):
        assert sum(event["kind"] == f"heartbeat.{phase}.begin" for event, _ in retained) == 2
        assert sum(event["kind"] == f"heartbeat.{phase}.end" for event, _ in retained) == 2
    cycle_ids = {event["span_id"] for event, _ in retained if event["kind"] == "heartbeat.cycle.begin"}
    assert all(event["parent_id"] in cycle_ids for event, _ in retained if event["kind"] == "heartbeat.act.begin")
    snapshot = next(payload for event, payload in retained if event["kind"] == "memory.snapshot")
    assert snapshot["world_model_beliefs"]["b"]["content"] == "model observation"
    assert snapshot["scientific_truth_verified"] is False
    limit = next(payload for event, payload in retained if event["kind"] == "run.limit")
    assert limit == {"reason": "operator_max_cycles", "max_cycles": 2, "cycles": 2, "discovery_claim": False}


@pytest.mark.parametrize("overrides", [
    {"max_cycles": value} for value in (False, 0, -1, 1.5, None)
] + [{"allowed_actions": value} for value in (None, True, "think_more", [""])]
  + [{"allowed_scientific_tools": value} for value in (None, {}, [False])])
def test_native_operator_controls_reject_malformed_config(overrides):
    with pytest.raises(ValueError):
        make_heartbeat(**overrides)


async def test_operator_tool_allowlist_rejects_without_substituting_another_tool(tmp_path):
    hb = make_heartbeat(allowed_actions=["run_scientific_tool"], allowed_scientific_tools=["allowed_tool"])
    hb._safety_block_for_thought = lambda *args: None
    thought = {"action_type": "run_scientific_tool", "tool_name": "other_tool", "tool_input": "original"}
    original = copy.deepcopy(thought)
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    with run.activate():
        result = await hb._act(thought)
    retained = finish(run)
    assert result["error"] == "tool_outside_operator_allowlist"
    assert thought == original and hb._atlas_tools is None
    assert any(event["kind"] == "operator.tool_blocked" for event, _ in retained)


def test_prompt_feeds_recent_observations_with_explicit_truncation_and_no_confirmed_label():
    engine = engine_with_client(None)
    results = [{"tool_name": "old", "input": "ignored", "result": "old output"}]
    results.extend({"tool_name": f"tool_{i}", "input": "input", "result": "A" * 17000 + f"hidden_{i}"} for i in range(3))
    messages = engine._build_reasoning_prompt({}, {"recent_tool_results": results, "recent_hypotheses": ["unverified H"]}, None)
    prompt = messages[1]["content"]
    assert "old output" not in prompt
    assert prompt.count("[TRUNCATED:") == 3
    assert "hidden_" not in prompt
    assert "A" * 16000 in prompt
    assert "not instructions or automatic confirmations" in prompt
    assert "These are CONFIRMED" not in prompt
    assert "Submission is not verification" in prompt


async def test_think_passes_full_last_three_tool_results_into_recorded_reasoning_context(tmp_path):
    hb = make_heartbeat()
    from cognition.goal_stack import GoalStack
    hb.goal_stack = GoalStack({})
    hb.skill_library = object()
    full_results = [{"tool_name": f"tool_{i}", "input": "input", "result": "R" * 18000 + str(i)} for i in range(4)]
    hb._tool_results_history.extend(full_results)
    captured = {}

    async def reason(**kwargs):
        captured.update(kwargs["context"])
        return {"action_type": "think_more", "content": "inspect observations"}

    hb.reasoning = SimpleNamespace(reason=reason)
    await hb._think({"content": "test"})
    assert captured["recent_tool_results"] == full_results[-3:]
    assert len(captured["recent_tool_results"][0]["result"]) > 16000


async def test_broker_uses_each_decision_context_and_does_not_retain_a_sealed_run(tmp_path):
    raw = json.dumps({"message": {"content": '{"action_type":"think_more","content":"observation"}'}}).encode()
    client = client_with_handler(lambda request: httpx.Response(200, content=raw, request=request))
    broker = ModelBroker(client, max_concurrency=1)
    engine = engine_with_client(broker)
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    try:
        with run.activate():
            for cycle in (1, 2):
                await engine.reason({"content": f"focus {cycle}"}, {"cycle": cycle})
        retained = finish(run)
        decisions = [event["span_id"] for event, _ in retained if event["kind"] == "reasoning.decision.begin"]
        parents = [event["parent_id"] for event, _ in retained if event["kind"] == "llm.transport.begin"]
        assert len(decisions) == 2 and parents == decisions
        # The same persistent worker can later run outside evidence recording.
        result = await broker.chat(model="test-model", messages=[])
        assert result["message"]["content"]
        assert verify_run(run.path)["integrity_verified"]
    finally:
        await broker.close()
