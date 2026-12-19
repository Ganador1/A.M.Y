"""Production plasma regressions adapted from the retained integer-density failure."""
import importlib.util
import json
import math
from pathlib import Path
import socket
import sys
import types

import pytest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent

@pytest.fixture
def candidate(monkeypatch,tmp_path):
    def blocked(*args,**kwargs):raise AssertionError('No network in isolated plasma QA')
    monkeypatch.setattr(socket,'getaddrinfo',blocked)
    monkeypatch.setattr(socket.socket,'connect',blocked)
    monkeypatch.chdir(tmp_path)
    for name,rel in [('app','atlas/app'),('app.services','atlas/app/services'),('app.core','atlas/app/core'),
                     ('app.exceptions','atlas/app/exceptions'),('app.exceptions.domain','atlas/app/exceptions/domain')]:
        package=types.ModuleType(name);package.__path__=[str(ROOT/rel)]
        monkeypatch.setitem(sys.modules,name,package)
    source=ROOT/'atlas/app/domains/physics/plasma/plasma_physics_service.py'
    spec=importlib.util.spec_from_file_location('plasma_candidate_fixture',source)
    module=importlib.util.module_from_spec(spec);monkeypatch.setitem(sys.modules,spec.name,module)
    spec.loader.exec_module(module)
    return module.PlasmaPhysicsService()


async def test_equivalent_large_json_integer_and_float_have_same_finite_output(candidate):
    # The difference is JSON representation; both describe the same density.
    request={'operation':'calculate_parameters','temperature':1000000,'magnetic_field':1.0}
    integer=await candidate.process_request(json.loads(json.dumps({**request,'density':10**20})))
    floating=await candidate.process_request(json.loads(json.dumps({**request,'density':1e20})))
    assert integer==floating
    numeric_keys={'debye_length','plasma_frequency','larmor_radius','cyclotron_frequency',
                  'plasma_frequency_hz','cyclotron_frequency_hz'}
    assert set(integer)==numeric_keys|{'units','cyclotron_frequency_convention'}
    assert all(type(integer[k]).__name__ in {'float','float64'} and math.isfinite(integer[k]) and integer[k]>0 for k in numeric_keys)
    # Independent scalar math oracle using the existing declared constants.
    expected={'debye_length':math.sqrt(8.854e-12*1.381e-23*1e6/(1e20*(1.602e-19)**2)),
              'plasma_frequency':math.sqrt(1e20*(1.602e-19)**2/(8.854e-12*9.109e-31)),
              'larmor_radius':math.sqrt(1.381e-23*1e6*9.109e-31)/1.602e-19,
              'cyclotron_frequency':1.602e-19/9.109e-31}
    for key,value in expected.items(): assert math.isclose(integer[key],value,rel_tol=1e-13)


async def test_invalid_real_scalar_inputs_still_return_explicit_service_error(candidate):
    request={'operation':'calculate_parameters','temperature':1000000,'density':1e20,'magnetic_field':1.0}
    for field,value in [('density',True),('density',float('nan')),('temperature',float('inf')),
                        ('density',10**400),('magnetic_field',0),('density',-1)]:
        result=await candidate.process_request({**request,field:value})
        assert result['success'] is False and result['service']=='PlasmaPhysicsService'
        assert isinstance(result['error'],str) and result['error']
        assert not any(key in result for key in ('debye_length','plasma_frequency','larmor_radius','cyclotron_frequency'))
