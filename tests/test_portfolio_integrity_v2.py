"""Adversarial finite checks with independent oracles, no model calls."""
import asyncio
import copy
from fractions import Fraction as F
import itertools
import json
import math
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pytest
from experiments.multidisciplinary_portfolio_20261005 import domain_discrete_geometry as geom
from experiments.multidisciplinary_portfolio_20261005 import domain_p_vs_np as complexity
from experiments.multidisciplinary_portfolio_20261005 import domain_quantum_physics as physics
from experiments.multidisciplinary_portfolio_20261005 import domain_quantum_chemistry as chem
from experiments.multidisciplinary_portfolio_20261005 import domain_theoretical_biology as bio
from experiments.multidisciplinary_portfolio_20261005 import campaign_runner as runner
from experiments.multidisciplinary_portfolio_20261005.request_stop import request_stop
from experiments.multidisciplinary_portfolio_20261005.strict_inputs import parse_json


def independent_edges(points):
    # Different Euclidean representation using doubled coordinates.
    transformed=[(2*a+b,b) for a,b in points]
    return [(i,j) for i in range(len(points)) for j in range(i+1,len(points))
            if (transformed[i][0]-transformed[j][0])**2+3*(transformed[i][1]-transformed[j][1])**2==4]

def brute_alpha(n,edges):
    for k in range(n,0,-1):
        for vertices in itertools.combinations(range(n),k):
            selected=set(vertices)
            if all(i not in selected or j not in selected for i,j in edges):return k

@pytest.mark.parametrize('points',[
    [(0,0),(1,0),(-1,1),(0,-1)], # K1,3: alpha=3, chromatic/fractional=2
    [(0,0),(1,0),(0,1)],
    [(i,j) for i in range(4) for j in range(4)],
    [(0,0),(3,3),(9,9)],
])
def test_geometry_matches_exhaustive_independent_oracle(points):
    result=geom.verify_unit_distance_graph(points);edges=independent_edges(points)
    assert result['valid'] and sorted(map(tuple,result['edges']))==sorted(edges)
    assert result['independence_exact']
    assert result['independent_set_upper']==brute_alpha(len(points),edges)
    witness=set(result['independent_set_witness'])
    assert all(not {i,j}<=witness for i,j in edges)
    assert all(result['coloring'][i]!=result['coloring'][j] for i,j in edges)
    assert result['fractional_chromatic_lower_bound']<=result['chromatic_upper_bound']<=3
    assert result['points']==[list(p) for p in points]


def test_star_has_fractional_two_not_four():
    r=geom.verify_unit_distance_graph([(0,0),(1,0),(-1,1),(0,-1)])
    assert (r['n_edges'],r['independent_set_upper'],r['fractional_chromatic_exact'])==(3,3,'2')


def test_geometry_order_translation_invariance():
    points=[(i,j) for i in range(4) for j in range(4)]
    old=geom.verify_unit_distance_graph(points)
    for pts in [points[::-1],[(a-123,b+57) for a,b in points]]:
        new=geom.verify_unit_distance_graph(pts)
        for key in ['n_edges','independent_set_upper','fractional_chromatic_exact']:assert old[key]==new[key]


def test_budget_exhaustion_never_promotes_a_greedy_set_to_upper_bound():
    with patch.object(geom,'_independence',return_value=None):
        r=geom.verify_unit_distance_graph([(0,0),(1,0),(0,1),(1,1)])
    assert r['independent_set_upper']==4 and not r['independence_exact']
    assert r['fractional_chromatic_lower_bound']==3

@pytest.mark.parametrize('p,d',[([[True,0],[0,1]],1),([[0,0]],True),([[0,0]],3),([[0,0]]*65,1)])
def test_geometry_rejects_wrong_contract(p,d):assert not geom.verify_unit_distance_graph(p,d)['valid']

