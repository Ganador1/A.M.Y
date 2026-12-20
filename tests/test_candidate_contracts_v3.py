import asyncio
import copy
import json
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
import pytest
from experiments.multidisciplinary_portfolio_20261005 import campaign_runner as runner
from experiments.multidisciplinary_portfolio_20261005 import candidate_contracts as contracts
from experiments.multidisciplinary_portfolio_20261005 import candidate_ledger as ledger
from experiments.multidisciplinary_portfolio_20261005 import domain_quantum_chemistry as chemistry
from experiments.multidisciplinary_portfolio_20261005 import domain_additive_combinatorics as additive

FIXTURE=json.loads((Path(__file__).parent/'fixtures/portfolio_pilot_responses_v3.json').read_text())
POINTS=[[a*2,b] for a in range(4) for b in range(4)]

@pytest.mark.parametrize('row',FIXTURE['responses'],ids=lambda x:str(x['slot']))
def test_original_pilot_contract_outcomes(row):
    if row['original_classification']=='failed':
        with pytest.raises(ValueError):contracts.parse_proposal(row['domain'],row['text'])
    else:assert contracts.parse_proposal(row['domain'],row['text']) is not None

@pytest.mark.parametrize('domain,text',[
 ('li2','{}'),('li2','{"delta":0}'),('li2','{"bond_length":true}'),('li2','{"bond_length":null}'),
 ('li2','{"bond_length":"2.67"}'),('li2','{"bond_length":2.67,"oops":1}'),('li2','{"bond_length":7}'),
 ('h6','{}'),('h6','{"delta":false}'),('h6','{"delta":0.5}'),('h6','{"delta":0,"delta":0.1}'),
 ('geometry','[]'),('geometry',json.dumps([[0,0]]*16)),('geometry',json.dumps([[True,0]]*16)),
 ('ssh','[1/20]'),('ssh',json.dumps(['1']*20)),('ssh',json.dumps(['0']*21)),
 ('ssh',json.dumps(['1/'+str(2**129)]+['1']*20)),('difference','prose [0,1,3]'),
 ('difference','[0,true,3]'),('autocorrelation','[[0,2],[0,2]]'),('autocorrelation','[[960,1]]'),
 ('autocorrelation','[[0,true]]'),('autocorrelation','answer [[0,1]]'),('hypothesis','[]')])
def test_malformed_inputs_never_reach_numerical_evaluator(domain,text):
    with patch.object(chemistry,'_evaluate',side_effect=AssertionError('must not compute')):
        with pytest.raises(ValueError):runner.evaluate(domain,text)


def test_adapter_sentinels_are_empty_never_default_candidates():
    for text in ['{}','not JSON','{"bond_length":"2.67"}','{"delta":2}']:
        assert chemistry.parse_chem_response(text,0)=={}
        assert chemistry.parse_chem_response(text,1)=={}
    assert chemistry.parse_chem_response('{"bond_length":2.8}',99)=={}
    assert chemistry.parse_chem_response('{"bond_length":2.8}',1)=={'bond_length':2.8}
    assert additive.parse_diff_basis_from_text('words [0,1,3]')==[]
    assert additive.parse_autocorr_deltas('words [[0,1]]')==[]


def test_canonical_equivalences_are_exact_and_domain_bound():
    g=contracts.identity('geometry',POINTS)
    for pts in [POINTS[::-1],[[a-3,b+2] for a,b in POINTS],[[-b,a+b] for a,b in POINTS],[[b,a] for a,b in POINTS]]:
        assert contracts.identity('geometry',pts)==g
    assert contracts.identity('geometry',[[a,b] for a in range(4) for b in range(4)])!=g
    ssh=['1','1/10']*10+['1']
    assert contracts.identity('ssh',ssh)==contracts.identity('ssh',['10','1']*10+['10'])
    assert contracts.identity('ssh',ssh)==contracts.identity('ssh',ssh[::-1])
    assert contracts.identity('h6',{'delta':.2})==contracts.identity('h6',{'delta':-.2,'rationale':'other'})
    assert contracts.identity('li2',{'bond_length':3})==contracts.identity('li2',{'bond_length':3.0})
    assert contracts.identity('li2',{'bond_length':2.67})!=contracts.identity('li2',{'bond_length':2.68})
    assert contracts.identity('difference',[0,1,3])==contracts.identity('difference',[10,12,13,13])
    assert contracts.identity('autocorrelation',[[0,0]])==contracts.identity('autocorrelation',[[959,0]])


def test_shared_baseline_matches_release_witness_not_old_480_cells():
    doc=contracts.autocorrelation_baseline()
    assert doc['n']==960 and additive.INCUMBENT_AUTOCORR_CERT==doc
    text=additive.build_autocorr_prompt(999)[1]
    assert '[0,959]' in text and str(doc['exact_ratio']) in text and '999' not in text.split('Baseline heights:')[0]


