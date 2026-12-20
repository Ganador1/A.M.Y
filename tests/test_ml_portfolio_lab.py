"""Portfolio integration: real tiny training, policy barriers and CPU admission."""
import copy
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time

import numpy as np
import pytest

pytest.importorskip('torch')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'atlas'))
from app import ml_architecture_lab as lab
from app import ml_portfolio_policy as policy
from app.ml_evolution_graph import SEED_GRAPH


def profile():
    anchor = copy.deepcopy(SEED_GRAPH)
    for node in anchor['nodes']:
        node.update(channels=8, op='sep3')
    return dict(schema=policy.SCHEMA, arm_id='fixed-efficient', replicate=1,
                literature_enabled=False, topology='fixed', anchor=anchor,
                max_parameters=20000, random_seed=123,
                promotion_screening_thresholds=[12,12,24,24,36,36],
                control_reserve_seconds=18000)


@pytest.fixture
def tiny_portfolio(monkeypatch):
    p = profile()
    monkeypatch.delenv('AMY_ML_DEADLINE_UNIX', raising=False)
    monkeypatch.delenv('AMY_ML_TRAINING_SLOT_ROOT', raising=False)
    monkeypatch.setattr(lab, 'PORTFOLIO_PROFILE', p)
    monkeypatch.setattr(lab, 'SCHEMA', 'amy.ml_architecture_lab.v5')
    monkeypatch.setattr(lab, 'SEED_GRAPH', p['anchor'])
    monkeypatch.setattr(lab, 'random_graphs', lambda seed, count: policy.random_candidates(seed, count, p))
    protocol = {**lab.PROTOCOL, 'schema':lab.SCHEMA, 'portfolio_profile':p,
                'random_seed':p['random_seed'], 'control_reserve_seconds':18000,
                'promotion_screening_thresholds':p['promotion_screening_thresholds'],
                'min_trials':36, 'max_trials':36, 'promotions':6,
                'screen_epochs':1, 'confirm_epochs':1, 'seeds':[17], 'screen_seeds':[17],
                'train':40, 'screen_train':20, 'validation':20, 'test':20}
    monkeypatch.setattr(lab, 'PROTOCOL', protocol)
    x = np.random.default_rng(18).random((80,784), dtype=np.float32)
    y = np.arange(80, dtype=np.int64) % 10
    data = (x,y,np.arange(40),np.arange(40,60),np.arange(60,80))
    monkeypatch.setattr(lab, 'dataset', lambda: data)
    monkeypatch.setattr(lab, 'screen_indices', lambda: np.arange(20))
    monkeypatch.setattr(lab, 'source_manifest', lambda: {'fixture':'synthetic; not scientific evidence'})
    monkeypatch.setattr(lab, 'origin_indices', lambda: {'fixture':True})
    return p


def test_import_profile_propagates_into_frozen_protocol(tmp_path):
    p = profile(); path = tmp_path / 'profile.json'; path.write_text(json.dumps(p))
    env = dict(os.environ, PYTHONPATH=str(ROOT/'atlas'), AMY_ML_PROFILE_PATH=str(path))
    command = ('import json,io,contextlib\nwith contextlib.redirect_stdout(io.StringIO()):\n from app import ml_architecture_lab as m\n'
               'print(json.dumps([m.SCHEMA,m.PROTOCOL,m.SEED_GRAPH]))')
    output = subprocess.run([sys.executable, '-B', '-c', command], env=env,
                            check=True, capture_output=True, text=True, timeout=30)
    schema, protocol, anchor = json.loads(output.stdout)
    assert schema == 'amy.ml_architecture_lab.v5'
    assert protocol['portfolio_profile'] == p and anchor == p['anchor']
    assert protocol['random_seed'] == 123 and protocol['control_reserve_seconds'] == 18000
    assert protocol['max_trials'] == 40


