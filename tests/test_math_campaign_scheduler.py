import asyncio
import json

import pytest

from cognition.math_discovery import (
    CampaignScheduler,
    CampaignStore,
    JobResult,
    JobStatus,
    ResearchJob,
    ResearchRole,
)


def _store(tmp_path, campaign_id="scheduler-test"):
    return CampaignStore.create(
        tmp_path,
        campaign_id,
        problem="Prove or refute P.",
        protocol={"max_concurrency": 3},
    )


def _job(
    name,
    *,
    role=ResearchRole.EXPLORER,
    dependencies=(),
    branch="main",
    max_attempts=2,
):
    return ResearchJob(
        job_id=f"job_{name}",
        agent_id=f"agent_{name}",
        objective=f"Atomic objective {name}",
        role=role,
        phase="test",
        model="deepseek-v4-flash:0731-cloud",
        dependencies=dependencies,
        branch_id=branch,
        max_attempts=max_attempts,
    )


class _FakeWorker:
    def __init__(self, store, *, failures=None, refuters=None, delay=0.01):
        self.store = store
        self.failures = dict(failures or {})
        self.refuters = set(refuters or ())
        self.delay = delay
        self.calls = []
        self.active = 0
        self.peak = 0

    async def run(self, job, *, attempt, dependency_artifact_hashes=()):
        self.active += 1
        self.peak = max(self.peak, self.active)
        self.calls.append((job.job_id, attempt, dependency_artifact_hashes))
        try:
            await asyncio.sleep(self.delay)
            remaining = self.failures.get(job.job_id, 0)
            if remaining:
                self.failures[job.job_id] = remaining - 1
                raise RuntimeError("planned failure")
            refutes = job.job_id in self.refuters
            parsed = {
                "verdict": "refuted" if refutes else "supported",
                "summary": f"result for {job.job_id}",
                "candidate_claim": None,
                "proof_outline": None,
                "counterexample": 0 if refutes else None,
                "assumptions": [],
                "lemmas": [],
                "gaps": [],
                "tests": [],
                "refutes_branch": refutes,
            }
            artifact = self.store.artifacts.write(
                f"{job.job_id}.json",
                json.dumps(parsed, sort_keys=True).encode(),
                "application/json",
            )
            return JobResult(
                job_id=job.job_id,
                agent_id=job.agent_id,
                role=job.role,
                parsed=parsed,
                output_artifact=artifact,
                provenance_event_hash="e" * 64,
                attempt=attempt,
            )
        finally:
            self.active -= 1


@pytest.mark.asyncio
async def test_scheduler_fills_three_slots_and_releases_dependencies(tmp_path):
    store = _store(tmp_path)
    worker = _FakeWorker(store)
    scheduler = CampaignScheduler(store, worker, max_slots=3)
    roots = [_job(str(index)) for index in range(6)]
    synthesis = _job(
        "synthesis",
        role=ResearchRole.SYNTHESIZER,
        dependencies=tuple(job.job_id for job in roots[:3]),
    )
    scheduler.submit([*roots, synthesis])

    summary = await scheduler.run()

    assert summary["status_counts"]["completed"] == 7
    assert summary["peak_scheduler_slots"] == 3
    assert worker.peak == 3
    synthesis_call = next(call for call in worker.calls if call[0] == synthesis.job_id)
    assert len(synthesis_call[2]) == 3
    assert all(state.status is JobStatus.COMPLETED for state in scheduler.states().values())


@pytest.mark.asyncio
async def test_scheduler_recovers_interrupted_job_without_replaying_completed_job(tmp_path):
    store = _store(tmp_path)
    completed = _job("completed")
    interrupted = _job("interrupted")
    scheduler = CampaignScheduler(store, _FakeWorker(store))
    scheduler.submit([completed, interrupted])
    store.event_log.append(
        "job_started",
        {"job_id": completed.job_id, "attempt": 1},
        actor=completed.agent_id,
    )
    artifact = store.artifacts.write("done.json", b"{}", "application/json")
    completed_result = JobResult(
        job_id=completed.job_id,
        agent_id=completed.agent_id,
        role=completed.role,
        parsed={"refutes_branch": False},
        output_artifact=artifact,
        provenance_event_hash="a" * 64,
        attempt=1,
    )
    store.event_log.append(
        "job_completed",
        {"job_id": completed.job_id, "attempt": 1, "result": completed_result.to_dict()},
        actor=completed.agent_id,
    )
    store.event_log.append(
        "job_started",
        {"job_id": interrupted.job_id, "attempt": 1},
        actor=interrupted.agent_id,
    )

    resumed_worker = _FakeWorker(store)
    resumed = CampaignScheduler(CampaignStore(tmp_path, store.campaign_id), resumed_worker)
    summary = await resumed.run()

    assert summary["recovered_interrupted_jobs"] == 1
    assert summary["status_counts"]["completed"] == 2
    assert [call[:2] for call in resumed_worker.calls] == [(interrupted.job_id, 2)]


@pytest.mark.asyncio
async def test_failed_parent_cancels_dependent_job(tmp_path):
    store = _store(tmp_path)
    parent = _job("parent", max_attempts=1)
    child = _job("child", dependencies=(parent.job_id,))
    worker = _FakeWorker(store, failures={parent.job_id: 1})
    scheduler = CampaignScheduler(store, worker)
    scheduler.submit([parent, child])

    summary = await scheduler.run()

    assert summary["status_counts"]["failed"] == 1
    assert summary["status_counts"]["cancelled"] == 1
    assert [call[0] for call in worker.calls] == [parent.job_id]


@pytest.mark.asyncio
async def test_authorized_refutation_cancels_pending_branch(tmp_path):
    store = _store(tmp_path)
    falsifier = _job(
        "falsifier",
        role=ResearchRole.FALSIFIER,
        branch="candidate-a",
    )
    descendant = _job(
        "descendant",
        role=ResearchRole.SYNTHESIZER,
        dependencies=(falsifier.job_id,),
        branch="candidate-a",
    )
    worker = _FakeWorker(store, refuters={falsifier.job_id})
    scheduler = CampaignScheduler(store, worker)
    scheduler.submit([falsifier, descendant])

    summary = await scheduler.run()

    assert summary["status_counts"]["completed"] == 1
    assert summary["status_counts"]["cancelled"] == 1
    assert [call[0] for call in worker.calls] == [falsifier.job_id]


def test_scheduler_rejects_dependency_cycle(tmp_path):
    store = _store(tmp_path)
    first = _job("first", dependencies=("job_second",))
    second = _job("second", dependencies=("job_first",))

    with pytest.raises(ValueError, match="cycle"):
        CampaignScheduler(store, _FakeWorker(store)).submit([first, second])

