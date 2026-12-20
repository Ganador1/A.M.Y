import hashlib
import json

import pytest

from cognition.math_discovery import CampaignLedger, CampaignStore, Claim, ClaimStatus


EVIDENCE_A = hashlib.sha256(b"evidence-a").hexdigest()
EVIDENCE_B = hashlib.sha256(b"evidence-b").hexdigest()


def _campaign(tmp_path):
    return CampaignStore.create(
        tmp_path,
        "campaign-001",
        problem="Prove or refute the candidate statement.",
        protocol={"budget": {"calls": 30}, "max_concurrency": 3},
    )


def test_campaign_rejects_path_traversal(tmp_path):
    with pytest.raises(ValueError, match="campaign_id"):
        CampaignStore.create(
            tmp_path,
            "../escape",
            problem="x",
            protocol={},
        )


def test_claim_must_progress_gate_by_gate_with_independent_reviewer(tmp_path):
    store = _campaign(tmp_path)
    ledger = CampaignLedger(store)
    claim = Claim(
        statement="Every object in class C has property P.",
        domain="number_theory",
        created_by_job="generator-1",
    )
    ledger.create_claim(claim)

    with pytest.raises(ValueError, match="invalid claim transition"):
        ledger.transition(
            claim.claim_id,
            ClaimStatus.ADVERSARIALLY_SURVIVED,
            reviewer_job_id="referee-1",
            evidence_hashes=[EVIDENCE_A],
            reason="attempted skip",
        )
    with pytest.raises(ValueError, match="cannot promote its own"):
        ledger.transition(
            claim.claim_id,
            ClaimStatus.COMPUTATIONALLY_SUPPORTED,
            reviewer_job_id="generator-1",
            evidence_hashes=[EVIDENCE_A],
            reason="self review",
        )

    ledger.transition(
        claim.claim_id,
        ClaimStatus.COMPUTATIONALLY_SUPPORTED,
        reviewer_job_id="checker-1",
        evidence_hashes=[EVIDENCE_A],
        reason="exact small-case computation reproduced",
    )
    reopened = CampaignLedger(CampaignStore(tmp_path, "campaign-001"))
    state = reopened.claims()[claim.claim_id]

    assert state.status is ClaimStatus.COMPUTATIONALLY_SUPPORTED
    assert state.supporting_artifact_hashes == (EVIDENCE_A,)
    assert state.truth_verified is False
    assert reopened.verify()["integrity_verified"] is True


def test_formal_verification_requires_method_and_retained_execution(tmp_path):
    ledger = CampaignLedger(_campaign(tmp_path))
    claim = Claim("A finite formal statement", "algebra", "generator")
    ledger.create_claim(claim)
    path = [
        ClaimStatus.COMPUTATIONALLY_SUPPORTED,
        ClaimStatus.LITERATURE_CHECKED,
        ClaimStatus.ADVERSARIALLY_SURVIVED,
        ClaimStatus.INDEPENDENTLY_REDERIVED,
    ]
    for index, status in enumerate(path):
        ledger.transition(
            claim.claim_id,
            status,
            reviewer_job_id=f"reviewer-{index}",
            evidence_hashes=[EVIDENCE_A],
            reason=f"gate {status.value} passed",
        )
    with pytest.raises(ValueError, match="requires lean"):
        ledger.transition(
            claim.claim_id,
            ClaimStatus.FORMALLY_VERIFIED,
            reviewer_job_id="formalizer",
            evidence_hashes=[EVIDENCE_B],
            reason="compiled",
        )
    with pytest.raises(ValueError, match="execution receipt"):
        ledger.transition(
            claim.claim_id,
            ClaimStatus.FORMALLY_VERIFIED,
            reviewer_job_id="formalizer",
            evidence_hashes=[EVIDENCE_B],
            reason="a method label does not demonstrate Lean execution",
            verification_method="lean",
        )

    state = ledger.claims()[claim.claim_id]
    assert state.truth_verified is False
    assert state.verification_method is None


def test_tampering_or_deleting_ledger_records_breaks_chain(tmp_path):
    store = _campaign(tmp_path)
    ledger = CampaignLedger(store)
    claim = Claim("Candidate", "combinatorics", "generator")
    ledger.create_claim(claim)
    ledger.transition(
        claim.claim_id,
        ClaimStatus.COMPUTATIONALLY_SUPPORTED,
        reviewer_job_id="checker",
        evidence_hashes=[EVIDENCE_A],
        reason="checked",
    )
    lines = store.ledger_log.path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[1])
    tampered["payload"]["reason"] = "altered after the fact"
    lines[1] = json.dumps(tampered, separators=(",", ":"), sort_keys=True)
    store.ledger_log.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    result = ledger.verify()
    assert result["integrity_verified"] is False
    assert any("invalid event hash" in error for error in result["errors"])


def test_terminal_claim_cannot_be_resurrected(tmp_path):
    ledger = CampaignLedger(_campaign(tmp_path))
    claim = Claim("False candidate", "geometry", "generator")
    ledger.create_claim(claim)
    ledger.transition(
        claim.claim_id,
        ClaimStatus.REFUTED,
        reviewer_job_id="falsifier",
        evidence_hashes=[EVIDENCE_A],
        reason="counterexample found",
    )
    state = ledger.claims()[claim.claim_id]
    assert state.contradicting_artifact_hashes == (EVIDENCE_A,)
    assert state.supporting_artifact_hashes == ()

    with pytest.raises(ValueError, match="terminal claim"):
        ledger.transition(
            claim.claim_id,
            ClaimStatus.COMPUTATIONALLY_SUPPORTED,
            reviewer_job_id="generator-2",
            evidence_hashes=[EVIDENCE_B],
            reason="try to revive",
        )


def test_deleting_first_ledger_record_breaks_sequence(tmp_path):
    store = _campaign(tmp_path)
    ledger = CampaignLedger(store)
    claim = Claim("Candidate", "analysis", "generator")
    ledger.create_claim(claim)
    ledger.transition(
        claim.claim_id,
        ClaimStatus.COMPUTATIONALLY_SUPPORTED,
        reviewer_job_id="checker",
        evidence_hashes=[EVIDENCE_A],
        reason="checked",
    )
    lines = store.ledger_log.path.read_text(encoding="utf-8").splitlines()
    store.ledger_log.path.write_text(lines[1] + "\n", encoding="utf-8")

    result = ledger.verify()
    assert result["integrity_verified"] is False
    assert any("invalid sequence" in error for error in result["errors"])
