import pytest

from cognition.math_discovery import CampaignLedger, CampaignStore
from scripts.run.run_math_campaign import (
    _ensure_preregistered_claim,
    _jobs,
)


def test_campaign_jobs_are_generic_and_have_two_blind_rederivations():
    jobs = _jobs(
        "deepseek-v4-flash:0731-cloud",
        max_tokens=1024,
        num_ctx=4096,
        temperature=0.7,
        think=True,
    )

    assert len(jobs) == 6
    assert {job.job_id for job in jobs if "rederiver" in job.job_id} == {
        "job_rederiver_a",
        "job_rederiver_b",
    }
    assert "prime" not in " ".join(job.objective.lower() for job in jobs)
    assert len(jobs[-1].dependencies) == 5


def test_preregistered_claim_is_created_before_model_work_and_is_idempotent(tmp_path):
    store = CampaignStore.create(
        tmp_path,
        "preregister-test",
        problem="Prove or refute P.",
        protocol={"mode": "test"},
    )

    first = _ensure_preregistered_claim(
        store,
        statement="  For every n, P(n).  ",
        domain="test_domain",
    )
    second = _ensure_preregistered_claim(
        store,
        statement="For every n, P(n).",
        domain="test_domain",
    )

    assert first == second
    claim = CampaignLedger(store).claims()[first]
    assert claim.statement == "For every n, P(n)."
    assert claim.created_by_job == "job_protocol_candidate"


def test_preregistered_claim_rejects_resume_mismatch(tmp_path):
    store = CampaignStore.create(
        tmp_path,
        "preregister-mismatch",
        problem="Prove or refute P.",
        protocol={"mode": "test"},
    )
    _ensure_preregistered_claim(store, statement="P", domain="logic")

    with pytest.raises(ValueError, match="does not match"):
        _ensure_preregistered_claim(store, statement="Q", domain="logic")
