"""Unit and consumer regressions for real plasma service values; no network."""
import json
import math
import sys
import types
import numpy as np
import pytest
from test_plasma_scalar_inputs import candidate
from test_engineering_tool_contracts import methods

@pytest.mark.parametrize('field',[-1.0,1.0])
async def test_request_disambiguates_angular_and_hertz_and_preserves_radius(candidate,field):
    result=await candidate.process_request({'operation':'calculate_parameters',
        'temperature':1e6,'density':1e18,'magnetic_field':field})
    assert result['units']=={'debye_length':'m','larmor_radius':'m',
        'plasma_frequency':'rad/s','cyclotron_frequency':'rad/s',
        'plasma_frequency_hz':'Hz','cyclotron_frequency_hz':'Hz'}
    assert result['cyclotron_frequency_convention']=='positive_e_times_signed_B_over_m_e'
    assert math.isclose(result['plasma_frequency']/result['plasma_frequency_hz'],2*math.pi,rel_tol=1e-14)
    assert math.isclose(result['cyclotron_frequency']/result['cyclotron_frequency_hz'],2*math.pi,rel_tol=1e-14)
    # A Hz conversion must not accidentally change the physical gyro-radius.
    thermal_speed=math.sqrt(1.381e-23*1e6/9.109e-31)
    assert math.isclose(result['larmor_radius']*abs(result['cyclotron_frequency']),thermal_speed,rel_tol=1e-13)
    assert math.copysign(1,result['cyclotron_frequency_hz'])==field
    assert result['plasma_frequency_hz']==pytest.approx(8.97866e9,rel=2e-4)

async def test_frequency_scaling_separates_density_field_and_temperature(candidate):
    async def run(t,n,b):return await candidate.process_request({'operation':'calculate_parameters','temperature':t,'density':n,'magnetic_field':b})
    a=await run(1e6,1e18,1); b=await run(4e6,4e18,-2)
    assert b['plasma_frequency_hz']==pytest.approx(2*a['plasma_frequency_hz'])
    assert b['cyclotron_frequency_hz']==pytest.approx(-2*a['cyclotron_frequency_hz'])
    assert b['larmor_radius']==pytest.approx(a['larmor_radius'])
    assert b['debye_length']==pytest.approx(a['debye_length'])

async def test_internal_quick_sanity_keeps_units_through_consumer(candidate):
    fn=methods('atlas/app/services/orchestration/tool_evidence_orchestrator.py',
        'ToolEvidenceOrchestratorService',['_run_internal_action'])['_run_internal_action']
    result=await fn(object(),types.SimpleNamespace(action='quick_sanity'),candidate,
        {'temperature':1e6,'density':1e18,'magnetic_field':-1})
    direct=await candidate.process_request({'operation':'calculate_parameters','temperature':1e6,'density':1e18,'magnetic_field':-1})
    assert result=={'success':True,'operation':'quick_sanity',**direct}
    assert result['units']['plasma_frequency_hz']=='Hz'

def test_solver_export_uses_magnitude_convention_and_explicit_units(candidate,tmp_path):
    module=sys.modules[type(candidate).__module__]
    candidate.setup_plasma_regime(module.PlasmaRegime.IDEAL_MHD)
    solution=candidate.mhd_solver._relax_mhd_solution(np.zeros((4,4)),{},
        {'magnetic_field':[0,0,-1],'density_electron':1e18,'temperature_electron':1e6},max_iterations=1)
    path=tmp_path/'solution.json';candidate.export_plasma_results(solution,path)
    result=json.loads(path.read_text())['plasma_solution']['plasma_parameters']
    assert result['cyclotron_frequency_convention']=='positive_e_times_field_magnitude_over_m_e'
    assert result['cyclotron_frequency']>0 and result['cyclotron_frequency_hz']>0
    assert result['units']['cyclotron_frequency']=='rad/s'
    assert result['units']['cyclotron_frequency_hz']=='Hz'
    assert result['units']['larmor_radius']=='m'
    assert result['plasma_frequency']/result['plasma_frequency_hz']==pytest.approx(2*math.pi)

async def test_returned_unit_map_is_not_shared_mutable_state(candidate):
    req={'operation':'calculate_parameters','temperature':1e6,'density':1e18,'magnetic_field':1}
    first=await candidate.process_request(req);first['units']['plasma_frequency']='Hz'
    second=await candidate.process_request(req)
    assert second['units']['plasma_frequency']=='rad/s'
