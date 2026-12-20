import copy
import json
import random
import sys
from pathlib import Path

import pytest

torch = pytest.importorskip('torch')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'atlas'))
from app import ml_portfolio_policy as policy
from app.ml_evolution_graph import SEED_GRAPH, build_graph


def profile(topology='fixed', cap=250000):
    return dict(schema=policy.SCHEMA, arm_id='fixed', replicate=1,
                literature_enabled=False, topology=topology,
                anchor=copy.deepcopy(SEED_GRAPH), max_parameters=cap,
                random_seed=1234, promotion_screening_thresholds=[12,12,24,24,36,36],
                control_reserve_seconds=18000)


def test_optional_strict_json_profile(tmp_path, monkeypatch):
    monkeypatch.delenv('AMY_ML_PROFILE_PATH', raising=False)
    assert policy.load_profile() is None
    path = tmp_path / 'profile.json'
    monkeypatch.setenv('AMY_ML_PROFILE_PATH', str(path))
    p = profile()
    path.write_text(json.dumps(p))
    assert policy.load_profile() == p
    p['unexpected'] = True
    path.write_text(json.dumps(p))
    with pytest.raises(ValueError, match='exactly'):
        policy.load_profile()
    path.write_text('{"schema":1,"schema":2}')
    with pytest.raises(ValueError, match='duplicate'):
        policy.load_profile()


@pytest.mark.parametrize('key,value', [('replicate', True), ('replicate', 0),
    ('max_parameters', 250001), ('literature_enabled', 'false'),
    ('random_seed', -1), ('control_reserve_seconds', 17999),
    ('promotion_screening_thresholds', [1,2,3,4,5,6]), ('topology', 'anything')])
def test_invalid_profile(key, value):
    p = profile(); p[key] = value
    with pytest.raises(ValueError):
        policy.check_candidate(SEED_GRAPH, p)


@pytest.mark.parametrize('change', ['pool', 'merge', 'inputs', 'node_count'])
def test_fixed_topology_rejected(change):
    anchor = copy.deepcopy(SEED_GRAPH)
    anchor['nodes'][1]['inputs'] = [-1, 0]
    p = profile(); p['anchor'] = anchor
    a = copy.deepcopy(anchor)
    if change == 'pool':
        a['nodes'][1]['pool'] = False
    if change == 'merge':
        a['nodes'][1]['merge'] = 'concat'
    if change == 'inputs':
        a['nodes'][1]['inputs'] = [0]
    if change == 'node_count':
        a['nodes'].append(dict(inputs=[1], merge='add', op='pointwise', channels=8, pool=False))
    with pytest.raises(ValueError, match='fixed topology'):
        policy.check_candidate(a, p)


def test_allowed_axes_and_parameter_cap():
    a = copy.deepcopy(SEED_GRAPH)
    a.update(stem=8, activation='gelu', norm=False, dropout=.2, head='avg')
    for node in a['nodes']:
        node.update(op='sep3', channels=8)
    assert policy.check_candidate(a, profile(cap=2000)) == a
    with pytest.raises(ValueError, match='parameter cap'):
        policy.check_candidate(SEED_GRAPH, profile(cap=2000))
    bad = copy.deepcopy(a); bad['nodes'][0]['channels'] = True
    with pytest.raises(ValueError, match='channels'):
        policy.check_candidate(bad, profile())


@pytest.mark.parametrize('topology', ['open', 'fixed'])
def test_controls_deterministic_unique_admissible_and_rng_preserved(topology):
    p = profile(topology, cap=20000)
    torch.manual_seed(42)
    before = torch.get_rng_state().clone()
    python_before = random.getstate()
    a = policy.random_candidates(81, 5, p)
    assert torch.equal(before, torch.get_rng_state())
    assert random.getstate() == python_before
    assert a == policy.random_candidates(81, 5, p)
    assert a != policy.random_candidates(82, 5, p)
    assert len({json.dumps(x, sort_keys=True) for x in a}) == 5
    for x in a:
        assert policy.check_candidate(x, p) == x
        assert sum(w.numel() for w in build_graph(x).parameters()) <= 20000
        if topology == 'fixed':
            for node, anchor in zip(x['nodes'], p['anchor']['nodes']):
                assert all(node[k] == anchor[k] for k in ('inputs','merge','pool'))


def test_promotion_checkpoints_and_six_slot_limit():
    p = profile()
    for completed, required in enumerate([12,12,24,24,36,36]):
        with pytest.raises(ValueError, match='premature'):
            policy.check_promotion(required - 1, completed, p)
        assert policy.check_promotion(required, completed, p) is None
    with pytest.raises(ValueError, match='six'):
        policy.check_promotion(48, 6, p)
    assert policy.check_promotion(0, 0, None) is None


def test_bounded_rejection_does_not_silently_return_short_controls(monkeypatch):
    calls = []
    def reject(a, p):
        calls.append(1)
        raise ValueError('infeasible cap')
    monkeypatch.setattr(policy, 'check_candidate', reject)
    with pytest.raises(ValueError, match='attempt limit'):
        policy.random_candidates(81, 1, profile())
    assert len(calls) == 5000


def test_mac_budget_and_dead_nodes_rejected():
    a = copy.deepcopy(SEED_GRAPH)
    a['nodes'][0].update(op='conv5', channels=64, pool=False)
    with pytest.raises(ValueError, match='12000000'):
        policy.check_candidate(a, profile('open'))
    dead = copy.deepcopy(SEED_GRAPH)
    dead['nodes'][1]['inputs'] = [-1]
    with pytest.raises(ValueError, match='dead nodes'):
        policy.check_candidate(dead, profile('open'))


def test_candidate_check_preserves_torch_rng_and_input():
    a = copy.deepcopy(SEED_GRAPH)
    before = torch.get_rng_state().clone()
    checked = policy.check_candidate(a, profile())
    assert torch.equal(before, torch.get_rng_state())
    assert a == SEED_GRAPH
    checked['nodes'][0]['channels'] = 8
    assert a == SEED_GRAPH
