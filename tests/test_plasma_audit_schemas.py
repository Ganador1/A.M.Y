"""Replay retained real-worker outputs and reject unit/schema corruption."""
import copy,json
from pathlib import Path
import pytest
from scripts.verify.audit_autonomy_science import audit_scientific_result

ROOT=Path(__file__).resolve().parents[1]
QA=json.loads((ROOT/'experiments/plasma_frequency_units_20260908/worker-qa-01/receipt.json').read_text())
ROWS=[r for r in QA['rows'] if isinstance(r.get('output'),dict) and 'plasma_frequency_hz' in r['output']]
TOOL='service_plasmaphysicsservice'

@pytest.mark.parametrize('row',ROWS)
def test_current_real_worker_units_are_checked(row):
    result=audit_scientific_result(TOOL,row['request'],row['output'])
    assert result['passed'],result['errors']
    assert result['output_schema']=='plasma.scales.units.v2'
    assert len(result['checks'])==6
    assert not result['physical_truth_verified'] and not result['novelty_verified']

@pytest.mark.parametrize('kind',['angular_as_hz','wrong_unit','missing_unit','extra_unit','wrong_sign',
    'magnitude_convention','partial_upgrade','unknown_field','boolean','tiny_scale_error','integer_metadata'])
def test_current_schema_corruptions_fail(kind):
    row=ROWS[0];data=copy.deepcopy(row['output'])
    if kind=='angular_as_hz':data['plasma_frequency_hz']=data['plasma_frequency']
    if kind=='wrong_unit':data['units']['plasma_frequency']='Hz'
    if kind=='missing_unit':del data['units']['larmor_radius']
    if kind=='extra_unit':data['units']['not_a_quantity']='m'
    if kind=='wrong_sign':data['cyclotron_frequency_hz']*=-1
    if kind=='magnitude_convention':data['cyclotron_frequency_convention']='positive_e_times_field_magnitude_over_m_e'
    if kind=='partial_upgrade':del data['plasma_frequency_hz']
    if kind=='unknown_field':data['PDE_verified']=True
    if kind=='boolean':data['larmor_radius']=True
    if kind=='tiny_scale_error':data['larmor_radius']*=1.000001
    if kind=='integer_metadata':data['units']=1
    result=audit_scientific_result(TOOL,row['request'],data)
    assert result['eligible'] and result['passed'] is False,(kind,result)

def test_legacy_real_worker_accepted_with_implicit_angular_unit_scope():
    retained=ROOT/'output/amy-optimization-20260906/engineering-qa/run-04d-final/cases.json'
    if not retained.is_file():
        pytest.skip('retained worker output is not distributed')
    rows=json.loads(retained.read_text())
    rows=[r for r in rows if r['case']['tool']==TOOL and r['verdict']['quantitative_model_case']]
    assert rows
    for row in rows:
        result=audit_scientific_result(TOOL,row['case']['request'],row['output'])
        assert result['passed'],result['errors']
        assert result['output_schema']=='plasma.scales.legacy.v1'
        assert 'implicit angular' in result['scope']

def test_overflowing_oracle_target_cannot_accept_a_finite_answer():
    # Historical e*sqrt(n/(epsilon*m)) overflows internally for this finite n.
    req={'operation':'calculate_parameters','temperature':1e6,'density':1e308,'magnetic_field':1}
    data={'plasma_frequency':1,'cyclotron_frequency':1.602e-19/9.109e-31,
          'debye_length':0,'larmor_radius':(1.381e-23*1e6*9.109e-31)**.5/1.602e-19}
    result=audit_scientific_result(TOOL,req,data)
    assert result['passed'] is not True,result
