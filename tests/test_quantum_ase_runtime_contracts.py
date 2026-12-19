"""Real dependency regressions for the bounded engineering QA fixes.

Run with atlas/.venv_new/bin/python3. Production functions are AST-extracted
without application startup; positive calculations use installed QuTiP/ASE.
The ASE finite/cwd check is operational, not an independent energy oracle.
"""
from __future__ import annotations

import ast
import errno
import importlib
import importlib.util
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def extract(relative, function_name, class_name=None, namespace=None):
    path = ROOT / relative
    tree = ast.parse(path.read_text())
    body = tree.body if class_name is None else next(
        n.body for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name
    )
    node = next(n for n in body if isinstance(n, ast.FunctionDef) and n.name == function_name)
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), node], type_ignores=[])
    ast.fix_missing_locations(module)
    scope = {"np": np, **(namespace or {})}
    exec(compile(module, str(path), "exec"), scope)
    return scope[function_name]


@pytest.fixture(autouse=True)
def deny_external_activity(monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError(errno.EPERM, "test denies network and child processes before creation")
    monkeypatch.setattr(socket, "getaddrinfo", denied)
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)
    monkeypatch.setattr(subprocess, "Popen", denied)


@pytest.fixture
def thermo(monkeypatch):
    # Install the real existing helper under its production import name without
    # importing app/__init__ or altering shared helper/stub implementations.
    path = ROOT / "atlas/app/core/real_matplotlib.py"
    spec = importlib.util.spec_from_file_location("app.core.real_matplotlib", path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    monkeypatch.setitem(sys.modules, "app.core.real_matplotlib", helper)
    return extract("atlas/app/extended_science_tools.py", "ase_thermochemistry", namespace={"__package__": "app"})


@pytest.mark.parametrize("query", ["N2:0", "N2:-100", "N2:nan", "N2:inf", "N2:-inf", "N2:abc", "N2:", ":300", "N2:300:1"])
def test_thermo_invalid_input_rejected_before_dependency_import(thermo, monkeypatch, query):
    import builtins
    original = builtins.__import__
    def reject_scientific_import(name, *args, **kwargs):
        if name.startswith("ase") or name.endswith("core.real_matplotlib"):
            raise AssertionError("invalid input reached scientific imports")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", reject_scientific_import)
    before = os.getcwd()
    assert thermo(query).startswith("Error:")
    assert os.getcwd() == before


def test_thermo_real_n2_preserves_cwd_and_declares_model_scope(thermo):
    pytest.importorskip("ase")
    before = os.getcwd()
    result = thermo("N2:300")
    assert not result.startswith("Error:"), result
    assert os.getcwd() == before
    values = re.findall(r"(?:Potential energy|Gibbs free energy):\s*(\S+) eV", result)
    assert len(values) == 2 and all(math.isfinite(float(v)) for v in values)
    for phrase in ("EMT", "fixed ASE database geometry", "not optimized", "geometry=linear",
                   "pressure=101325 Pa", "symmetrynumber=1", "spin=0", "not empirical", "not validated"):
        assert phrase in result


def test_thermo_runtime_failure_preserves_cwd(thermo):
    pytest.importorskip("ase")
    before = os.getcwd()
    result = thermo("NOT_A_DATABASE_MOLECULE:300")
    assert result.startswith("Error:")
    assert os.getcwd() == before


@pytest.mark.parametrize("namespace", ["atlas.app", "app"])
def test_thermo_direct_package_namespaces(namespace, monkeypatch):
    pytest.importorskip("ase")
    monkeypatch.syspath_prepend(str(ROOT / "atlas") if namespace == "app" else str(ROOT))
    module = importlib.import_module(namespace + ".extended_science_tools")
    before = os.getcwd()
    result = module.ase_thermochemistry("N2:300")
    assert not result.startswith("Error:"), result
    assert "Potential energy:" in result and "Gibbs free energy:" in result
    assert os.getcwd() == before


def test_thermo_concrete_import_error_retained(thermo, monkeypatch):
    import builtins
    original = builtins.__import__
    def broken_import(name, *args, **kwargs):
        if name.endswith("core.real_matplotlib"):
            raise ModuleNotFoundError("diagnostic_dependency_name")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", broken_import)
    result = thermo("N2:300")
    assert "import failed (ModuleNotFoundError: diagnostic_dependency_name)" in result
    assert "ASE not available" not in result


@pytest.mark.parametrize("energy", [float("nan"), float("inf"), float("-inf")])
def test_thermo_nonfinite_energy_rejected(thermo, monkeypatch, energy):
    pytest.importorskip("ase")
    # Only inject the invalid returned energy to test the output validator;
    # this fault-injection test is not counted as a scientific calculation.
    sys.modules["app.core.real_matplotlib"].get_real_pyplot()
    from ase.thermochemistry import IdealGasThermo
    monkeypatch.setattr(IdealGasThermo, "get_gibbs_energy", lambda *args, **kwargs: energy)
    before = os.getcwd()
    result = thermo("N2:300")
    assert result == "Error: ASE thermochemistry returned a non-finite energy."
    assert os.getcwd() == before


@pytest.fixture
def quantum():
    pytest.importorskip("qutip")
    def load(name):
        return extract("atlas/app/domains/physics/services/quantum_physics.py", name,
                       "QuantumPhysicsService", {"_check_qutip": lambda: True, "QuantumError": Exception})
    return load


@pytest.mark.parametrize("field", [0, 1])
def test_real_qutip_spin_matches_closed_form(quantum, field):
    result = quantum("simulate_spin_evolution")(object(), {"Bx": field, "By": 0, "Bz": 0, "t_max": 1, "n_points": 3})
    assert "error" not in result, result
    values = result["results"]["expectation_values"]
    for i, t in enumerate(result["results"]["time"]):
        assert values["sx"][i] == pytest.approx(0, abs=1e-6)
        assert values["sy"][i] == pytest.approx(-math.sin(field*t), abs=1e-6)
        assert values["sz"][i] == pytest.approx(math.cos(field*t), abs=1e-6)


@pytest.mark.parametrize("gamma", [0, .1])
def test_real_qutip_mesolve_population_conserves_trace(quantum, gamma):
    result = quantum("simulate_two_level_system")(object(), {"omega": 1, "gamma": gamma, "t_max": 1, "n_points": 3})
    assert "error" not in result, result
    assert result["model_convention"]["hbar"] == 1
    assert result["model_convention"]["initial_state"].startswith("|0> (excited")
    values = result["results"]["expectation_values"]
    for i, t in enumerate(result["results"]["time"]):
        excited = values["population_excited"][i]
        ground = values["population_ground"][i]
        assert excited == pytest.approx(math.exp(-gamma*t), abs=1e-6)
        assert ground == pytest.approx(1-math.exp(-gamma*t), abs=1e-6)
        assert excited+ground == pytest.approx(1, abs=1e-12)


@pytest.mark.parametrize("field,value", [("omega", 0), ("omega", -1), ("omega", float("nan")),
                                         ("omega", float("inf")), ("omega", True),
                                         ("gamma", -1), ("gamma", float("nan")),
                                         ("gamma", float("inf")), ("gamma", True)])
def test_real_qutip_two_level_domain_rejected(quantum, field, value):
    result = quantum("simulate_two_level_system")(object(), {"omega": 1, "gamma": .1, field: value})
    assert field in result["error"]