def test_real_complete_fixed_efficient_campaign_and_cached_gate(tmp_path, tiny_portfolio):
    p = tiny_portfolio
    lab.execute({'operation':'baseline'}, tmp_path)
    assert lab.read_json(tmp_path/'protocol.json')['portfolio_profile'] == p
    candidates = policy.random_candidates(811,36,p)
    promoted = []
    for n, a in enumerate(candidates,1):
        identifier = f'adaptive-{n:02}'
        parents = ['seed-graph'] if n == 1 else [f'adaptive-{n-1:02}']
        lab.execute({'operation':'evaluate','architecture':a,'rationale':'fixture mutation','parents':parents},tmp_path)
        if n in (1,13,25):
            with pytest.raises(ValueError,match='premature promotion'):
                lab.execute({'operation':'promote','id':identifier,'rationale':'premature fixture'},tmp_path)
        if n in (12,24,36):
            for i in (n-1,n):
                key = f'adaptive-{i:02}'
                lab.execute({'operation':'promote','id':key,'rationale':'fixture confirmation'},tmp_path)
                promoted.append(key)
        if n in (13,25):
            # The next new slot is gated, but returning an existing result must work.
            assert lab.execute({'operation':'promote','id':promoted[0],'rationale':'repeat'},tmp_path)['cached']
    assert not list(tmp_path.rglob('test-*.npz'))
    bad = copy.deepcopy(candidates[0]); bad['nodes'][0]['pool'] = False
    with pytest.raises(ValueError,match='fixed topology'):
        lab.execute({'operation':'evaluate','architecture':bad,'rationale':'bad','parents':[]},tmp_path)
    locked = lab.execute({'operation':'finalize'},tmp_path)
    assert locked['status'] == 'selection_locked'
    designs = lab.read_json(tmp_path/'random-designs.json')
    assert designs == policy.random_candidates(p['random_seed'],36,p)
    for a in candidates + designs:
        assert policy.check_candidate(a,p) == a
    for i in range(42):
        result = lab.execute({'operation':'advance'},tmp_path)
        assert result['trial']['parameters'] <= p['max_parameters']
        assert not list(tmp_path.rglob('test-*.npz'))
    final = lab.execute({'operation':'advance'},tmp_path)
    assert final['status'] == 'completed'
    assert len(list(tmp_path.rglob('test-*.npz'))) == 4
    state = lab.read_json(tmp_path/'state.json')
    assert len(state['promotions']) == 6 and state['phase'] == 'finalized'
    seal = lab.read_json(tmp_path/'seal.json')
    assert all(lab.digest(tmp_path/name) == sha for name,sha in seal['files'].items())


def test_profile_incomplete_retains_real_training_and_never_restarts(tmp_path,tiny_portfolio,monkeypatch):
    monkeypatch.setitem(lab.PROTOCOL,'seeds',[17,29])
    original = lab.train_seed
    calls = []
    def interrupted(*args,**kwargs):
        calls.append(args[1])
        if len(calls) == 2:
            raise KeyboardInterrupt('fixture worker death')
        return original(*args,**kwargs)
    monkeypatch.setattr(lab,'train_seed',interrupted)
    with pytest.raises(KeyboardInterrupt):
        lab.execute({'operation':'baseline'},tmp_path)
    assert (tmp_path/'trials/baseline-mlp/weights-17.npz').is_file()
    terminal = lab.execute({'operation':'status'},tmp_path)
    assert terminal['status'] == 'incomplete'
    assert terminal['quantitative_summary']['test_accuracy'] is None
    seal_hash = lab.digest(tmp_path/'partial-seal.json')
    assert lab.execute({'operation':'baseline'},tmp_path)['status'] == 'incomplete'
    assert calls == [17,29] and lab.digest(tmp_path/'partial-seal.json') == seal_hash


def test_three_training_slots_and_kernel_release_after_process_failure(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT/'atlas'), AMY_ML_TRAINING_SLOT_ROOT=str(tmp_path),
               AMY_ML_TRAINING_SLOTS='3', AMY_ML_DEADLINE_UNIX=str(time.time()+600))
    code = ('import io,contextlib,sys\nwith contextlib.redirect_stdout(io.StringIO()):\n from app.ml_training_slots import training_slot\n'
            'with training_slot():\n print("acquired",flush=True)\n sys.stdin.readline()\n')
    processes = []
    def start():
        proc = subprocess.Popen([sys.executable,'-B','-c',code],env=env,stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        processes.append(proc)
        return proc
    def acquired(proc):
        assert select.select([proc.stdout],[],[],10)[0], 'training admission timed out'
        assert proc.stdout.readline().strip() == 'acquired'
    try:
        for _ in range(3):
            acquired(start())
        fourth = start()
        assert not select.select([fourth.stdout],[],[],.75)[0]
        assert fourth.poll() is None
        processes[0].kill(); processes[0].wait(timeout=5)
        acquired(fourth)
        rows = [json.loads(line) for line in (tmp_path/'events.jsonl').read_text().splitlines()]
        first_three = [row for row in rows if row['event'] == 'acquired'][:3]
        assert len({row['slot'] for row in first_three}) == 3
        fourth_row = [row for row in rows if row['event'] == 'acquired'][-1]
        killed_slot = next(row['slot'] for row in first_three if row['pid'] == processes[0].pid)
        assert fourth_row['pid'] == fourth.pid and fourth_row['slot'] == killed_slot
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
            proc.communicate(timeout=5)