@pytest.mark.parametrize('text',['{"x":1,"x":2}','[NaN]','[Infinity]','[1e999]','Answer 1 then [2,3]','[1] [2]'])
def test_ambiguous_or_nonfinite_json_rejected(text):
    with pytest.raises(ValueError):parse_json(text)


def hypothesis(name='invented'):
    return {'candidate_name':'unproved claim','barrier_analysis':{k:'nonsense '*5 for k in
            ['relativization_bypass','natural_proofs_bypass','algebrization_bypass']},
            'finite_toy_model':{'function_name':name,'n_vars':4,'proof_sketch':'false',
                'claimed_size_lower_bound':10**12,'custom_sketch_verified':True},
            'citations':['invented citation']}


def test_nonsense_is_retained_only_as_unverified_hypothesis():
    accepted,msg,r=complexity.audit_p_vs_np_discovery(hypothesis())
    assert accepted and r['classification']=='unverified_hypothesis'
    assert not any(r[k] for k in ['proof_verified','novelty_verified','citations_verified',
        'relativization_bypass_checked','natural_proofs_bypass_checked','algebrization_bypass_checked'])
    assert not r['toy_verification']['valid']


def test_parity_truth_table_never_proves_claimed_lower_bound():
    _,_,r=complexity.audit_p_vs_np_discovery(hypothesis('Parity'))
    toy=r['toy_verification'];assert toy['truth_table']==[sum(bits)%2 for bits in itertools.product([0,1],repeat=4)]
    assert not toy['claimed_size_lower_bound_verified'] and not r['proof_verified']
    assert not complexity.verify_toy_boolean_function({'function_name':'Parity','n_vars':True})['valid']


def test_ssh_scale_invariant_score_and_scale_covariant_raw_certificate():
    a=['5/2','1/4']*10+['5/2'];b=[str(F(x)*3) for x in a]
    va,sa,ca=physics.evaluate_ssh_chain(a);vb,sb,cb=physics.evaluate_ssh_chain(b)
    assert va and vb and sa==sb
    from atlas.app.ssh_certificate_tool import decode_gap_certificate
    x=decode_gap_certificate(ca['certificate_tool_result']['certificate'])
    y=decode_gap_certificate(cb['certificate_tool_result']['certificate'])
    assert y['gap_squared_lower']==9*x['gap_squared_lower']
    assert not ca['topology_verified'] and not ca['bulk_gap_verified']
    t=np.array([float(F(v)) for v in a]);e=np.linalg.eigvalsh(np.diag(t,1)+np.diag(t,-1))
    gap=(e[11]-e[10])**2/max(t)**2
    assert float(sa)<=gap<=float(F(ca['normalized_gap_squared_upper']))


def test_ssh_forged_envelope_and_nonrational_prose_rejected():
    with patch('atlas.app.ssh_certificate_tool.ssh_gap_certificate',return_value='{"success":true}'):
        assert not physics.evaluate_ssh_chain(['1']*21)[0]
    assert physics.parse_hoppings_from_text('Model 22 sites. '+str(list(range(21))))==[]
    assert not physics.evaluate_ssh_chain([True]*21)[0]


def one_orbital_state():
    return {'ao_count':1,'electron_count':2,'converged':True,'energy_hartree':-1.5,
        'nuclear_repulsion_hartree':0.,'overlap':[[1.]],'density':[[2.]],
        'core_hamiltonian':[[-1.]],'eri':[[[[.5]]]]}


def test_spin_summed_density_convention_and_energy_counterexamples():
    state=one_orbital_state();assert chem.audit_rhf_state(state)['valid']
    for changes in [{'density':[[1.]]},{'energy_hartree':-1.6},{'electron_count':1},
                    {'converged':False},{'overlap':[[float('nan')]]}]:
        bad=copy.deepcopy(state);bad.update(changes);assert not chem.audit_rhf_state(bad)['valid']


