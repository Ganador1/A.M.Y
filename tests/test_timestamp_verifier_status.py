"""CI regression for subprocess-status handling, not a real TSA attestation."""
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
path = ROOT / "core/timestamp.py"
spec = importlib.util.spec_from_file_location("audited_timestamp", path)
timestamp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(timestamp)


@pytest.mark.parametrize("exit_code,stdout,stderr,expected", [
    (1, b"", b"Error opening /tmp/LOOKUP-ca.pem", False),
    (1, b"Verification: OK", b"certificate chain verification failed", False),
    (1, b"NOT OK", b"", False),
    (1, b"", b"Verification: FAILED", False),
    (0, b"Verification: OK", b"", True),
    (0, b"", b"", True),
])
def test_only_successful_verifier_exit_certifies(exit_code, stdout, stderr, expected, monkeypatch):
    calls = []
    def execute(command, **kwargs):
        calls.append(command)
        if "-verify" in command:
            return SimpleNamespace(returncode=exit_code, stdout=stdout, stderr=stderr)
        return SimpleNamespace(returncode=0, stdout=b"Time stamp: Sep 6 00:00:00 2026 GMT\nPolicy OID: 1.2.3\n", stderr=b"")
    monkeypatch.setattr(timestamp.subprocess, "run", execute)
    monkeypatch.setattr(timestamp, "_find_openssl", lambda: "/explicit-ci-stub/openssl")
    result = timestamp.verify_timestamp_token(b"synthetic fixture data", b"synthetic fixture token")
    assert "-verify" in calls[-1]
    assert result["verified"] is expected

