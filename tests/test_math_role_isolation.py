import json

import pytest

from cognition.math_discovery import CampaignStore, ResearchJob, ResearchRole
from cognition.math_discovery.output_schemas import WorkerOutputError
from cognition.math_discovery.prompts import build_worker_prompt
from cognition.math_discovery.worker import MathematicalWorker


def _store(tmp_path):
    return CampaignStore.create(
        tmp_path,
        "role-isolation",
        problem="Prove or refute P.",
        protocol={"max_concurrency": 3},
    )


def _job(role, *, allowed=(), dependencies=()):
    return ResearchJob(
        job_id=f"job_{role.value}",
        agent_id=f"agent_{role.value}",
        objective="Perform the assigned independent check.",
        role=role,
        phase="test",
        model="deepseek-v4-flash:0731-cloud",
        allowed_artifact_hashes=allowed,
        dependencies=dependencies,
    )


def test_blind_roles_cannot_receive_explicit_or_dependency_artifacts(tmp_path):
    store = _store(tmp_path)
    secret = b"SECRET PRIOR PROOF: use lemma X"
    artifact = store.artifacts.write("secret.txt", secret, "text/plain")
    digest = artifact["sha256"]

    for role in (ResearchRole.EXPLORER, ResearchRole.INDEPENDENT_REDERIVER):
        _system, user, permitted = build_worker_prompt(
            store,
            _job(role, allowed=(digest,), dependencies=("job_prior",)),
            dependency_artifact_hashes=(digest,),
        )
        assert permitted == ()
        assert "SECRET PRIOR PROOF" not in user
        assert digest not in user


def test_prompt_requires_empty_array_when_there_are_no_gaps(tmp_path):
    store = _store(tmp_path)
    system, _user, _permitted = build_worker_prompt(
        store,
        _job(ResearchRole.INDEPENDENT_REDERIVER),
    )

    assert "emit [] instead" in system
    assert "actual unresolved gap only" in system


def test_synthesizer_receives_only_authorized_hashes(tmp_path):
    store = _store(tmp_path)
    allowed = store.artifacts.write("allowed.txt", b"ALLOWED", "text/plain")
    dependency = store.artifacts.write("dependency.txt", b"DEPENDENCY", "text/plain")
    hidden = store.artifacts.write("hidden.txt", b"HIDDEN", "text/plain")

    _system, user, permitted = build_worker_prompt(
        store,
        _job(ResearchRole.SYNTHESIZER, allowed=(allowed["sha256"],)),
        dependency_artifact_hashes=(dependency["sha256"],),
    )

    assert permitted == (allowed["sha256"], dependency["sha256"])
    assert "ALLOWED" in user
    assert "DEPENDENCY" in user
    assert "HIDDEN" not in user
    assert hidden["sha256"] not in user


class _ResponseBroker:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class _SequenceBroker:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return next(self.responses)


@pytest.mark.asyncio
async def test_worker_retains_complete_provider_envelope(tmp_path):
    store = _store(tmp_path)
    envelope = {
        "model": "deepseek-v4-flash:0731-cloud",
        "created_at": "now",
        "message": {
            "role": "assistant",
            "content": json.dumps(
                {
                    "verdict": "inconclusive",
                    "summary": "No proof yet.",
                    "candidate_claim": None,
                    "proof_outline": None,
                    "counterexample": None,
                    "assumptions": [],
                    "lemmas": [],
                    "gaps": ["central lemma"],
                    "tests": [],
                    "refutes_branch": False,
                }
            ),
        },
        "eval_count": 17,
        "provider_field": {"retained": True},
    }
    worker = MathematicalWorker(store, _ResponseBroker(envelope))

    result = await worker.run(_job(ResearchRole.EXPLORER), attempt=1)

    event = store.event_log.records()[0]
    raw_record = next(
        item for item in event["payload"]["artifacts"]
        if item["name"].endswith("raw-response.txt")
    )
    retained = json.loads((store.path / raw_record["path"]).read_text())
    assert retained == envelope
    assert result.parsed["candidate_claim"] is None


@pytest.mark.asyncio
async def test_worker_records_invalid_response_before_raising(tmp_path):
    store = _store(tmp_path)
    worker = MathematicalWorker(
        store,
        _ResponseBroker({"message": {"content": "not JSON"}}),
    )

    with pytest.raises(WorkerOutputError, match="no valid JSON"):
        await worker.run(_job(ResearchRole.EXPLORER), attempt=1)

    event = store.event_log.records()[0]
    assert event["event_type"] == "llm_call"
    assert len(event["payload"]["artifacts"]) == 3
    assert all(
        not artifact["name"].endswith("normalized-response.json")
        for artifact in event["payload"]["artifacts"]
    )


