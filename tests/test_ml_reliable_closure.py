"""Regression tests for real failure modes from the previous native campaign."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

pytest.importorskip('torch')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'atlas'))
from app import ml_architecture_lab as lab
from app.ml_evolution_graph import SEED_GRAPH, architecture_profile, build_graph, random_graphs
from core.ml_study_context import laboratory_context, unknown_experiment_references
from core.ml_study_summary import check_ml_summary


@pytest.mark.parametrize('architecture', [SEED_GRAPH, *random_graphs(9293, 4)])
def test_static_macs_match_independent_torch_forward_hooks(architecture):
    import torch
    torch.set_num_threads(1)
    model = build_graph(architecture)
    counted = []
    def hook(module, inputs, output):
        if isinstance(module, torch.nn.Conv2d):
            counted.append(output.numel() * module.in_channels // module.groups * module.kernel_size[0] * module.kernel_size[1])
        else:
            counted.append(output.numel() * module.in_features)
    for module in model.modules():
        if isinstance(module, (torch.nn.Conv2d, torch.nn.Linear)):
            module.register_forward_hook(hook)
    with torch.no_grad():
        model(torch.zeros(1, 784))
    assert sum(counted) == architecture_profile(architecture)['conv_linear_macs_per_image']
    assert sum(counted) <= 12_000_000


def test_floor_geometry_and_expensive_small_parameter_graph():
    a = copy.deepcopy(SEED_GRAPH)
    assert [n['output_side'] for n in architecture_profile(a)['nodes']] == [7, 3]
    for node in a['nodes']:
        node.update(channels=64, pool=False, op='conv5')
    assert not architecture_profile(a)['within_compute_budget']
    with pytest.raises(ValueError, match='MACs'):
        build_graph(a)


def test_incomplete_summary_requires_exact_measured_terminal_state():
    q = {'status': 'incomplete', 'test_accuracy': None, 'random_screenings_completed': 36,
         'random_confirmations_completed': 4, 'novelty_claimed': False}
    final = {'status': 'incomplete', 'quantitative_summary': q}
    result = check_ml_summary({'quantitative_summary': q}, final, True)
    assert result['passed'] and result['research_status'] == 'incomplete'
    assert not check_ml_summary({'quantitative_summary': {**q, 'random_screenings_completed': 0}}, final, True)['passed']
    assert not check_ml_summary({'quantitative_summary': {**q, 'test_accuracy': .9}}, final, True)['passed']
    assert not check_ml_summary({'quantitative_summary': q}, final, False)['passed']


def test_unknown_nested_reference_cannot_escape_by_using_action_details():
    thought = {'session_summary': {'experiment_ids': ['real']},
               'action_details': {'experiment_ids': ['fabricated']}}
    assert unknown_experiment_references(thought, ['real']) == ['fabricated']


def test_worker_receives_deadline(monkeypatch):
    from core.atlas_tools import _build_atlas_subprocess_env
    monkeypatch.setenv('AMY_ML_DEADLINE_UNIX', '1900000000')
    assert _build_atlas_subprocess_env()['AMY_ML_DEADLINE_UNIX'] == '1900000000'


def test_worker_receives_code_protocol(monkeypatch):
    from core.atlas_tools import _build_atlas_subprocess_env
    monkeypatch.setenv('AMY_ML_CODE_PROTOCOL', 'pilot-v1')
    assert _build_atlas_subprocess_env()['AMY_ML_CODE_PROTOCOL'] == 'pilot-v1'


def test_worker_receives_private_atlas_key_path(monkeypatch):
    from core.atlas_tools import _build_atlas_subprocess_env
    monkeypatch.setenv('ATLAS_RUNTIME_KEY_PATH', '/tmp/amy-private/key')
    assert _build_atlas_subprocess_env()['ATLAS_RUNTIME_KEY_PATH'] == '/tmp/amy-private/key'


@pytest.mark.skipif(not os.getenv('AMY_ML_DATA_ROOT'), reason='requires official archives')
def test_interrupted_real_training_is_retained_sealed_and_not_repeated(tmp_path, monkeypatch):
    lab.execute({'operation': 'status'}, tmp_path)
    monkeypatch.setitem(lab.PROTOCOL, 'confirm_epochs', 1)
    # Match the reduced test protocol before starting a real training job.
    lab.write_json(tmp_path / 'protocol.json', lab.PROTOCOL)
    original = lab.train_seed
    calls = []
    def interrupted(*args, **kwargs):
        calls.append(args[1])
        if len(calls) == 2:
            raise KeyboardInterrupt('simulated worker termination after first saved seed')
        return original(*args, **kwargs)
    monkeypatch.setattr(lab, 'train_seed', interrupted)
    with pytest.raises(KeyboardInterrupt):
        lab.execute({'operation': 'baseline'}, tmp_path)
    assert (tmp_path / 'trials/baseline-mlp/weights-17.npz').exists()
    terminal = lab.execute({'operation': 'status'}, tmp_path)
    assert terminal['status'] == 'incomplete' and terminal['quantitative_summary']['test_accuracy'] is None
    assert not list(tmp_path.rglob('test-*.npz'))
    seal = lab.read_json(tmp_path / 'partial-seal.json')
    assert all(lab.digest(tmp_path / name) == sha for name, sha in seal['files'].items())
    before = lab.digest(tmp_path / 'partial-seal.json')
    assert lab.execute({'operation': 'baseline'}, tmp_path)['status'] == 'incomplete'
    assert calls == [17, 29] and lab.digest(tmp_path / 'partial-seal.json') == before
    context = laboratory_context(tmp_path)
    assert context['phase'] == 'aborted' and context['pending_trial']['id'] == 'baseline-mlp'
    assert context['terminal_quantitative_summary'] == terminal['quantitative_summary']
    import importlib.util
    path = Path(__file__).resolve().parents[1] / 'scripts/verify/verify_ml_architecture_lab.py'
    spec = importlib.util.spec_from_file_location('partial_verifier', path)
    verifier = importlib.util.module_from_spec(spec); spec.loader.exec_module(verifier)
    checked = verifier.verify(tmp_path)
    assert checked['passed'] and checked['research_status'] == 'incomplete', checked
    assert checked['prediction_replays'] == 1
    (tmp_path / 'terminal.json').write_text('{}')
    assert not verifier.verify(tmp_path)['passed']


@pytest.mark.skipif(not os.getenv('AMY_ML_DATA_ROOT'), reason='requires official archives')
def test_reserved_control_budget_stops_incomplete_search_honestly(tmp_path, monkeypatch):
    import time
    lab.execute({'operation': 'status'}, tmp_path)
    monkeypatch.setenv('AMY_ML_DEADLINE_UNIX', str(time.time() + 100))
    terminal = lab.execute({'operation': 'baseline'}, tmp_path)
    assert terminal['status'] == 'incomplete'
    assert terminal['quantitative_summary']['successful_screenings'] == 0
    assert not list(tmp_path.rglob('weights-*.npz'))
