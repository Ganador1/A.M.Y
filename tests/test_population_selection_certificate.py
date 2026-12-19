"""Exact closed forms, lifecycle stages, independent audit and hostile payloads."""
import copy
import json
from fractions import Fraction
from unittest.mock import patch

import pytest

from atlas.app.population_selection_certificate import (
    population_selection_certificate_tool, produce_population_selection_certificate,
)
from atlas.app.population_selection_verifier import (
    MAX_CERTIFICATE_BYTES, verify_population_selection_certificate,
)


def request(**changes):
    value = {"p0": "1/3", "wAA": "4", "wAa": "2", "waa": "1", "generations": 4}
    value.update(changes)
    return value


@pytest.fixture
def example():
    return produce_population_selection_certificate(request())


def test_multiplicative_fitness_closed_form_and_independent_verifier(example):
    # wAA=a^2,wAa=ab,waa=b^2 reduces to odds_t=(a/b)^t odds_0.
    # This closed form does not iterate either implementation.
    for row in example["trajectory"]:
        t = row["generation"]
        assert Fraction(row["p_A"]) == Fraction(2**t, 2 + 2**t)
    with patch("atlas.app.population_selection_certificate.produce_population_selection_certificate",
               side_effect=AssertionError("verifier called producer")):
        audit = verify_population_selection_certificate(example, expected_input=request())
    assert audit["valid"] and audit["exact_model_verified"]
    assert audit["transitions_verified"] == 4
    assert not any(audit[k] for k in ("scientific_truth_verified", "novelty_verified", "authenticated"))


def test_hand_calculated_mendelian_one_step():
    cert = produce_population_selection_certificate(request(generations=1))
    assert cert["trajectory"][0]["zygote_frequencies"] == {"AA": "1/9", "Aa": "4/9", "aa": "4/9"}
    assert cert["transitions"] == [{"generation": 0, "mean_fitness": "16/9",
                                   "adult_genotype_frequencies": {"AA": "1/4", "Aa": "1/2", "aa": "1/4"},
                                   "p_next": "1/2"}]
    assert cert["trajectory"][1]["p_A"] == "1/2"


def test_selected_adults_are_not_assumed_hardy_weinberg():
    cert = produce_population_selection_certificate(request(p0="1/4", wAA="1", wAa="2", waa="1", generations=1))
    adults = cert["transitions"][0]["adult_genotype_frequencies"]
    assert adults == {"AA": "1/22", "Aa": "6/11", "aa": "9/22"}
    assert cert["trajectory"][1]["p_A"] == "7/22"
    assert cert["trajectory"][1]["zygote_frequencies"] != adults
    assert cert["trajectory"][1]["zygote_frequencies"]["AA"] == "49/484"


@pytest.mark.parametrize("p", ["0", "1/7", "1/2", "1"])
def test_neutrality_through_full_generation_limit(p):
    cert = produce_population_selection_certificate(request(p0=p, wAA="2/3", wAa="2/3", waa="2/3", generations=64))
    assert len(cert["trajectory"]) == 65 and len(cert["transitions"]) == 64
    assert {r["p_A"] for r in cert["trajectory"]} == {p}
    assert {r["mean_fitness"] for r in cert["transitions"]} == {"2/3"}


@pytest.mark.parametrize("p,wAA,wAa,waa", [("0", "0", "3", "2"), ("1", "2", "3", "0"),
                                          ("1/2", "1", "2", "1"), ("1/2", "2", "1", "2")])
def test_boundaries_and_balanced_selection_equilibria(p, wAA, wAa, waa):
    cert = produce_population_selection_certificate(request(p0=p,wAA=wAA,wAa=wAa,waa=waa,generations=6))
    assert {r["p_A"] for r in cert["trajectory"]} == {p}


def test_zero_generations_are_initial_state_only():
    cert = produce_population_selection_certificate(request(generations=0))
    assert len(cert["trajectory"]) == 1 and cert["transitions"] == []
    assert cert["summary"]["delta_p"] == "0"
    assert cert["verification"]["transitions_verified"] == 0


def test_allele_exchange_symmetry_and_fitness_scale_invariance():
    a = request(p0="2/7", wAA="1/3", wAa="3/5", waa="2/5", generations=5)
    b = request(p0="5/7", wAA=a["waa"], wAa=a["wAa"], waa=a["wAA"], generations=5)
    c = dict(a)
    for key in ("wAA", "wAa", "waa"):
        c[key] = str(Fraction(a[key])*Fraction(3, 7))
    ca, cb, cc = [produce_population_selection_certificate(x) for x in (a,b,c)]
    for sa,sb,sc in zip(ca["trajectory"], cb["trajectory"], cc["trajectory"]):
        assert Fraction(sa["p_A"]) + Fraction(sb["p_A"]) == 1
        assert sa == sc
    for ta,tc in zip(ca["transitions"],cc["transitions"]):
        assert Fraction(tc["mean_fitness"]) == Fraction(ta["mean_fitness"])*Fraction(3,7)
        assert tc["adult_genotype_frequencies"] == ta["adult_genotype_frequencies"]


