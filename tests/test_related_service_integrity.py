"""Run production method bodies without booting optional models or API services.

AST extraction is limited to definitions; the real numerical methods run with
NumPy/SciPy. This does not substitute for full optional-service integration tests.
"""
import ast
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
PHYSICS = [f'atlas/app/domains/physics/{d}/quantum_algorithms_service.py' for d in ('services', 'quantum')]
ADVANCED = 'atlas/app/domains/astronomy/services/advanced_statistics_service.py'
MULTI = 'atlas/app/domains/astronomy/services/multiwavelength_analysis_service.py'
NEURAL = 'atlas/app/domains/neuroscience/services/neural_networks_service.py'

def method(path, name, **extra):
    tree = ast.parse((ROOT / path).read_text())
    nodes = [n for cls in tree.body if isinstance(cls, ast.ClassDef)
             for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    assert len(nodes) == 1
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), nodes[0]], type_ignores=[])
    ns = dict(np=np, stats=stats, HAS_SCIPY=True, datetime=datetime, QuantumError=RuntimeError,
              CorrelationAnalysis=SimpleNamespace, VariabilityCorrelation=SimpleNamespace)
    ns.update(extra)
    exec(compile(ast.fix_missing_locations(module), str(ROOT / path), 'exec'), ns)
    return ns[name]

@pytest.mark.parametrize('path', PHYSICS)
@pytest.mark.parametrize('name,args', [('_fallback_qaoa', (object(), 4, 2)), ('_fallback_vqe', (object(), 4))])
def test_missing_solver_never_fabricates_success(path, name, args, monkeypatch):
    def forbidden(*a, **kw):
        raise AssertionError('Random output is not a computation')
    monkeypatch.setattr(np.random, 'random', forbidden)
    monkeypatch.setattr(np.random, 'uniform', forbidden)
    result = method(path, name)(None, *args)
    assert result['success'] is False and result['status'] == 'unsupported'
    assert result['error']
    assert not {'optimal_value', 'ground_state_energy', 'optimal_parameters'} & result.keys()

@pytest.mark.parametrize('path', PHYSICS)
def test_classical_timing_does_not_establish_quantum_advantage(path):
    result = method(path, '_benchmark_classical_algorithm')(None, lambda n: n * n, 7)
    assert result['result'] == 49 and result['execution_time'] >= 0
    assert result['complexity_estimate'] is None
    assessment = method(path, '_assess_quantum_advantage')(None, {'circuit_depth': 1}, result)
    assert assessment['advantage_likely'] is False and assessment['advantage_verified'] is False

@pytest.mark.asyncio
async def test_hyperparameter_optimization_requires_an_evaluator():
    f = method(NEURAL, 'hyperparameter_optimization')
    with pytest.raises(NotImplementedError, match='training and validation'):
        await f(None, None, np.ones((5, 2)), np.ones(5), np.ones((5, 2)), np.ones(5))

@pytest.mark.parametrize('path,name,args', [
    (ADVANCED, '_analyze_correlations', (np.arange(10).reshape(5, 2), {})),
    (MULTI, '_analyze_variability_correlations', ({'a': list(enumerate(range(5))), 'b': list(enumerate(range(5)))}, {}))])
def test_no_scipy_never_substitutes_fixed_p_values(path, name, args):
    with pytest.raises(ImportError, match='SciPy'):
        method(path, name, HAS_SCIPY=False)(None, *args)

def test_correlation_known_oracles_and_distinct_statistics():
    f = method(ADVANCED, '_analyze_correlations')
    x = np.arange(5)
    answer = f(None, np.column_stack((x, x * x)), {})
    assert answer.pearson_r == pytest.approx(np.sqrt(80 / 87))
    assert answer.spearman_rho == pytest.approx(1)
    assert answer.kendall_tau == pytest.approx(1)
    assert answer.kendall_p_value == pytest.approx(1 / 60)
    zero = f(None, np.column_stack(([-2, -1, 0, 1, 2], [2, -1, -2, -1, 2])), {})
    assert zero.pearson_r == pytest.approx(0, abs=1e-15)
    assert zero.pearson_p_value == pytest.approx(1)

@pytest.mark.parametrize('data', [np.ones((5, 2)), [[0, 1], [1, 2]], [[0, 1], [1, 2], [np.nan, 3]], [[0, 1], [1, 2], [2, np.inf]]])
def test_invalid_correlation_data_is_rejected(data):
    with pytest.raises(ValueError):
        method(ADVANCED, '_analyze_correlations')(None, data, {})

def test_variability_aligns_exact_timestamps_not_input_order():
    x = [(i, i) for i in range(5)]
    y = [(i, 10 - 2 * i) for i in reversed(range(5))]
    answer = method(MULTI, '_analyze_variability_correlations')(None, {'a': x, 'b': y}, {})
    assert len(answer) == 1
    assert answer[0].correlation_coefficient == pytest.approx(-1)
    assert answer[0].correlation_p_value < 1e-20
    assert answer[0].variability_amplitude_ratio == pytest.approx(2)

@pytest.mark.parametrize('kind', ['duplicate', 'constant', 'nan'])
def test_ambiguous_or_undefined_variability_rejected(kind):
    x = [(i, i) for i in range(5)]
    if kind == 'duplicate': x.append((0, 99))
    if kind == 'constant': x = [(i, 1) for i in range(5)]
    if kind == 'nan': x[0] = (0, np.nan)
    with pytest.raises(ValueError):
        method(MULTI, '_analyze_variability_correlations')(None, {'a': x, 'b': [(i, i) for i in range(5)]}, {})

def test_too_few_shared_timestamps_has_no_result():
    f = method(MULTI, '_analyze_variability_correlations')
    assert f(None, {'a': [(i, i) for i in range(4)], 'b': [(i, i) for i in range(5)]}, {}) == []


@pytest.mark.parametrize('bad', [(0.2, 1.01), (float('nan'), 0.5)])
def test_invalid_backend_statistics_are_not_clipped_into_validity(bad):
    fake = SimpleNamespace(pearsonr=lambda x, y: bad, spearmanr=lambda x, y: bad, kendalltau=lambda x, y: bad)
    with pytest.raises(ValueError, match='undefined'):
        method(ADVANCED, '_analyze_correlations', stats=fake)(None, np.arange(10).reshape(5, 2), {})
