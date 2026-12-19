import hashlib

import pytest

from cognition.math_discovery import (
    BlindDerivation,
    CampaignLedger,
    CampaignStore,
    Claim,
    ClaimStatus,
    DiscoveryGatekeeper,
    ReviewEvidence,
    ToolResult,
    VerificationStatus,
    assess_formalization,
    compare_blind_derivations,
)


def _store(tmp_path, campaign_id="gate-test"):
    return CampaignStore.create(
        tmp_path,
        campaign_id,
        problem="Prove or refute the sealed statement.",
        protocol={"max_concurrency": 3},
    )


def _artifact(store, name, content):
    return store.artifacts.write(name, content.encode(), "text/plain")


def _tool_result(store, status, *, tool="z3_unsat_check", counterexample=None):
    artifact = _artifact(store, f"{tool}-{status.value}.txt", status.value)
    return ToolResult(
        tool_name=tool,
        status=status,
        job_id=f"job_{status.value.lower()}",
        agent_id="agent_checker",
        summary=f"result is {status.value}",
        event_hash="e" * 64,
        artifacts=(artifact,),
        exit_code=0,
        duration_seconds=0.01,
        counterexample=counterexample,
        metadata={"reported_axioms": []},
    )


def test_verified_counterexample_refutes_and_terminal_claim_cannot_release(tmp_path):
    store = _store(tmp_path)
    ledger = CampaignLedger(store)
    claim = Claim("False universal", "number_theory", "job_generator")
    ledger.create_claim(claim)
    gatekeeper = DiscoveryGatekeeper(store)
    decision = gatekeeper.computational(
        (_tool_result(store, VerificationStatus.DISPROVEN, counterexample={"n": 2}),)
    )

    assert decision.target_status is ClaimStatus.REFUTED
    gatekeeper.apply(claim.claim_id, decision, reviewer_job_id="job_checker")
    assert ledger.claims()[claim.claim_id].status is ClaimStatus.REFUTED
    with pytest.raises(ValueError, match="terminal claim"):
        ledger.transition(
            claim.claim_id,
            ClaimStatus.RELEASE_CANDIDATE,
            reviewer_job_id="job_release",
            evidence_hashes=[decision.evidence_hashes[0]],
            reason="must remain impossible",
        )


def test_unknown_never_becomes_computational_support(tmp_path):
    store = _store(tmp_path)
    decision = DiscoveryGatekeeper(store).computational(
        (_tool_result(store, VerificationStatus.UNKNOWN),)
    )
    assert decision.passed is False
    assert decision.target_status is None


def test_disproven_without_retained_counterexample_cannot_refute(tmp_path):
    store = _store(tmp_path)
    decision = DiscoveryGatekeeper(store).computational(
        (_tool_result(store, VerificationStatus.DISPROVEN),)
    )

    assert decision.passed is False
    assert decision.target_status is None
    assert decision.gaps == ("missing counterexample: z3_unsat_check",)


def test_multiple_counterexample_tools_are_all_retained(tmp_path):
    store = _store(tmp_path)
    exact = _tool_result(
        store,
        VerificationStatus.DISPROVEN,
        tool="exact_python_finite_enumeration",
        counterexample={"n": 2},
    )
    z3 = _tool_result(
        store,
        VerificationStatus.DISPROVEN,
        tool="z3_unsat_check",
        counterexample="r = 2",
    )

    decision = DiscoveryGatekeeper(store).computational((exact, z3))

    assert decision.passed is True
    assert decision.target_status is ClaimStatus.REFUTED
    assert set(decision.evidence_hashes) == {
        exact.evidence_hashes[0],
        z3.evidence_hashes[0],
    }


def test_adversarial_gate_retains_unresolved_gaps(tmp_path):
    store = _store(tmp_path)
    artifact = _artifact(store, "review.json", "review")
    decision = DiscoveryGatekeeper(store).adversarial(
        (
            ReviewEvidence(
                "job_referee",
                artifact["sha256"],
                "supported",
                gaps=("unproved boundary case",),
            ),
        )
    )
    assert decision.passed is False
    assert decision.gaps == ("unproved boundary case",)


def test_two_blind_derivations_must_be_distinct_and_recover_mechanism(tmp_path):
    store = _store(tmp_path)
    left_artifact = _artifact(store, "left.json", "left")
    right_artifact = _artifact(store, "right.json", "right")
    left = BlindDerivation(
        "job_blind_a",
        left_artifact["sha256"],
        "split into residues modulo two three and five",
        ("divisible by two", "divisible by three", "divisible by five"),
    )
    right = BlindDerivation(
        "job_blind_b",
        right_artifact["sha256"],
        "use residues modulo 2, 3, and 5",
        ("factor gives divisibility by two", "check residues modulo three"),
    )
    report = compare_blind_derivations(left, right)
    assert report.passed is True
    assert report.aligned_lemma_pairs

    with pytest.raises(ValueError, match="distinct jobs"):
        compare_blind_derivations(left, left)


def test_incomplete_formalization_reports_coverage_and_blocks_gate(tmp_path):
    store = _store(tmp_path)
    proven = _tool_result(store, VerificationStatus.PROVEN, tool="lean_compile")
    report = assess_formalization(
        exact_statement_sha256=hashlib.sha256(b"statement").hexdigest(),
        required_lemmas=("residue_reduction", "universal_step"),
        results={"residue_reduction": proven},
    )
    decision = DiscoveryGatekeeper(store).formalization(report)
    assert report.coverage == 0.5
    assert report.fully_verified is False
    assert decision.passed is False
    assert "missing formal result: universal_step" in decision.gaps


def test_complete_report_without_runner_receipt_cannot_promote_claim(tmp_path):
    store = _store(tmp_path)
    ledger = CampaignLedger(store)
    claim = Claim("True universal", "number_theory", "job_generator")
    ledger.create_claim(claim)
    evidence = _artifact(store, "gate.txt", "gate")
    for index, status in enumerate(
        (
            ClaimStatus.COMPUTATIONALLY_SUPPORTED,
            ClaimStatus.LITERATURE_CHECKED,
            ClaimStatus.ADVERSARIALLY_SURVIVED,
            ClaimStatus.INDEPENDENTLY_REDERIVED,
        )
    ):
        ledger.transition(
            claim.claim_id,
            status,
            reviewer_job_id=f"job_gate_{index}",
            evidence_hashes=[evidence["sha256"]],
            reason="prerequisite gate",
        )
    proven = _tool_result(store, VerificationStatus.PROVEN, tool="lean_compile")
    report = assess_formalization(
        exact_statement_sha256=hashlib.sha256(b"statement").hexdigest(),
        required_lemmas=("whole_theorem",),
        results={"whole_theorem": proven},
    )
    gatekeeper = DiscoveryGatekeeper(store)
    decision = gatekeeper.formalization(report)
    assert decision.passed is False
    assert "execution receipt" in decision.reason
    with pytest.raises(ValueError, match="blocked gate decision"):
        gatekeeper.apply(
            claim.claim_id,
            decision,
            reviewer_job_id="job_formalizer",
            verification_method=report.verification_method,
        )
    state = ledger.claims()[claim.claim_id]
    assert state.status is ClaimStatus.INDEPENDENTLY_REDERIVED
    assert state.truth_verified is False
