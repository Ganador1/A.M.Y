"""Scientific/transport regressions from operator QA; no Atlas startup or models.

Extract only the real methods under test with AST. Numerical identities use
independent dimensional oracles; adapter fixtures supply known JSON objects.
"""
from __future__ import annotations

import ast
import asyncio
import json
import logging
import math
from pathlib import Path
import sys
import types

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
LIMIT=1024*1024


def methods(relative, class_name, names, namespace=None):
    path=ROOT/relative
    tree=ast.parse(path.read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==class_name)
    selected=[n for n in cls.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
    assert {n.name for n in selected}==set(names)
    module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0)]+selected,type_ignores=[])
    ast.fix_missing_locations(module)
    env={'np':np,'json':json,'asyncio':asyncio,'logger':logging.getLogger('engineering-test'),**(namespace or {})}
    exec(compile(module,str(path),'exec'),env)
    return {name:env[name] for name in names}


@pytest.fixture
def invoke(monkeypatch):
    state={}
    class Service:
        async def process_request(self,request):
            state['request']=request
            return state['response']
    class Locator:
        @classmethod
        def get_instance(cls):
            return cls()
        def get_service(self,name):
            assert name=='SyntheticReadOnlyService'
            return Service()
    module=types.ModuleType('app.domains.service_locator')
    module.ServiceLocator=Locator
    monkeypatch.setitem(sys.modules,module.__name__,module)
    fn=methods('atlas/app/run_agent_with_tools_legacy.py','DynamicToolRegistry',['_invoke_service'],
               {'_compact_json':lambda obj,max_chars:json.dumps(obj)[:max_chars]})['_invoke_service']
    def call(response):
        state['response']=response
        result=asyncio.run(fn(object(),'SyntheticReadOnlyService','{"operation":"read_fixture"}'))
        assert state['request']=={'operation':'read_fixture'}
        return result
    return call


def test_service_json_above_6000_characters_is_complete(invoke):
    payload={'samples':list(range(2000)),'units':'synthetic'}
    raw=invoke(payload)
    assert len(raw)>6000
    assert json.loads(raw)==payload
    assert 'truncated' not in raw


@pytest.mark.parametrize('value',[float('nan'),float('inf'),float('-inf')])
def test_service_rejects_nested_nonfinite_json(invoke,value):
    raw=invoke({'results':[0,{'value':value}]})
    assert raw.startswith('Error:') or raw.startswith('Error loading service')
    assert 'NaN' not in raw and 'Infinity' not in raw


@pytest.mark.parametrize('character',['x','é'])
def test_service_utf8_cap_accepts_exact_limit_and_rejects_next_character(invoke,character):
    overhead=len(json.dumps({'payload':''},ensure_ascii=False).encode('utf-8'))
    width=len(character.encode('utf-8'))
    count,remainder=divmod(LIMIT-overhead,width)
    value=character*count+'x'*remainder
    exact={'payload':value}
    assert len(json.dumps(exact,ensure_ascii=False).encode('utf-8'))==LIMIT
    raw=invoke(exact)
    assert json.loads(raw)==exact
    rejected=invoke({'payload':value+character})
    assert rejected.startswith('Error:') and '1 MiB' in rejected


def test_service_multibyte_cap_counts_bytes_not_characters(invoke):
    payload={'payload':'é'*600000}
    serialized=json.dumps(payload,ensure_ascii=False)
    assert len(serialized)<LIMIT<len(serialized.encode('utf-8'))
    assert 'exceeds 1 MiB' in invoke(payload)


@pytest.fixture
def plasma():
    fn=methods('atlas/app/domains/physics/plasma/plasma_physics_service.py','PlasmaPhysicsService',
               ['calculate_plasma_parameters'],{'PlasmaParameters':types.SimpleNamespace})['calculate_plasma_parameters']
    return lambda t,n,b:fn(object(),t,n,b)


def test_plasma_scales_and_field_reversal(plasma):
    a=plasma(1e6,1e20,1);b=plasma(4e6,1e20,-1)
    assert b.debye_length==2*a.debye_length
    assert b.larmor_radius==2*a.larmor_radius>0
    assert a.plasma_frequency==b.plasma_frequency
    assert a.cyclotron_frequency==-b.cyclotron_frequency


@pytest.mark.parametrize('values',[(-1,1e20,1),(1,0,1),(1,1,0),(float('nan'),1,1),(1,1,float('inf'))])
def test_plasma_invalid_thermal_scales_rejected(plasma,values):
    with pytest.raises(ValueError):
        plasma(*values)


@pytest.fixture
def microlens():
    names=['analyze_microlensing_event','_calculate_microlensing_einstein_radius',
           '_calculate_microlensing_magnification','_calculate_microlensing_duration',
           '_generate_microlensing_light_curve']
    attrs=methods('atlas/app/domains/physics/services/gravitational_lensing.py','GravitationalLensingService',names,
                  {'PC_TO_M':3.086e16,'SOLAR_MASS':1.989e30,'G_NEWTON':6.674e-11,'C_LIGHT':2.998e8})
    return type('ExtractedMicrolens',(),attrs)()


def test_microlens_crossing_time_independent_of_impact(microlens):
    results=[asyncio.run(microlens.analyze_microlensing_event(1,8,4,u,100)) for u in (1,2)]
    a,b=[r['microlensing_parameters'] for r in results]
    radius=math.sqrt(4*6.674e-11*1.989e30*(4*1000*3.086e16)/2)/2.998e8
    expected=radius/(100*1000)/86400
    assert math.isclose(a['einstein_crossing_time_days'],expected,rel_tol=1e-12)
    assert a['einstein_crossing_time_days']==b['einstein_crossing_time_days']
    assert a['maximum_magnification']>b['maximum_magnification']


@pytest.mark.parametrize('parameters',[(-1,8,4,1,100),(1,4,8,1,100),(1,8,4,1,0),(1,8,4,0,100)])
def test_invalid_finite_microlens_domain_rejected(microlens,parameters):
    with pytest.raises(ValueError):
        asyncio.run(microlens.analyze_microlensing_event(*parameters))


@pytest.mark.parametrize('name',['density','specific_heat','thermal_diffusivity'])
def test_additive_rejects_invalid_material_before_constructing_solvers(name):
    calls=[]
    def solver(properties):
        calls.append(properties)
        return object()
    fn=methods('atlas/app/domains/engineering/services/additive_manufacturing_service.py','AdditiveManufacturingService',
               ['setup_process'],{key:solver for key in ('ThermalTransportEquations','FluidDynamicsEquations','MicrostructureEvolutionModel')})['setup_process']
    owner=types.SimpleNamespace(logger=logging.getLogger('engineering-test'))
    kind=types.SimpleNamespace(value='synthetic')
    with pytest.raises(ValueError):
        fn(owner,kind,kind,{name:-1})
    assert calls==[]