@pytest.mark.asyncio
async def test_worker_capsules_exhausted_thinking_without_repeating_reasoning(tmp_path):
    store = _store(tmp_path)
    capsule = {
        "verdict": "supported",
        "summary": "The retained draft contains a complete proof.",
        "candidate_claim": "P",
        "proof_outline": "Lemma A proves P.",
        "counterexample": None,
        "assumptions": [],
        "lemmas": ["Lemma A"],
        "gaps": [],
        "tests": ["small case"],
        "refutes_branch": False,
    }
    broker = _SequenceBroker(
        [
            {
                "done_reason": "length",
                "eval_count": 16384,
                "message": {
                    "content": "",
                    "thinking": "A long retained proof draft with Lemma A.",
                },
            },
            {
                "done_reason": "stop",
                "eval_count": 200,
                "message": {"content": json.dumps(capsule)},
            },
        ]
    )
    job = ResearchJob(
        job_id="job_capsule",
        agent_id="agent_capsule",
        objective="Prove P.",
        role=ResearchRole.EXPLORER,
        phase="test",
        model="deepseek-v4-flash:0731-cloud",
        output_mode="reason_then_capsule",
        capsule_max_tokens=2048,
    )

    result = await MathematicalWorker(store, broker).run(job, attempt=1)

    assert result.parsed["candidate_claim"] == "P"
    assert len(broker.calls) == 2
    assert broker.calls[0]["think"] is True
    assert broker.calls[1]["think"] is False
    assert broker.calls[1]["max_tokens"] == 2048
    assert "format_schema" in broker.calls[1]
    events = store.event_log.records()
    assert [event["event_type"] for event in events] == ["llm_call", "llm_call"]
    assert events[0]["payload"]["parameters"]["output_mode"] == "reason_then_capsule"
    assert events[1]["payload"]["parameters"]["stage"] == "reasoning_capsule"
    assert events[1]["payload"]["parameters"]["source_event_hash"] == events[0]["event_hash"]


@pytest.mark.asyncio
async def test_worker_preserves_reasoning_parameters_on_retry(tmp_path):
    store = _store(tmp_path)
    broker = _ResponseBroker(
        {
            "message": {
                "content": json.dumps(
                    {
                        "verdict": "inconclusive",
                        "summary": "Recovered JSON.",
                        "candidate_claim": None,
                        "proof_outline": None,
                        "counterexample": None,
                        "assumptions": [],
                        "lemmas": [],
                        "gaps": [],
                        "tests": [],
                        "refutes_branch": False,
                    }
                )
            }
        }
    )
    worker = MathematicalWorker(store, broker)

    await worker.run(_job(ResearchRole.EXPLORER), attempt=2)

    assert broker.calls[0]["think"] is True
    assert broker.calls[0]["temperature"] == 0.7
    assert broker.calls[0]["num_ctx"] == 1_000_000
    assert broker.calls[0]["max_tokens"] == 16384
    event = store.event_log.records()[0]
    assert (
        event["payload"]["parameters"]["attempt_policy"]
        == "preserve_reasoning_parameters"
    )


def _refutation_response():
    return {
        "verdict": "refuted",
        "summary": "A concrete counterexample exists.",
        "candidate_claim": "P",
        "proof_outline": None,
        "counterexample": 2,
        "assumptions": [],
        "lemmas": [],
        "gaps": [],
        "tests": ["P(2) is false"],
        "refutes_branch": True,
    }


@pytest.mark.asyncio
async def test_worker_separates_refuted_verdict_from_branch_authority(tmp_path):
    store = _store(tmp_path)
    requested = _refutation_response()
    envelope = {"message": {"content": json.dumps(requested)}}

    explorer = await MathematicalWorker(
        store,
        _ResponseBroker(envelope),
    ).run(_job(ResearchRole.EXPLORER), attempt=1)

    assert explorer.parsed["verdict"] == "refuted"
    assert explorer.parsed["refutes_branch"] is False
    raw_artifact = next(
        item
        for item in store.event_log.records()[0]["payload"]["artifacts"]
        if item["name"].endswith("raw-response.txt")
    )
    raw = json.loads((store.path / raw_artifact["path"]).read_text())
    assert json.loads(raw["message"]["content"])["refutes_branch"] is True


@pytest.mark.asyncio
async def test_authorized_falsifier_retains_branch_refutation(tmp_path):
    store = _store(tmp_path)
    result = await MathematicalWorker(
        store,
        _ResponseBroker(
            {"message": {"content": json.dumps(_refutation_response())}}
        ),
    ).run(_job(ResearchRole.FALSIFIER), attempt=1)

    assert result.parsed["refutes_branch"] is True
