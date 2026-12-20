import asyncio

import pytest

from cognition.math_discovery import ResearchRole
from cognition.math_discovery.power_moduli import predicted_modulus
from scripts.diagnostics.universal_power_moduli import (
    build_dataset,
    observed_gcd,
)
from scripts.run.run_overnight_math_search import (
    ProcessLock,
    ResilientWorker,
    _candidate_recovers_formula,
    _round_jobs,
)


def test_exact_dataset_recovers_expected_small_moduli():
    assert predicted_modulus(2) == 2
    assert predicted_modulus(3) == 6
    assert predicted_modulus(5) == 30
    assert observed_gcd(5, 32) == 30
    dataset = build_dataset(max_exponent=16, integer_bound=64, mode="verify")
    assert dataset["all_rows_match"] is True
    assert all(
        row["counterexample_to_double_modulus"] is not None
        for row in dataset["rows"]
    )


def test_overnight_round_has_five_independent_jobs_and_one_synthesis():
    jobs = _round_jobs(
        1,
        model="deepseek-v4-flash:0731-cloud",
        context_hashes=("a" * 64,),
        max_tokens=16384,
        num_ctx=1_000_000,
        temperature=0.7,
        think=True,
    )

    assert len(jobs) == 6
    assert len({job.job_id for job in jobs}) == 6
    assert jobs[-1].role is ResearchRole.SYNTHESIZER
    assert len(jobs[-1].dependencies) == 5
    assert all(job.max_attempts == 4 for job in jobs)
    assert all(job.num_ctx == 1_000_000 for job in jobs)


def test_overnight_round_can_enable_reasoning_capsules():
    jobs = _round_jobs(
        1,
        model="deepseek-v4-flash:0731-cloud",
        context_hashes=(),
        max_tokens=65536,
        num_ctx=1_048_576,
        temperature=0.7,
        think=True,
        output_mode="reason_then_capsule",
        capsule_max_tokens=8192,
    )

    assert all(job.think is True for job in jobs)
    assert all(job.max_tokens == 65536 for job in jobs)
    assert all(job.num_ctx == 1_048_576 for job in jobs)
    assert all(job.output_mode == "reason_then_capsule" for job in jobs)
    assert all(job.capsule_max_tokens == 8192 for job in jobs)


def test_formula_recovery_requires_all_structural_markers():
    recovered = (
        "M(k) is the product of every prime p for which p - 1 divides k - 1."
    )
    assert _candidate_recovers_formula(recovered) is True
    assert _candidate_recovers_formula(
        "M(k)=∏ over prime p satisfying p−1 | k−1"
    ) is True
    assert _candidate_recovers_formula("M(k) is a product of some primes") is False


def test_process_lock_blocks_a_second_live_coordinator(tmp_path):
    path = tmp_path / "campaign.lock"
    first = ProcessLock(path)
    second = ProcessLock(path)
    first.acquire()
    try:
        with pytest.raises(RuntimeError, match="live coordinator"):
            second.acquire()
    finally:
        first.release()
    assert not path.exists()


@pytest.mark.asyncio
async def test_resilient_worker_waits_and_recovers_without_scheduler_failure(
    tmp_path,
    monkeypatch,
):
    class FlakyWorker:
        calls = 0

        async def run(self, job, **kwargs):
            self.calls += 1
            if self.calls < 3:
                raise RuntimeError("temporary provider outage")
            return {"job": job.job_id, "attempt": kwargs["attempt"]}

    class EventLog:
        def __init__(self):
            self.events = []

        def append(self, event_type, payload, *, actor):
            self.events.append((event_type, payload, actor))

    class Store:
        event_log = EventLog()

    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    worker = ResilientWorker(FlakyWorker(), Store(), retry_delays=(1.0, 2.0))
    job = _round_jobs(
        1,
        model="deepseek-v4-flash:0731-cloud",
        context_hashes=(),
        max_tokens=1024,
        num_ctx=4096,
        temperature=0.7,
        think=True,
    )[0]

    result = await worker.run(job, attempt=1)

    assert result == {"job": job.job_id, "attempt": 1}
    assert sleeps == [1.0, 2.0]
    assert len(Store.event_log.events) == 2
