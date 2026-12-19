"""Production EEG/climate contracts from isolated operator QA, without models.

Load the complete current production module bodies. Only app-level imports of
BaseService and the CSV utilities are replaced: BaseService is an explicit
logging/startup double, while the CSV functions come from the real production
data_utils module. No numerical producer function is mocked or copied here.
"""
from __future__ import annotations

import ast
import asyncio
import csv
import json
from pathlib import Path
import sys
import types

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[1]
NEURO = 'atlas/app/domains/neuroscience/services/neuroscience_light_service.py'
CLIMATE = 'atlas/app/domains/climate/services/climate_evidence_service.py'
DATA = 'atlas/app/domains/climate/data_utils.py'
METHODS = ['analyze_eeg_bandpowers', 'connectivity_by_band']


@pytest.fixture
def services(monkeypatch):
    class BaseService:
        def __init__(self, *args, **kwargs):
            pass

    def load(relative, bindings):
        path = ROOT / relative
        tree = ast.parse(path.read_text())
        tree.body = [node for node in tree.body if not (
            isinstance(node, ast.ImportFrom) and (node.module or '').startswith('app.'))]
        module = types.ModuleType('_contract_' + path.stem)
        module.__file__ = str(path)
        module.__dict__.update(bindings)
        monkeypatch.setitem(sys.modules, module.__name__, module)
        exec(compile(tree, str(path), 'exec'), module.__dict__)
        return module

    data = load(DATA, {})
    neuro = load(NEURO, {'BaseService': BaseService})
    climate = load(CLIMATE, {'BaseService': BaseService,
                           'resolve_gistemp_path': data.resolve_gistemp_path,
                           'load_gistemp_dataset': data.load_gistemp_dataset})
    return neuro.NeuroscienceLightService, climate.ClimateEvidenceService


def explicit_error(result):
    assert isinstance(result, dict)
    assert result.get('success') is False
    assert isinstance(result.get('error'), str) and result['error']
    json.dumps(result, allow_nan=False)


def climate_fixture(tmp_path, rows):
    path = tmp_path / 'synthetic_gistemp.csv'
    with path.open('w', newline='') as stream:
        stream.write('SYNTHETIC TEST DATA ONLY\n')
        writer = csv.writer(stream)
        writer.writerow(['Year', 'J-D'])
        writer.writerows(rows)
    return path


@pytest.mark.parametrize('amplitude,fs,n', [
    (1, 1000, 4000), (2, 1000, 4000), (1, 250, 1001),
    (1, 500, 2001), (0.5, 250, 1001),
])
def test_sinusoid_absolute_power_and_sampling_binding(services, amplitude, fs, n):
    signal = amplitude * np.sin(2 * np.pi * 10 * np.arange(n) / fs)
    result = asyncio.run(services[0](fs).process_request({
        'operation': 'analyze_eeg', 'data': [signal.tolist()]}))
    # Analytic mean-square power of a sinusoid; independent of FFT convention.
    assert result['channel_bandpowers'][0]['alpha'] == pytest.approx(amplitude**2 / 2, abs=1e-5)
    assert result['channel_bandpowers'][0]['alpha_rel'] > 0.999
    assert (result['sampling_rate_hz'], result['n_samples'], result['n_channels']) == (fs, n, 1)
    json.dumps(result, allow_nan=False)


def test_odd_last_positive_frequency_bin_matches_independent_periodogram(services):
    from scipy.signal import periodogram
    fs, n = 100, 101
    signal = np.sin(2 * np.pi * 50 * np.arange(n) / n)
    frequencies, density = periodogram(signal, fs=fs, window=np.hanning(n),
                                      detrend=False, scaling='density')
    selected = (frequencies >= 40) & (frequencies <= 50)
    reference = np.trapezoid(density[selected], frequencies[selected])
    observed = services[0](fs)._bandpower_fft(signal, [40, 50])
    assert observed == pytest.approx(reference, abs=1e-8)


@pytest.mark.parametrize('sign,n', [(1, 1000), (-1, 1000), (1, 4000), (-1, 4000)])
def test_identical_and_opposite_channels_have_unit_correlation(services, sign, n):
    signal = np.sin(2 * np.pi * 10 * np.arange(n) / 1000)
    result = asyncio.run(services[0]().connectivity_by_band([signal.tolist(), (sign*signal).tolist()]))
    # Correlation is invariant to duplication length, unlike an extra 1/N factor.
    assert np.asarray(result['matrices']['alpha']) == pytest.approx(np.array([[1, sign], [sign, 1]]), abs=1e-8)
    assert result['n_channels'] == 2 and result['n_samples'] == n
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize('n', [3, 1000])
def test_zero_signal_and_minimum_accepted_length_are_finite(services, n):
    result = asyncio.run(services[0]().analyze_eeg_bandpowers([[0]*n]))
    for band in ('delta', 'theta', 'alpha', 'beta', 'gamma'):
        assert result['channel_bandpowers'][0][band] == 0
    assert result['n_samples'] == n
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize('method', METHODS)
@pytest.mark.parametrize('bad', [float('nan'), float('inf'), 'NaN', '-Inf'])
def test_nonfinite_samples_are_explicitly_rejected(services, method, bad):
    values = [[0, bad, 1, 0], [1, 0, 1, 0]]
    explicit_error(asyncio.run(getattr(services[0](), method)(values)))


