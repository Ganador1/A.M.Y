"""Protocol and offline-verification contracts for the Atlas SSH certificate."""
from fractions import Fraction
import hashlib
import json

import pytest

from atlas.app.ssh_certificate_tool import decode_gap_certificate, ssh_gap_certificate
from atlas.app.ssh_spectral_certificate import verify_gap_certificate


def test_exact_json_certificate_roundtrip_and_threshold():
    result = json.loads(ssh_gap_certificate('{"hoppings":[1,1,1],"iterations":0,"threshold":1.25}'))
    certificate = decode_gap_certificate(result["certificate"])
    assert certificate["gap_squared_lower"] == Fraction(4, 3)
    assert certificate["gap_squared_upper"] == 2
    assert verify_gap_certificate(certificate)
    assert result["threshold"]["verdict"] == "inconclusive"
    assert result["threshold"]["quantity"] == "gap (not gap squared)"
    assert result["approximations"]["certified"] is False
    assert "zero_onsite" in certificate["scope"]
    encoded = json.dumps(result["certificate"], sort_keys=True, separators=(",", ":"))
    assert result["certificate_sha256"] == hashlib.sha256(encoded.encode()).hexdigest()


def test_json_decimals_retain_exact_decimal_input_and_canonical_identity():
    raw = ssh_gap_certificate('{"hoppings":[0.1,1,0.1]}')
    rational_raw = ssh_gap_certificate('{"hoppings":["1/10","1","1/10"]}')
    assert raw == rational_raw
    result = json.loads(raw)
    certificate = decode_gap_certificate(result["certificate"])
    assert certificate["hoppings"] == [Fraction(1, 10), 1, Fraction(1, 10)]
    assert "threshold" not in result


def test_tampered_hex_bounds_are_rejected_offline():
    result = json.loads(ssh_gap_certificate('{"hoppings":[1,1,1]}'))
    result["certificate"]["gap_squared_upper"] = ["0x1", "0x1"]
    assert not verify_gap_certificate(decode_gap_certificate(result["certificate"]))


@pytest.mark.parametrize("payload", [
    "not JSON", "[]", "{}", '{"hoppings":[1,1]}', '{"hoppings":[1,1,1,1]}',
    '{"hoppings":[true,1,1]}', '{"hoppings":[0,1,1]}', '{"hoppings":[-1,1,1]}',
    '{"hoppings":[NaN,1,1]}', '{"hoppings":[Infinity,1,1]}',
    '{"hoppings":["1/0",1,1]}', '{"hoppings":["1e1000000000",1,1]}',
    '{"hoppings":["1e1_000_000_000",1,1]}', '{"hoppings":["1e100",1,1]}',
    '{"hoppings":[1,1,1],"iterations":true}', '{"hoppings":[1,1,1],"iterations":101}',
    '{"hoppings":[1,1,1],"iterations":-1}', '{"hoppings":[1,1,1],"threshold":-1}',
    '{"hoppings":[1,1,1],"onsite":[0,0,0,0]}',
    '{"hoppings":[1,1,1],"iterations":0,"iterations":1}',
    json.dumps({"hoppings": [1] * 513}), " " * 65537,
])
def test_rejects_ambiguous_out_of_scope_and_oversized_inputs(payload):
    output = ssh_gap_certificate(payload)
    assert output.startswith("Error:"), output
    assert len(output) <= 500


def test_maximum_chain_length_retains_positive_exact_gap_and_full_certificate():
    query = json.dumps({"hoppings": ["1/2" if i % 2 == 0 else "3/2" for i in range(511)], "threshold": 0})
    serialized = ssh_gap_certificate(query)
    result = json.loads(serialized)
    certificate = decode_gap_certificate(result["certificate"])
    assert result["site_count"] == 512
    assert certificate["gap_squared_lower"] > 0
    assert verify_gap_certificate(certificate)
    assert result["threshold"]["verdict"] == "proven_above"
    assert len(serialized.encode()) <= 49152
    # The actual worker embeds the serialized result in another JSON response.
    assert len(json.dumps({"id": 1, "result": serialized}).encode()) < 65536


def test_hex_certificate_survives_decimal_integer_limits_and_float_underflow():
    weak = f"1/{2**100}"
    query = json.dumps({"hoppings": [weak if i % 2 == 0 else 1 for i in range(159)], "threshold": 0})
    result = json.loads(ssh_gap_certificate(query))
    exact = decode_gap_certificate(result["certificate"])
    assert exact["gap_squared_lower"] > 0
    assert exact["gap_squared_lower"].denominator.bit_length() > 15000
    assert verify_gap_certificate(exact)
    assert result["approximations"]["gap_squared_lower"] == 0.0
    assert result["approximations"]["certified"] is False
    assert result["threshold"]["verdict"] == "proven_above"
