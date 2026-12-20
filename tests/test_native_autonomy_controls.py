"""The autonomy controller limits resources; it must never manufacture choices."""
import copy
import json

import pytest

from scripts.run.run_native_autonomy import LIMITS, MODEL, TOOLS, limited_transport, prepare, validate_tool_input


VALID = [
    (TOOLS[0], {"distance_angstrom": "0.71"}),
    (TOOLS[1], {"hoppings": ["1", "2", "1"], "iterations": 4}),
    (TOOLS[2], {"p0": "1/3", "wAA": "1", "wAa": "2", "waa": "1", "generations": 4}),
    (TOOLS[3], {"operation": "calculate_parameters", "temperature": 1e6, "density": 1e18, "magnetic_field": -1}),
    (TOOLS[4], {"action": "analyze_microlensing", "lens_mass_solar": 1, "source_distance_kpc": 8,
                "lens_distance_kpc": 4, "impact_parameter_au": .3, "relative_velocity_km_s": 100}),
    (TOOLS[5], {"operation": "simulate_spin_evolution", "parameters": {"Bx": 1, "By": 2, "Bz": -1, "t_max": 5, "n_points": 21}}),
    (TOOLS[5], {"operation": "simulate_two_level_system", "parameters": {"omega": 1, "gamma": 0, "t_max": 10, "n_points": 101}}),
]


@pytest.mark.parametrize("tool,tool_request", VALID)
def test_valid_model_choices_pass_without_rewriting(tool, tool_request):
    original = copy.deepcopy(tool_request)
    result = validate_tool_input(tool, json.dumps(tool_request))
    assert result == original and tool_request == original


@pytest.mark.parametrize("tool,tool_request", [
    (TOOLS[5], {"operation": "simulate_harmonic_oscillator", "parameters": {"n_max": 10**9}}),
    (TOOLS[5], {"operation": "simulate_spin_evolution", "parameters": {"Bx": 0, "By": 0, "Bz": 1, "t_max": 10, "n_points": 10**9}}),
    (TOOLS[3], {"operation": "solve_plasma", "temperature": 1e6, "density": 1e18, "magnetic_field": 1}),
    (TOOLS[1], {"hoppings": ["1"] * 17, "iterations": 10}),
    (TOOLS[2], {"p0": "1/2", "wAA": "1", "wAa": "2", "waa": "1", "generations": True}),
    (TOOLS[0], {"distance_angstrom": "1e999999999"}),
    (TOOLS[4], {"action": "analyze_microlensing", "lens_mass_solar": 1, "source_distance_kpc": 4,
                "lens_distance_kpc": 8, "impact_parameter_au": .3, "relative_velocity_km_s": 100}),
])
def test_resource_expansion_or_undeclared_operation_rejected(tool, tool_request):
    with pytest.raises(ValueError):
        validate_tool_input(tool, json.dumps(tool_request))


@pytest.mark.parametrize("raw", ['{"distance_angstrom":"0.7","distance_angstrom":"3"}',
                                 '{"distance_angstrom":NaN}', '{"distance_angstrom":true}'])
def test_ambiguous_or_nonfinite_input_rejected(raw):
    with pytest.raises(ValueError):
        validate_tool_input(TOOLS[0], raw)


def test_preparation_is_fresh_continuous_and_not_random_table(tmp_path):
    directory = tmp_path / "session"
    config = prepare(directory)
    assert config["heartbeat"]["continuous_mission"] is True
    assert config["heartbeat"]["max_cycles_before_reflection"] == 8
    assert config["heartbeat"]["max_cycles"] == 120
    assert config["heartbeat"]["require_tool_certificate"] is False
    assert all(config["llm"][role]["model"] == MODEL and "kimi" not in MODEL for role in ("reasoner", "fast"))
    assert LIMITS["max_transport_attempts"] > LIMITS["max_cycles"]
    assert config["communication"]["max_reports_per_day"] == 0
    assert (directory / "protocol.json").is_file()
    assert not (directory / "memory").exists()
    with pytest.raises(FileExistsError):
        prepare(directory)


@pytest.mark.asyncio
async def test_transport_cap_counts_failed_attempts_without_touching_model_messages(monkeypatch):
    monkeypatch.setitem(LIMITS, "max_transport_attempts", 2)
    calls = []
    state = {"transport_attempts": 0, "stop_reason": None}
    def stop(reason):
        state["stop_reason"] = reason
    async def actual(endpoint, payload, api_key):
        calls.append(copy.deepcopy(payload))
        if len(calls) == 1:
            raise TimeoutError("injected transport timeout")
        return {"done": True, "message": {"content": "model-defined content"}}
    bounded = limited_transport(actual, state, stop)
    payload = {"model": MODEL, "messages": [{"role": "user", "content": "choose your own question"}],
               "options": {"num_predict": 1024}}
    original = copy.deepcopy(payload)
    with pytest.raises(TimeoutError):
        await bounded("/chat", payload, "fixture-only")
    result = await bounded("/chat", payload, "fixture-only")
    with pytest.raises(RuntimeError):
        await bounded("/chat", payload, "fixture-only")
    assert len(calls) == 2 and state["transport_attempts"] == 2
    assert state["stop_reason"] == "transport_attempt_limit"
    assert result["message"]["content"] == "model-defined content"
    assert payload == original
    assert all(call["messages"] == original["messages"] for call in calls)
    assert all(call["options"] == {"num_ctx": 32768, "num_predict": 1024} for call in calls)


@pytest.mark.asyncio
async def test_no_undeclared_model_reaches_transport():
    state = {"transport_attempts": 0, "stop_reason": None}
    def stop(reason):
        state["stop_reason"] = reason
    async def never(**kwargs):
        raise AssertionError("undeclared model reached provider")
    with pytest.raises(RuntimeError):
        await limited_transport(never, state, stop)("/chat", {"model": "kimi-k3"}, "fixture-only")
    assert state["transport_attempts"] == 0
    assert state["stop_reason"] == "undeclared_model_requested"