@pytest.mark.parametrize('method,data', [
    (METHODS[0], []), (METHODS[0], [0, 1, 0]), (METHODS[0], [[]]),
    (METHODS[0], [[0, 1]]), (METHODS[0], [[0, 1, 0], [1, 0]]),
    (METHODS[1], []), (METHODS[1], [[0, 1, 0]]),
    (METHODS[1], [[0, 1], [1, 0]]), (METHODS[1], [[0, 1, 0], [0, 1]]),
])
def test_invalid_dimensions_channels_and_short_records_are_rejected(services, method, data):
    explicit_error(asyncio.run(getattr(services[0](), method)(data)))


@pytest.mark.parametrize('method', METHODS)
@pytest.mark.parametrize('fs', [0, -1, float('nan'), float('inf'), float('-inf')])
def test_invalid_sampling_rates_return_async_errors(services, method, fs):
    explicit_error(asyncio.run(getattr(services[0](fs), method)([[0, 1, 0], [1, 0, 1]])))


@pytest.mark.parametrize('shape,reverse,expected_delta,expected_support', [
    ('flat', False, 0, 0.5), ('flat', True, 0, 0.5),
    ('step', False, 1, 0.833), ('step', True, 1, 0.833),
])
def test_climate_chronology_and_original_numeric_contract(services, tmp_path, shape, reverse,
                                                         expected_delta, expected_support):
    rows = [(1900+i, int(shape == 'step' and i >= 30)) for i in range(60)]
    if reverse:
        rows.reverse()
    result = asyncio.run(services[1](climate_fixture(tmp_path, rows)).process_request({'action':'climate_evidence'}))
    assert result['success'] is True
    assert result['analysis']['delta'] == expected_delta
    assert result['support_score'] == expected_support
    assert result['coverage'] == 1
    assert result['analysis']['overlap_years'] == 0
    assert result['analysis']['comparison_windows_disjoint'] is True


@pytest.mark.parametrize('values', [(0, 0), (0, 1), (1, 0), ('***', 0)])
def test_duplicate_years_rejected_before_period_comparison(services, tmp_path, values):
    rows = [(2000, value) for value in values]
    result = asyncio.run(services[1](climate_fixture(tmp_path, rows)).process_request({'action':'climate_evidence'}))
    explicit_error(result)
    assert 'Duplicate Year' in result['error']


@pytest.mark.parametrize('value', ['***', 'NaN', 'Inf', '-Inf'])
def test_no_finite_annual_evidence_is_not_success(services, tmp_path, value):
    rows = [(1900+i, value) for i in range(60)]
    result = asyncio.run(services[1](climate_fixture(tmp_path, rows)).process_request({'action':'climate_evidence'}))
    explicit_error(result)


@pytest.mark.parametrize('n,coverage,overlap', [
    (10, 0.333, list(range(1900, 1910))), (30, 1, list(range(1900, 1930))),
    (45, 1, list(range(1915, 1930))), (60, 1, []),
])
def test_overlap_is_disclosed_without_changing_coverage_formula(services, tmp_path, n, coverage, overlap):
    result = asyncio.run(services[1](climate_fixture(tmp_path, [(1900+i, 1) for i in range(n)]))
                         .process_request({'action':'climate_evidence'}))
    assert result['success'] is True  # Do not impose a new 60-observation minimum.
    assert result['coverage'] == coverage
    assert result['support_score'] == 0.5
    assert result['analysis']['avg_recent'] == result['analysis']['avg_baseline'] == 1
    assert result['analysis']['delta'] == 0
    assert result['analysis']['overlap_years'] == len(overlap)
    assert result['analysis']['overlap_year_values'] == overlap
    assert result['analysis']['comparison_windows_disjoint'] is (not overlap)
    assert 'not coverage of two independent periods' in result['analysis']['coverage_scope']


def test_coverage_counts_finite_observations_not_calendar_span(services, tmp_path):
    rows = [(1900, 0), (1901, 'NaN'), (1910, 2), (2000, 'Inf')]
    result = asyncio.run(services[1](climate_fixture(tmp_path, rows)).process_request({'action':'climate_evidence'}))
    assert result['success'] is True
    assert result['coverage'] == 0.067  # Two usable observations out of thirty.
    assert result['analysis']['window_years'] == 2
    assert result['analysis']['avg_recent'] == result['analysis']['avg_baseline'] == 1
    assert result['analysis']['overlap_year_values'] == [1900, 1910]
