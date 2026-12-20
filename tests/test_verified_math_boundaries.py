"""Production math contracts checked with independent finite oracles.

Extract only the real methods under test; avoid registry/service startup.
"""
import ast
import importlib.util
import itertools
import math
from pathlib import Path
import re

import networkx as nx
import pytest
import sympy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT
spec = importlib.util.spec_from_file_location("isolated_real_tools", SOURCE/"core/atlas_real_tools.py")
real = importlib.util.module_from_spec(spec)
spec.loader.exec_module(real)

tree = ast.parse((SOURCE/"atlas/app/run_agent_with_tools_legacy.py").read_text())
klass = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "DynamicToolRegistry")
names = {"_graph_theory", "_sequence_analyzer", "_symbolic_calculus", "_number_theory_advanced", "_topology_invariants"}
methods = [node for node in klass.body if isinstance(node, ast.FunctionDef) and node.name in names]
assert {node.name for node in methods} == names
isolated = ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[]))
namespace = {"math": math, "sympy": sympy, "_real": real, "_REAL_TOOLS_AVAILABLE": True}
exec(compile(isolated, str(SOURCE/"atlas/app/run_agent_with_tools_legacy.py"), "exec"), namespace)


def invoke(method, text):
    return namespace[method](None, text)


@pytest.mark.parametrize("n", [0, 1, 2, 4])
def test_complete_graph_exact_chromatic_number(n):
    text = invoke("_graph_theory", f"chromatic:complete:{n}")
    assert f"exact χ (brute force, n≤12): {n}" in text


def test_coloring_self_loop_rejected_in_public_adapter_and_helper():
    text = invoke("_graph_theory", "chromatic:edges:1-1")
    assert text.startswith("Error:") and "self-loop" in text
    graph = nx.Graph([(1, 1)])
    assert not real._is_k_colorable(graph, 3)


def test_colorability_matches_exhaustive_assignments_for_all_four_vertex_graphs():
    possible_edges = list(itertools.combinations(range(4), 2))
    for mask in range(1 << len(possible_edges)):
        edges = [edge for bit, edge in enumerate(possible_edges) if mask & (1 << bit)]
        graph = nx.Graph()
        graph.add_nodes_from(range(4))
        graph.add_edges_from(edges)
        for k in range(4):
            oracle = any(all(colors[u] != colors[v] for u, v in edges)
                         for colors in itertools.product(range(k), repeat=4))
            assert real._is_k_colorable(graph, k) == oracle


@pytest.mark.parametrize("kind,first", [("fibonacci", [1]), ("primes", [2]), ("triangular", [1]), ("catalan", [1])])
@pytest.mark.parametrize("n", [0, 1])
def test_sequence_zero_and_one_counts(kind, first, n):
    text = invoke("_sequence_analyzer", f"generate:{kind}:{n}")
    assert f"First {n} terms: {first if n else []}" in text


@pytest.mark.parametrize("kind", ["fibonacci", "primes", "triangular", "catalan"])
def test_negative_sequence_count_rejected(kind):
    assert "Error:" in invoke("_sequence_analyzer", f"generate:{kind}:-1")


def test_six_fibonacci_terms_preserved():
    assert "[1, 1, 2, 3, 5, 8]" in invoke("_sequence_analyzer", "generate:fibonacci:6")


@pytest.mark.parametrize("degree,expression", [(0, "1"), (1, "x + 1"), (2, "x**2/2 + x + 1")])
def test_taylor_degree_is_binding(degree, expression):
    text = invoke("_symbolic_calculus", f"taylor:exp(x):x:0:{degree}")
    assert f"Order: {degree}\n" in text and f"Series: {expression}\n" in text


def test_taylor_point_and_default_degree_preserved():
    text = invoke("_symbolic_calculus", "taylor:x**2:x:1:2")
    assert "Expansion point: 1\n" in text and "Order: 2\n" in text
    assert "Order: 5\n" in invoke("_symbolic_calculus", "taylor:exp(x):x:0")


@pytest.mark.parametrize("bad", ["-1", "nan", "inf", "True", "1.5", "2:extra"])
def test_bad_taylor_degrees_rejected(bad):
    assert "Error:" in invoke("_symbolic_calculus", f"taylor:exp(x):x:0:{bad}")


@pytest.mark.parametrize("counts", [[4, 6, 4], [7, 21, 14], [1], [3, 3], [2, 5, 7, 3]])
def test_displayed_euler_arithmetic_equals_true_alternating_sum(counts):
    text = real.euler_characteristic_from_face_vector(counts)
    terms = re.findall(r"([+-]?\d+)·\(-1\)\^(\d+)", text)
    displayed = sum(int(c)*(-1)**int(power) for c, power in terms)
    expected = sum(c*(-1)**i for i, c in enumerate(counts))
    assert displayed == expected and f"result: χ = {expected}" in text


@pytest.mark.parametrize("start,end", [(4, 10), (5, 9), (5, 10), (7, 11), (6, 6)])
def test_goldbach_denominator_matches_independently_enumerated_finite_range(start, end):
    expected = len([n for n in range(start, end+1) if n >= 4 and n % 2 == 0])
    text = invoke("_number_theory_advanced", f"goldbach:{start}-{end}")
    assert f"Even numbers tested: {expected}" in text
    assert f"Verification rate: {expected}/{expected} (100.00%)" in text


@pytest.mark.parametrize("query", ["goldbach:5-5", "goldbach:10-4", "goldbach:2-3"])
def test_empty_goldbach_test_set_is_explicitly_rejected(query):
    assert "Error:" in invoke("_number_theory_advanced", query)