def test_prompts_do_not_offer_chemistry_default_candidate_or_wrong_geometry():
    assert '2.67' not in chemistry.build_quantum_chemistry_prompt(1,0)[1]
    assert '{"delta":0.0}' not in chemistry.build_quantum_chemistry_prompt(0,0)[1]
    assert 'exactly 16' in runner.make_prompt('geometry',0,0)[1]
    assert '"1/20"' in runner.make_prompt('ssh',0,0)[1]


def test_ledger_rejects_score_without_witness_and_tampered_score(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1)
    entry=c.retain(0,0,'ssh',{'valid':True,'score':'999','score_upper':'1000','comparison_key':'ssh'})
    assert entry['classification']=='error' and not c.best
    result=runner.evaluate('geometry',json.dumps(POINTS));result['score']='999'
    entry=c.retain(0,1,'geometry',result,POINTS)
    assert entry['classification']=='error' and not c.best


def test_first_observation_is_not_improvement_and_duplicate_points_not_new_result(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1)
    result=runner.evaluate('geometry',json.dumps(POINTS));e=c.retain(0,0,'geometry',result,POINTS)
    assert c.counts['record_improvements']==0 and c.counts['first_observations']==1
    assert e['classification']=='verified_finite' and e['improvement_over_previous'] is None
    assert ledger.duplicate(c,0,1,'geometry',POINTS[::-1])
    assert c.counts['duplicate_candidates']==1 and c.counts['verified_finite_candidates']==1
    witness=json.loads((c.path/e['witness']).read_text())
    assert witness['run_id']==c.run_id and witness['proposal']==POINTS
    assert witness['result_sha256']==contracts.digest(result)
    assert e['witness_sha256']==contracts.digest(witness)
    assert witness['protocol_sha256']==c.protocol_hash and witness['verifier_sources_sha256']==contracts.digest(c.sources)


def test_prior_incumbent_separate_from_observed_and_worse_candidate(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1);c.seed_priors()
    assert not c.best and c.counts['record_improvements']==0
    assert c.incumbents['geometry:n=16']['score']=='33'
    result=runner.evaluate('geometry',json.dumps(POINTS));e=c.retain(0,0,'geometry',result,POINTS)
    assert not e['improvement_over_previous'] and c.counts['record_improvements']==0
    assert ledger.duplicate(c,0,1,'ssh',['10','1']*10+['10'])
    c.checkpoint();board=json.loads((c.path/'leaderboard.json').read_text())
    assert board['observed']['geometry:n=16']['score']=='12'
    assert board['prior_incumbents']['geometry:n=16']['score']=='33'
    assert all(e['classification']!='hypothesis' for e in board['observed'].values())

@pytest.mark.asyncio
async def test_concurrent_repetition_evaluates_once_and_preserves_references(tmp_path,monkeypatch):
    monkeypatch.setitem(runner.PROFILES,'fixture',['geometry']*3)
    c=runner.Campaign(tmp_path/'run','fixture',1)
    class Client:
        closed=False
        async def chat(self,**kwargs):return {'message':{'content':json.dumps(POINTS)}}
        async def close(self):self.closed=True
    client=Client()
    with patch('experiments.multidisciplinary_portfolio_20261005.guardrails.check_agent_safety',return_value=(True,'')):
        await asyncio.wait_for(c.run(client),10)
    assert client.closed and c.counts['candidates_evaluated']==1
    assert c.counts['duplicate_candidates']==2 and c.counts['verified_finite_candidates']==1
    assert c.counts['record_improvements']==0
    assert len([e for e in c.assessments if e['classification']=='duplicate'])==2

@pytest.mark.parametrize('target',['witness','protocol','leaderboard','checkpoint'])
def test_journal_detects_detached_or_modified_ledger_artifacts(tmp_path,target):
    from experiments.multidisciplinary_portfolio_20261005.verify_journal import verify_journal
    c=runner.Campaign(tmp_path/'run','focused',1)
    e=c.retain(0,0,'geometry',runner.evaluate('geometry',json.dumps(POINTS)),POINTS);c.checkpoint()
    assert verify_journal(c.path,expected_tail=c.tail)['integrity_verified']
    if target=='witness':
        path=c.path/e['witness'];value=json.loads(path.read_text());value['proposal'][0]=[19,19]
    elif target=='protocol':
        path=c.path/'protocol.json';value=json.loads(path.read_text());value['domains']['geometry']['vertices']=15
    elif target=='leaderboard':
        path=c.path/'leaderboard.json';value=json.loads(path.read_text());value['observed']['geometry:n=16']['score']='999'
    else:
        path=c.path/'checkpoint.json';value=json.loads(path.read_text());value['leaderboard']['geometry:n=16']['score']='999'
    path.write_text(json.dumps(value))
    assert not verify_journal(c.path,expected_tail=c.tail)['integrity_verified']