def test_h6_geometry_is_not_bond_alternation():
    for delta in [-.3,0,.2]:
        points=np.array(chem.h6_coordinates(delta))
        distances=np.sum((points-np.roll(points,1,axis=0))**2,axis=1)
        assert np.allclose(distances,1+3*delta**2,atol=1e-12)
    with pytest.raises(ValueError):chem.h6_coordinates(float('nan'))
    assert not chem.evaluate_li2_dimer(True)['valid']


def test_frozen_h2_integrals_pass_generic_rhf_audit():
    base=Path(__file__).resolve().parents[1]/'release_evidence/runtime/measurements'
    path=next(base.glob('campaign-*/worker-*/*/certificate.json'));cert=json.loads(path.read_text())
    ints=cert['integrals'];old=cert['state']
    state={'ao_count':2,'electron_count':2,'converged':True,'energy_hartree':old['total_energy'],
           'nuclear_repulsion_hartree':old['nuclear_repulsion_energy'],'overlap':ints['overlap'],
           'density':old['density'],'core_hamiltonian':(np.array(ints['kinetic'])+ints['nuclear_attraction']).tolist(),
           'eri':ints['electron_repulsion']}
    assert chem.audit_rhf_state(state)['valid']


def test_biology_retains_fitness_and_complete_replayable_trajectory():
    r=bio.evaluate_population_selection('1/3','4','2','1',4)
    assert r['valid'] and F(r['p_final'])==F(8,9)
    assert r['input']['wAA']=='4' and len(r['certificate']['trajectory'])==5
    from atlas.app.population_selection_verifier import verify_population_selection_certificate
    bad=copy.deepcopy(r['certificate']);bad['transitions'][0]['p_next']='1/3'
    assert not verify_population_selection_certificate(bad,expected_input=r['input'])['valid']

class WaitingClient:
    def __init__(self):self.started=asyncio.Event();self.cancelled=False;self.closed=False
    async def chat(self,**kwargs):
        self.started.set()
        try:await asyncio.Event().wait()
        except asyncio.CancelledError:self.cancelled=True;raise
    async def close(self):self.closed=True