def test_small_exhaustive_one_step_sign_identity():
    # Independent difference identity, with all zero weights and extinct
    # starting populations explicitly excluded when no survivors exist.
    cases = 0
    for p in [Fraction(k,4) for k in range(5)]:
        q = 1-p
        for aa in range(3):
            for hetero in range(3):
                for bb in range(3):
                    mean = p*p*aa + 2*p*q*hetero + q*q*bb
                    if not mean:
                        continue
                    cert = produce_population_selection_certificate(request(
                        p0=str(p),wAA=aa,wAa=hetero,waa=bb,generations=1))
                    expected_delta = p*q*(p*(aa-hetero)+q*(hetero-bb))/mean
                    assert Fraction(cert["summary"]["delta_p"]) == expected_delta
                    cases += 1
    assert cases == 114


@pytest.mark.parametrize("changes", [
    {"p0": True}, {"p0": .5}, {"p0": "nan"}, {"p0": "1e1000000"}, {"p0": "1/0"},
    {"p0": "-1/2"}, {"p0": "3/2"}, {"p0": "1/"+"9"*90}, {"p0": []},
    {"wAA": -1}, {"wAa": float("inf")}, {"waa": None},
    {"wAA": 0, "wAa": 0, "waa": 0}, {"generations": True}, {"generations": 1.0},
    {"generations": -1}, {"generations": 65}, {"generations": "4"}, {"environment": "changing"},
])
def test_invalid_parameters_fail_without_certificate(changes):
    with pytest.raises((ValueError, TypeError)):
        produce_population_selection_certificate(request(**changes))


@pytest.mark.parametrize("payload", ["null", "[]", "{}", '{"p0":0,"p0":1}', "x"*2049])
def test_bad_json_native_wrapper_returns_error(payload):
    out = json.loads(population_selection_certificate_tool(payload))
    assert out["status"] == "error" and "verification" not in out


@pytest.mark.parametrize("p,weights", [("0", (1,1,0)), ("1", (0,1,1))])
def test_zero_mean_viability_is_undefined_not_a_spurious_fixed_point(p, weights):
    with pytest.raises(ValueError, match="zero mean viability"):
        produce_population_selection_certificate(request(p0=p,wAA=weights[0],wAa=weights[1],waa=weights[2]))


def test_rational_growth_limit_fails_without_truncation():
    out = json.loads(population_selection_certificate_tool(json.dumps(request(
        p0="1/3",wAA=2,wAa=3,waa=1,generations=64))))
    assert out["status"] == "error"
    assert "limit" in out["error"] or "budget" in out["error"]
    assert "trajectory" not in out


@pytest.mark.parametrize("path,value", [
    (("summary", "p_final"), "1"), (("summary", "delta_p"), "0"),
    (("summary", "scope"), "Universal biological truth"), (("summary", "generations"), True),
    (("input", "p0"), "1/4"), (("input", "wAa"), "1"),
    (("model", "state_stage"), "adults_after_selection"), (("model", "assumptions"), []),
    (("arithmetic", "kind"), "float"), (("verification", "scientific_truth_verified"), True),
    (("verification", "authenticated"), True), (("verification", "valid"), 1),
])
def test_forged_metadata_summary_or_passed_flag_rejected(example, path, value):
    example[path[0]][path[1]] = value
    assert not verify_population_selection_certificate(example)["valid"]


@pytest.mark.parametrize("field", ["mean_fitness", "p_next", "adult_genotype_frequencies"])
def test_forged_transition_fails_independent_oracle(example, field):
    example["transitions"][0][field] = ({"AA": "1/3", "Aa": "1/3", "aa": "1/3"}
                                      if field == "adult_genotype_frequencies" else "1/3")
    assert not verify_population_selection_certificate(example)["valid"]


@pytest.mark.parametrize("attack", ["truncate_states", "truncate_steps", "reverse", "duplicate",
                                   "bool_generation", "noncanonical", "float_frequency", "wrong_zygotes"])
def test_state_loss_order_and_ambiguous_numbers_rejected(example, attack):
    states = example["trajectory"]
    if attack == "truncate_states": states.pop()
    elif attack == "truncate_steps": example["transitions"].pop()
    elif attack == "reverse": states.reverse()
    elif attack == "duplicate": states[1] = copy.deepcopy(states[0])
    elif attack == "bool_generation": states[0]["generation"] = False
    elif attack == "noncanonical": states[0]["p_A"] = "2/6"
    elif attack == "float_frequency": states[0]["p_A"] = 1/3
    elif attack == "wrong_zygotes": states[0]["zygote_frequencies"]["Aa"] = "2/9"
    assert not verify_population_selection_certificate(example)["valid"]


def test_instance_binding_and_extra_claims_are_strict(example):
    assert not verify_population_selection_certificate(example, expected_input=request(p0="1/2"))["valid"]
    changed = copy.deepcopy(example)
    changed["claim_global_optimality"] = True
    assert not verify_population_selection_certificate(changed)["valid"]
    changed = copy.deepcopy(example)
    changed["padding"] = "x"*MAX_CERTIFICATE_BYTES
    assert not verify_population_selection_certificate(changed)["valid"]
    encoded = json.dumps(example)
    encoded = encoded.replace('"p_A": "1/3"', '"p_A": "1/3", "p_A": "1/2"', 1)
    assert not verify_population_selection_certificate(encoded)["valid"]


def test_native_output_has_usable_summary_and_json_roundtrip():
    result = population_selection_certificate_tool(json.dumps(request(p0="0.25", generations=3)))
    assert '"p_final":' in result[:500]
    assert verify_population_selection_certificate(result)["valid"]
    assert len(result.encode()) <= MAX_CERTIFICATE_BYTES