def test_chemistry_is_observation_not_finite_certificate_and_binds_parameters(tmp_path):
    from test_portfolio_integrity_v2 import one_orbital_state
    c=runner.Campaign(tmp_path/'run','focused',1)
    import numpy as np
    proposal={'bond_length':2.8};state=one_orbital_state()
    state.update(ao_count=10,electron_count=6,energy_hartree=-6.,overlap=np.eye(10).tolist(),
                 density=np.diag([2.]*3+[0.]*7).tolist(),core_hamiltonian=np.diag([-1.]*3+[1.]*7).tolist(),
                 eri=np.zeros((10,10,10,10)).tolist())
    result={'valid':True,'parameters':proposal,'system':'Li2_dimer',
        'geometry':{'elements':['Li','Li'],'coordinates':[[0.,0.,0.],[0.,0.,2.8]],'unit':'angstrom'},
        'model':{'method':'RHF','basis':'sto-3g'},'state':state,'energy_hartree':-6.,
        'score':'6','comparison_key':'li2:RHF:sto-3g'}
    # Deliberately synthetic AO state: only numerical consistency is claimed.
    entry=c.retain(0,0,'li2',result,proposal)
    assert entry['classification']=='numerical_observation' and c.counts['verified_finite_candidates']==0
    altered=copy.deepcopy(result);altered['parameters']={'bond_length':2.67}
    assert c.retain(0,1,'li2',altered,proposal)['classification']=='error'


def test_observed_improvement_below_prior_is_not_record(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1);c.seed_priors()
    points16=json.loads(next(r['text'] for r in FIXTURE['responses'] if r['slot']==1))
    for i,points in enumerate((POINTS,points16)):
        e=c.retain(0,i,'geometry',runner.evaluate('geometry',json.dumps(points)),points)
        assert e['improvement_over_previous'] is False
    assert c.best['geometry:n=16']['score']=='16' and c.counts['record_improvements']==0


def test_hypothesis_cannot_be_pinned_as_scientific_incumbent(tmp_path):
    c=runner.Campaign(tmp_path/'run','focused',1)
    proposal=json.loads(FIXTURE['responses'][0]['text'])
    with pytest.raises(ValueError):c.pin_incumbent('hypothesis',proposal)
    assert not c.best and not c.incumbents


def test_rational_autocorrelation_incumbent_and_zero_edits_have_bound_receipts(tmp_path,monkeypatch):
    from experiments.multidisciplinary_portfolio_20261005.verify_journal import verify_journal
    monkeypatch.setitem(runner.PROFILES,'autocorr_fixture',['autocorrelation'])
    c=runner.Campaign(tmp_path/'run','autocorr_fixture',1);c.seed_priors()
    assert ledger.duplicate(c,0,0,'autocorrelation',[[959,0]])
    c.checkpoint()
    assert verify_journal(c.path,expected_tail=c.tail)['integrity_verified']
    assert c.counts['record_improvements']==0 and c.counts['duplicate_candidates']==1


@pytest.mark.parametrize('module,parser,args,expected',[
    ('domain_quantum_chemistry','parse_chem_response',('{"bond_length":2.8}',1),{'bond_length':2.8}),
    ('domain_quantum_physics','parse_hoppings_from_text',(json.dumps(['1']*21),),['1']*21),
    ('domain_additive_combinatorics','parse_diff_basis_from_text',('[0,1,3]',),[0,1,3]),
])
def test_legacy_standalone_import_contract(monkeypatch,module,parser,args,expected):
    import runpy
    directory=Path(runner.__file__).parent
    monkeypatch.syspath_prepend(str(directory))
    namespace=runpy.run_path(str(directory/(module+'.py')))
    assert namespace[parser](*args)==expected


def test_ssh_strict_improvement_excludes_own_upper(tmp_path):
    """Regression (run_20261006_113723): lower 3.99999 > prior upper 3.456 was logged as non-improvement."""
    c=runner.Campaign(tmp_path/'run','focused',1);c.seed_priors()
    strong=['1','1/1000000']*10+['1']
    e=c.retain(0,0,'ssh',runner.evaluate('ssh',json.dumps(strong)),strong)
    assert Fraction(e['score'])>Fraction(c.incumbents['ssh:22-sites:max-t=1']['upper'])
    assert e['strict_actual_gap_improvement'] is True and c.counts['record_improvements']==1
    # A weaker interval that overlaps the best one's upper is never a strict record.
    weaker=['1','1/100000']*10+['1']
    w=c.retain(0,1,'ssh',runner.evaluate('ssh',json.dumps(weaker)),weaker)
    assert w['strict_actual_gap_improvement'] is False and c.counts['record_improvements']==1
    assert c.best['ssh:22-sites:max-t=1']['candidate_hash']==e['candidate_hash']
