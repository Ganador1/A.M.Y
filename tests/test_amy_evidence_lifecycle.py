"""Full native lifecycle with an explicitly synthetic HTTP response for CI."""
import json

import httpx

from amy import AMY, load_config
from core.execution_evidence import verify_run
from core import ollama_client


async def test_native_start_seals_real_phases_and_stops_once(tmp_path, monkeypatch):
    from core import model_broker
    monkeypatch.setattr(model_broker, '_GLOBAL_GATE', None)
    config = load_config()
    config["mission"]["goal"] = "Hermetic lifecycle test; no scientific result"
    config["heartbeat"].update(max_cycles=2, base_interval_seconds=0,
                               focused_interval_seconds=0, idle_interval_seconds=0,
                               max_cycles_before_reflection=100, allowed_actions=["think_more"])
    config["memory"].update(mission_memory_root=str(tmp_path / "memory"), mission_namespace="test")
    config["skills"]["library_path"] = str(tmp_path / "skills")
    config["communication"]["report_path"] = str(tmp_path / "reports")
    config["evidence"] = {"root": str(tmp_path / "evidence"), "enabled": True}
    monkeypatch.setattr(ollama_client, "_load_env", lambda: None)
    monkeypatch.setattr(ollama_client, "get_ollama_cloud_api_keys", lambda: ["TEST-KEY"])
    mind = AMY(config)
    raw = {"message": {"content": json.dumps({"action_type": "think_more", "content": "CI fixture",
                                              "observation": "synthetic response", "new_facts": []})},
           "done": True, "done_reason": "stop"}
    calls = []

    def handler(request):
        calls.append(request.content)
        return httpx.Response(200, json=raw, request=request)

    mind.reasoning.client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    await mind.start()
    assert len(calls) == 2
    assert verify_run(mind.evidence_path)["integrity_verified"]
    events = await mind.episodic_memory.get_recent(n=100)
    assert sum(e["event_type"] == "shutdown_consolidation" for e in events) == 1
    await mind.stop()
    assert events == await mind.episodic_memory.get_recent(n=100)
    assert not mind.running
