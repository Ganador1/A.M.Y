import pytest

from cognition.math_discovery import CampaignProvenance, CampaignStore


def _provenance(tmp_path):
    store = CampaignStore.create(
        tmp_path,
        "prov-001",
        problem="Audit this campaign.",
        protocol={"max_concurrency": 3},
    )
    return store, CampaignProvenance(store)


def test_llm_call_retains_full_hashed_artifacts_without_claiming_truth(tmp_path):
    store, provenance = _provenance(tmp_path)
    event = provenance.record_llm_call(
        job_id="job-1",
        agent_id="explorer-1",
        role="explorer",
        phase="exploration",
        model="deepseek-v4-flash:0731-cloud",
        model_digest="d" * 64,
        parameters={"think": False, "num_ctx": 32768},
        system_prompt="system instructions",
        user_prompt="problem statement",
        raw_response='{"verdict":"unknown"}',
        normalized_response='{"verdict":"unknown"}',
        usage={"eval_count": 12},
        latency_seconds=1.25,
        attempt=1,
    )

    assert len(event["payload"]["artifacts"]) == 4
    result = provenance.verify()
    assert result["integrity_verified"] is True
    assert result["artifact_count"] == 4
    assert result["truth_verified"] is False
    assert store.event_log.verify()["truth_verified"] is False


def test_modified_artifact_breaks_campaign_verification(tmp_path):
    store, provenance = _provenance(tmp_path)
    event = provenance.record_tool_call(
        job_id="job-tool",
        agent_id="falsifier-1",
        tool_name="python_exact",
        command="python check.py",
        stdin=b"input",
        stdout=b"counterexample=40",
        stderr=b"",
        exit_code=0,
        duration_seconds=0.2,
    )
    artifact = event["payload"]["artifacts"][1]
    (store.path / artifact["path"]).write_bytes(b"counterexample=41")

    result = provenance.verify()
    assert result["integrity_verified"] is False
    assert any("hash mismatch" in error for error in result["artifact_errors"])


def test_reordered_events_break_previous_hash_and_sequence(tmp_path):
    store, provenance = _provenance(tmp_path)
    for index in range(2):
        provenance.record_tool_call(
            job_id=f"job-{index}",
            agent_id="worker-1",
            tool_name="exact",
            command=f"check {index}",
            stdin=b"",
            stdout=str(index).encode(),
            stderr=b"",
            exit_code=0,
            duration_seconds=0.1,
        )
    lines = store.event_log.path.read_text(encoding="utf-8").splitlines()
    store.event_log.path.write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")

    result = provenance.verify()
    assert result["integrity_verified"] is False
    assert result["event_chain"]["errors"]


def test_partial_jsonl_record_fails_closed(tmp_path):
    store, provenance = _provenance(tmp_path)
    store.event_log.path.write_text('{"sequence":1', encoding="utf-8")

    result = provenance.verify()
    assert result["integrity_verified"] is False
    assert "unreadable chain" in result["event_chain"]["errors"][0]


def test_modified_problem_breaks_static_campaign_manifest(tmp_path):
    store, provenance = _provenance(tmp_path)
    (store.path / "problem.md").write_text("A different problem", encoding="utf-8")

    result = provenance.verify()
    assert result["integrity_verified"] is False
    assert "problem hash mismatch" in result["manifest"]["errors"]


@pytest.mark.parametrize('filename', ['events.jsonl', 'ledger.jsonl'])
def test_opening_existing_campaign_never_recreates_a_missing_log(tmp_path, filename):
    store, _ = _provenance(tmp_path)
    path = store.path / filename
    path.unlink()
    with pytest.raises(FileNotFoundError, match='missing campaign log'):
        CampaignStore(tmp_path, store.campaign_id)
    assert not path.exists()
