"""Real local numerical methods extracted by AST; no service/model initialization."""
import ast
import importlib.util
import json
import math
from pathlib import Path
import re
import sys
from typing import Dict, List

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from scripts.diagnostics.audit_additional_tool_contracts import CASES, evaluate

SOURCE = ROOT
spec = importlib.util.spec_from_file_location("isolated_extra_real_tools", ROOT/"core/atlas_real_tools.py")
real = importlib.util.module_from_spec(spec)
spec.loader.exec_module(real)
path = SOURCE/"atlas/app/run_agent_with_tools_legacy.py"
tree = ast.parse(path.read_text())
cls = next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name == "DynamicToolRegistry")
names = {"_"+c.tool for c in CASES} | {"_parse_numeric_array_literal","_extract_two_arrays","_fit_line"}
methods = [n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in methods} == names
cls.body, cls.bases, cls.decorator_list, cls.keywords = methods, [], [], []
namespace = dict(ast=ast,math=math,np=np,re=re,json=json,List=List,Dict=Dict,_real=real,_REAL_TOOLS_AVAILABLE=True)
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),str(path),"exec"),namespace)
registry = namespace["DynamicToolRegistry"]()


@pytest.mark.parametrize("case",CASES,ids=lambda c:c.id)
def test_predeclared_additional_contract(case):
    if case.oracle == "curved_flrw":
        pytest.importorskip("astropy.cosmology", reason="Independent FLRW oracle needs optional Astropy")
    outputs = [getattr(registry,"_"+case.tool)(value) for value in case.inputs]
    result = evaluate(case,outputs)
    assert result["passed"], {"outputs":outputs,"audit":result}


@pytest.mark.parametrize("value", ["spearman:[1,2]:[2,3]", "shapiro:[1,1,1]", "ttest:[1]:[2,3]", "pearson:[1,2,3]:[4,4,4]"])
def test_undefined_inference_rejected(value):
    assert registry._hypothesis_tester(value).startswith("Error:")


@pytest.mark.parametrize("n,expected",[(1,1),(2,4),(3,7),(4,12)])
def test_qft_gate_count_includes_explicit_output_reversal(n,expected):
    text = registry._quantum_circuit(f"qft:{n}")
    assert f"Total gates: {expected}\n" in text
    assert f"Output-reversal SWAP gates: {n//2}\n" in text


@pytest.mark.parametrize("value",["nan","inf","-1","0"])
def test_cosmology_threshold_has_finite_positive_domain(value):
    assert registry._cosmology_residual_comparison(f"0.1,1,2;threshold={value}").startswith("Error:")


def test_cosmology_names_its_actual_simplified_model():
    text = registry._cosmology_residual_comparison("0.1,1,2")
    assert "Illustrative Lambda-CDM" in text and "not the full Planck18 realization" in text
    assert "Planck18_luminosity_distance_Mpc" not in text