@pytest.mark.asyncio
async def test_stop_cancels_inflight_request_and_preserves_checkpoint(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',2);client=WaitingClient()
    task=asyncio.create_task(c.run(client));await client.started.wait();c.request_stop('test')
    await asyncio.wait_for(task,3)
    state=json.loads((c.path/'status.json').read_text())
    assert state['status']=='STOPPED' and state['active_streams']==0
    assert client.cancelled and client.closed
    assert state['counts']['client_calls_cancelled']>0
    assert state['counts']['verified_finite_candidates']==0
    assert not (c.path/'discoveries.jsonl').exists()

@pytest.mark.asyncio
async def test_timeout_fails_closed_and_retains_failure(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1,request_timeout=.01);client=WaitingClient()
    with pytest.raises(TimeoutError):await c.ask(client,'test',0,0,0)
    assert c.counts['client_calls_failed']==1 and client.cancelled
    assert 'request_failed' in (c.path/'events.jsonl').read_text()


def test_output_directory_cannot_overwrite_history_and_control_is_bound(tmp_path):
    old=tmp_path/'old';old.mkdir();(old/'discoveries.jsonl').write_text('evidence')
    with pytest.raises(FileExistsError):runner.Campaign(old,'focused',1)
    assert (old/'discoveries.jsonl').read_text()=='evidence'
    c=runner.Campaign(tmp_path/'new','focused',1)
    assert 'requested' in request_stop(c.path)
    req=json.loads((c.path/'stop.request.json').read_text());assert req['run_id']==c.run_id
    status=json.loads((c.path/'status.json').read_text());status['run_id']='wrong'
    (c.path/'status.json').write_text(json.dumps(status))
    with pytest.raises(ValueError):request_stop(c.path)


def test_hypothesis_counter_and_actual_gap_interval_comparison(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1)
    r=runner.evaluate('hypothesis',json.dumps(hypothesis()))
    c.retain(0,0,'hypothesis',r);c.retain(0,1,'hypothesis',r)
    assert c.counts['hypotheses_retained']==1 and c.counts['duplicate_hypotheses']==1
    assert c.counts['verified_finite_candidates']==0
    # An unbound score can no longer enter the leaderboard.
    c.retain(1,0,'ssh',{'valid':True,'score':'1','score_upper':'3','comparison_key':'ssh'})
    assert 'ssh' not in c.best and c.counts['rejected_candidates']==1
    proposal=['1']*21
    r=runner.evaluate('ssh',json.dumps(proposal));c.retain(1,1,'ssh',r,proposal)
    assert c.best['ssh:22-sites:max-t=1']['strict_actual_gap_improvement'] is None
    assert c.counts['record_improvements']==0

@pytest.mark.parametrize('mutation',['content','reorder','truncate'])
def test_journal_detects_mutation_reordering_truncation(tmp_path,mutation):
    from experiments.multidisciplinary_portfolio_20261005.verify_journal import verify_journal
    c=runner.Campaign(tmp_path/'run','focused',1);c.emit('observation',{'x':1});c.emit('observation',{'x':2});c.checkpoint()
    assert verify_journal(c.path,expected_tail=c.tail)['integrity_verified']
    path=c.path/'events.jsonl';rows=path.read_bytes().splitlines(keepends=True)
    if mutation=='content':rows[1]=rows[1].replace(b'"x":1',b'"x":9')
    if mutation=='reorder':rows[1],rows[2]=rows[2],rows[1]
    if mutation=='truncate':rows.pop()
    path.write_bytes(b''.join(rows));assert not verify_journal(c.path)['integrity_verified']


def test_wholly_rehashed_chain_requires_external_anchor_not_truth_flag(tmp_path):
    from experiments.multidisciplinary_portfolio_20261005.verify_journal import verify_journal
    c=runner.Campaign(tmp_path/'run','focused',1);c.emit('observation',{'x':1});c.checkpoint();anchor=c.tail
    path=c.path/'events.jsonl';rows=[json.loads(l) for l in path.read_text().splitlines()]
    rows[1]['payload']['x']=999;tail='0'*64
    for row in rows:
        row.pop('hash');row['previous_hash']=tail;tail=runner.sha(row);row['hash']=tail
    path.write_bytes(b''.join(runner.canonical(x)+b'\n' for x in rows))
    status=json.loads((c.path/'checkpoint.json').read_text());status['journal_tail']=tail
    (c.path/'checkpoint.json').write_text(json.dumps(status))
    report=verify_journal(c.path)
    assert report['integrity_verified'] and not report['authenticated'] and not report['scientific_truth_verified']
    assert not verify_journal(c.path,expected_tail=anchor)['integrity_verified']

@pytest.mark.asyncio
async def test_heartbeat_failure_stops_requests_instead_of_running_without_status(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1);client=WaitingClient()
    async def broken():
        await client.started.wait()
        raise OSError('checkpoint storage unavailable')
    with patch.object(c,'heartbeat',side_effect=broken):
        with pytest.raises(OSError):await asyncio.wait_for(c.run(client),3)
    assert c.state=='FAILED' and client.closed and client.cancelled


def test_difference_basis_rejects_vacuous_and_boolean_targets():
    from experiments.multidisciplinary_portfolio_20261005.domain_additive_combinatorics import verify_difference_basis
    for target in (0,-1,True,10001):assert not verify_difference_basis([0,1],target)['valid']
    r=verify_difference_basis([0,1,3],3)
    assert r['valid'] and r['basis']==[0,1,3]

@pytest.mark.asyncio
async def test_real_response_paths_preserve_inputs_and_honest_counters(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1)
    class FakeClient:
        closed=False
        async def chat(self,**kwargs):
            text=kwargs['messages'][0]['content']
            if 'world-class theoretical computer scientist' in text:content=json.dumps(hypothesis('Parity'))
            elif 'positive rational hoppings' in text:content=json.dumps(['1']*21)
            else:content=json.dumps([[2*a,b] for a in range(4) for b in range(4)])
            return {'message':{'content':content}}
        async def close(self):self.closed=True
    client=FakeClient();await c.run(client)
    from experiments.multidisciplinary_portfolio_20261005.verify_journal import verify_journal
    assert c.state=='COMPLETED' and verify_journal(c.path,expected_tail=c.tail)['integrity_verified']
    assert c.counts['client_calls_returned']==10 and c.counts['cycles_finished']==10
    assert c.counts['hypotheses_retained']==1 and c.counts['duplicate_hypotheses']==3
    assert c.counts['verified_finite_candidates']==2 and c.counts['rejected_candidates']==0
    rows=[json.loads(x) for x in (c.path/'events.jsonl').read_text().splitlines()]
    graphs=[r['payload']['result'] for r in rows if r['kind']=='candidate_assessed' and r['payload']['domain']=='geometry']
    assert len(graphs)==2 and all(len(g['points'])==16 for g in graphs)
    assert c.counts['duplicate_candidates']==7


def test_actual_legacy_three_point_five_counterexample_has_alpha_five():
    pts=[[2,-2],[-1,-1],[0,1],[2,-1],[1,-2],[-1,0],[-2,2],[1,1],[-1,1],[-2,1],[0,-2],[0,-1],[1,-1],[1,0]]
    r=geom.verify_unit_distance_graph(pts)
    assert brute_alpha(14,independent_edges(pts))==r['independent_set_upper']==5
    assert r['fractional_chromatic_exact']=='3'


def test_autocorrelation_proposal_is_actually_evaluated_and_preserved():
    r=runner.evaluate('autocorrelation','[[0,0]]')
    assert r['valid'] and not r['improves_pinned_baseline']
    assert r['score']==r['baseline_ratio'] and len(r['candidate']['heights_over_denom'])==960
    assert r['verification']['nodes_checked']>0 and r['baseline_sha256']


def test_invalid_old_difference_incumbent_cannot_be_seeded_as_verified():
    from experiments.multidisciplinary_portfolio_20261005.domain_additive_combinatorics import verify_difference_basis
    r=verify_difference_basis([0,1,2,6,12,17,20],20)
    assert not r['valid'] and r['missing_sample']==[7,9,13]


def test_cli_without_explicit_external_call_flag_has_no_side_effects(tmp_path,monkeypatch):
    path=tmp_path/'not-created'
    monkeypatch.setattr('sys.argv',['focused_runner.py','1','--output-dir',str(path)])
    with patch.object(runner,'Campaign',side_effect=AssertionError('campaign created before opt-in')):
        with pytest.raises(SystemExit) as exc:runner.cli('focused')
    assert exc.value.code==2 and not path.exists()


def test_legacy_audit_does_not_republish_false_discoveries(tmp_path):
    from experiments.multidisciplinary_portfolio_20261005.audit_domains import audit_file
    rows = [{'domain': 'p_vs_np_moonshot', 'details': {'proof_verified': True}},
            {'domain': 'discrete_geometry', 'details': {'fractional_chromatic_lower_bound': 3.5}},
            {'domain': 'quantum_chemistry_h6', 'details': {'converged': True}}]
    path = tmp_path / 'legacy.jsonl'
    raw = ''.join(json.dumps(x) + '\n' for x in rows)
    path.write_text(raw)
    result = audit_file(path)
    assert result['counts'] == {'unverified_hypothesis_not_proof': 1, 'invalid_chromatic_claim': 1,
                                'numerical_observation_without_certificate': 1}
    assert not result['novelty_verified'] and path.read_text() == raw
