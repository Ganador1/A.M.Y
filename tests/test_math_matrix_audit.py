import hashlib
import json

from cognition.math_discovery import CampaignLedger, CampaignStore, Claim
from scripts.run.audit_math_matrix import audit_case


def _case(tmp_path, *, committed_hash=None):
    expected = tmp_path / "expected.json"
    expected.write_text(
        json.dumps({"expected_claim_status": "proposed"}) + "\n",
        encoding="utf-8",
    )
    actual_hash = hashlib.sha256(expected.read_bytes()).hexdigest()
    store = CampaignStore.create(
        tmp_path,
        "matrix-case",
        problem="A deliberately unevaluated candidate.",
        protocol={"expected_answer_sha256": committed_hash or actual_hash},
    )
    CampaignLedger(store).create_claim(
        Claim("Candidate P", "logic", "job_protocol_candidate")
    )
    return {
        "benchmark_id": "matrix-case-v1",
        "campaign_id": "matrix-case",
        "class": "test",
        "expected_file": str(expected),
        "expected_claim_status": "proposed",
    }


def test_matrix_audit_passes_only_with_matching_seal_status_and_integrity(tmp_path):
    result = audit_case(_case(tmp_path), campaign_root=tmp_path)

    assert result["passed"] is True
    assert result["sealed_hash_match"] is True
    assert result["claim_status_match"] is True
    assert result["integrity_verified"] is True


def test_matrix_audit_fails_on_expected_answer_hash_mismatch(tmp_path):
    result = audit_case(
        _case(tmp_path, committed_hash="0" * 64),
        campaign_root=tmp_path,
    )

    assert result["passed"] is False
    assert result["sealed_hash_match"] is False
