"""The runtime accepts H2 numerical certificates only after recomputation."""
import builtins
import copy
import json

import pytest

from core.atlas_tools import assess_tool_output
from core.execution_evidence import EvidenceRun, evidence_span, verify_run


@pytest.fixture(scope="module")
def certificate():
    pytest.importorskip("pyscf")
    from atlas.app.h2_rhf_certificate import produce_h2_rhf_certificate
    return produce_h2_rhf_certificate({"distance_angstrom": "0.74"})


@pytest.mark.parametrize("output", [
    '{"schema":"amy.h2_rhf.sto3g.v1","status":"error","error":"invalid distance"}',
    '{"schema":"amy.h2_rhf.sto3g.v1","status":"verification_failed","verification":{"valid":true}}',
    '{"schema":"amy.h2_rhf.sto3g.v1","status":"verified_numerical_consistency","verification":{"valid":true}}',
    '{"schema":"amy.h2_rhf.sto3g.v1","status":"error","status":"verified_numerical_consistency","verification":{"valid":true}}',
    'NaN', '[]', 'null', 'not a certificate', 'x' * (48*1024+1),
])
def test_h2_errors_and_forged_flags_are_not_usable_evidence(output):
    assessment = assess_tool_output(output, tool_name="h2_rhf_certificate")
    assert assessment["usable"] is False
    assert assessment["evidence_level"] == "none"


def test_h2_runtime_recomputes_and_labels_numerical_consistency(certificate, tmp_path):
    run = EvidenceRun(tmp_path / "run", metadata={"origin": "hermetic_test"})
    with run.activate():
        with evidence_span("test.action", {"tool_name": "h2_rhf_certificate"}) as parent:
            assessment = assess_tool_output(json.dumps(certificate), tool_name="h2_rhf_certificate")
            parent.result(assessment)
    assert assessment["usable"]
    assert assessment["evidence_level"] == "numerical_consistency"
    assert assessment["independent_verification"]["valid"] is True
    assert assessment["independent_verification"]["rigorous_interval_bound"] is False
    assert assessment["independent_verification"]["independent_integral_engine"] is False
    seal = run.seal()
    assert verify_run(run.path, expected_root=seal["root_sha256"])["integrity_verified"]
    events = [json.loads(line) for line in run.events_path.read_bytes().splitlines()]
    audit = next(event for event in events if event["kind"] == "atlas.certificate_verification.begin")
    assert audit["parent_id"] == parent.span_id


@pytest.mark.parametrize("mutation", ["energy", "status", "schema", "valid_number", "valid_string", "error", "nonfinite"])
def test_h2_runtime_rejects_tampering_and_nonboolean_valid(certificate, mutation):
    altered = copy.deepcopy(certificate)
    if mutation == "energy":
        altered["state"]["total_energy"] = -9.0
    elif mutation == "status":
        altered["status"] = "verification_failed"
    elif mutation == "schema":
        altered["schema"] = "unrecognized"
    elif mutation == "valid_number":
        altered["verification"]["valid"] = 1
    elif mutation == "valid_string":
        altered["verification"]["valid"] = "true"
    elif mutation == "error":
        altered["error"] = "producer reported an error"
    else:
        altered["state"]["total_energy"] = float("nan")
    assert not assess_tool_output(json.dumps(altered), tool_name="h2_rhf_certificate")["usable"]


def test_h2_verifier_unavailable_fails_closed(certificate, monkeypatch):
    real_import = builtins.__import__

    def unavailable(name, *args, **kwargs):
        if name == "atlas.app.h2_rhf_verifier":
            raise ImportError("NumPy unavailable in this runtime")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", unavailable)
    assessment = assess_tool_output(json.dumps(certificate), tool_name="h2_rhf_certificate")
    assert not assessment["usable"]
    assert "h2 verifier unavailable or failed" in assessment["markers"]
