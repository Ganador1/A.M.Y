"""Real ASGI contracts and source modules; no real quantum backend execution.

Package startup is isolated. Backend success/failure is injected only to test
adapter wiring; these tests do not certify Qiskit/PennyLane numerical solvers.
"""
import importlib.abc
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace, ModuleType
import warnings
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = Path(os.environ.get('AMY_AUDIT_DEPENDENCY_ROOT', str(ROOT)))

def source(rel):
    path = ROOT / rel
    return path if path.exists() else DEPENDENCIES / rel

@pytest.fixture
def surface(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    previous = set(sys.modules)
    filters = warnings.filters[:]
    class OfflineBackends(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname.split('.')[0] in {'qiskit', 'qiskit_aer', 'pennylane', 'cirq', 'qutip', 'qiskit_optimization', 'qiskit_machine_learning'}:
                raise ImportError('optional backend disabled by hermetic contract test')
    finder = OfflineBackends()
    sys.meta_path.insert(0, finder)
    names = ['app', 'app.core', 'app.services', 'app.models', 'app.exceptions', 'app.exceptions.domain',
             'app.types', 'app.routers', 'app.domains', 'app.domains.physics',
             'app.domains.physics.quantum', 'app.domains.physics.services', 'app.domains.physics.routers']
    for name in names:
        package = ModuleType(name)
        suffix = Path('atlas', *name.split('.'))
        package.__path__ = [str(ROOT / suffix), str(DEPENDENCIES / suffix)]
        monkeypatch.setitem(sys.modules, name, package)
    def load(name):
        spec = importlib.util.spec_from_file_location(name, source('atlas/' + name.replace('.', '/') + '.py'))
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
        return module
    sys.modules['app.models'].BaseResponse = load('app.models.models').BaseResponse
    contracts = load('app.domains.physics.quantum.input_contracts')
    legacy = load('app.domains.physics.quantum.quantum_algorithms_service')
    service = load('app.domains.physics.services.quantum_algorithms_service')
    router = load('app.domains.physics.routers.quantum_algorithms')
    app = FastAPI(); app.include_router(router.router)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield SimpleNamespace(client=client, router=router, legacy=legacy, service=service,
                                  contracts=contracts, load=load)
    finally:
        sys.meta_path.remove(finder)
        warnings.filters[:] = filters
        for name in set(sys.modules) - previous:
            if name == 'app' or name.startswith('app.'):
                sys.modules.pop(name, None)

VQE = {'hamiltonian': {'pauli_strings': ['ZI', 'IZ'], 'coefficients': [1, -2]}}

@pytest.mark.parametrize('method,path,payload,code', [
    ('post', '/qaoa/optimize', {'problem_type': 'max_cut', 'problem_data': {'graph': [[0,1],[1,0]]}}, 501),
    ('post', '/vqe/ground-state', VQE, 503),
    ('post', '/quantum-advantage', {'problem_size': 2, 'problem_type': 'optimization'}, 501),
    ('get', '/circuits', None, 501),
    ('get', '/backends', None, 200),
    ('get', '/health', None, 200),
])
def test_six_routes_have_explicit_offline_contracts(surface, method, path, payload, code):
    response = surface.client.request(method, '/quantum-algorithms' + path, json=payload)
    assert response.status_code == code, response.text
    body = response.json()
    if code != 200:
        assert body['success'] is False and body['result'] is None
        assert body['scientific_result_produced'] is False and body['code']
        assert not {'optimal_value', 'ground_state_energy'} & body.keys()
    elif path == '/health':
        assert body['status'] == 'degraded' and body['backend_self_tested'] is False
        assert body['vqe_http_available'] is False
    else:
        assert body['available_count'] == 0 and all(not x['available'] for x in body['backends'])

@pytest.mark.parametrize('hamiltonian', [
    {}, {'A': 1}, {'Z': True}, {'Z': '1'}, {'Z': 1e13}, {'ZZ': 1, 'X': 2},
    {'X' * 11: 1}, {'pauli_strings': ['Z', 'Z'], 'coefficients': [1, 2]},
    {'pauli_strings': ['Z'], 'coefficients': []}, {'pauli_strings': [1], 'coefficients': [1]},
])
def test_invalid_hamiltonians_rejected_before_backend(surface, hamiltonian):
    r = surface.client.post('/quantum-algorithms/vqe/ground-state', json={'hamiltonian': hamiltonian})
    assert r.status_code == 422 and r.json()['code'] == 'invalid_hamiltonian'

def test_overflow_json_coefficient_rejected(surface):
    r = surface.client.post('/quantum-algorithms/vqe/ground-state', content='{"hamiltonian":{"Z":1e999}}', headers={'content-type': 'application/json'})
    assert r.status_code == 422

@pytest.mark.parametrize('extra', [{'backend': 'pennylane'}, {'backend': 'statevector_simulator'},
    {'ansatz': 'EfficientSU2'}, {'optimizer': 'SLSQP'}, {'initial_point': [0.2]}])
def test_unsupported_options_are_not_silently_replaced(surface, extra):
    r = surface.client.post('/quantum-algorithms/vqe/ground-state', json={**VQE, **extra})
    assert r.status_code == 501 and r.json()['code'] == 'unsupported_solver_options'

@pytest.mark.parametrize('value', [True, 2.5, '2', 0, 11])
def test_qaoa_layer_contract_rejects_coercion(surface, value):
    r = surface.client.post('/quantum-algorithms/qaoa/optimize', json={'problem_type':'max_cut','problem_data':{},'p_layers':value})
    assert r.status_code == 422

def backend_ready(surface, monkeypatch, result=None, failure=None):
    service = surface.router.quantum_service
    service.available = True; service.qiskit_backend = object()
    calls = []
    def compute(*args, **kwargs):
        calls.append((args, kwargs))
        if failure is not None: raise failure
        return result
    monkeypatch.setattr(service, '_solve_vqe_qiskit', compute)
    return calls

def test_vqe_calls_real_public_solver_with_exact_request_mapping(surface, monkeypatch):
    calls = backend_ready(surface, monkeypatch, {'success':True,'backend':'qiskit',
        'ground_state_energy':-1.25,'optimal_parameters':[0.1,0.2], 'optimizer_evals':7,
        'ansatz_info':{'type':'hardware_efficient'}})
    r = surface.client.post('/quantum-algorithms/vqe/ground-state', json={**VQE,'optimizer':'SPSA','max_iterations':73})
    assert r.status_code == 200, r.text
    assert calls == [(({'ZI':1.0,'IZ':-2.0},2,'hardware_efficient','SPSA',73),{})]
    data = r.json()
    assert data['ground_state_energy'] == -1.25 and data['optimal_parameters'] == [0.1,0.2]
    assert data['hamiltonian_info']['terms'] == {'ZI':1.0,'IZ':-2.0}
    assert data['convergence_data'] == {'optimizer_evals':7}
    assert data['eigenstate'] is None and data['error'] is None
    assert data['energy_kind'] == 'variational_estimate_not_certified_ground_state'

@pytest.mark.parametrize('result', [
    {'success':False,'error':'backend failed'},
    {'success':True,'backend':'qiskit','optimal_parameters':[]},
    {'success':True,'backend':'qiskit','ground_state_energy':float('nan'),'optimal_parameters':[]},
    {'success':True,'backend':'qiskit','ground_state_energy':True,'optimal_parameters':[]},
    {'success':True,'backend':'qiskit','ground_state_energy':-1,'optimal_parameters':[float('inf')]},
    {'success':True,'backend':'other','ground_state_energy':-1,'optimal_parameters':[]},
])
def test_invalid_backend_results_never_become_fake_zeros(surface, monkeypatch, result):
    backend_ready(surface, monkeypatch, result)
    r = surface.client.post('/quantum-algorithms/vqe/ground-state', json=VQE)
    assert r.status_code == 502 and r.json()['result'] is None
    assert 'ground_state_energy' not in r.json()

def test_backend_exception_is_structured_failure(surface, monkeypatch):
    backend_ready(surface, monkeypatch, failure=AttributeError('fixture backend API mismatch'))
    r = surface.client.post('/quantum-algorithms/vqe/ground-state', json=VQE)
    assert r.status_code == 502 and r.json()['code'] == 'solver_execution_failed'

def test_openapi_and_examples_remain_available(surface):
    schema = surface.client.get('/openapi.json').json()
    assert '501' in schema['paths']['/quantum-algorithms/qaoa/optimize']['post']['responses']
    for code in ('501','502','503'):
        assert code in schema['paths']['/quantum-algorithms/vqe/ground-state']['post']['responses']
    r = surface.client.get('/quantum-algorithms/examples')
    assert r.status_code == 200 and r.json()['vqe_example']['ansatz'] == 'hardware_efficient'

def test_real_registry_mounts_primary_and_alias_paths(surface, monkeypatch):
    surface.load('app.routers.quantum_algorithms')
    registry = surface.load('app.routers.router_registry')
    config = next(x for x in registry.ROUTER_CONFIG['scientific'] if x['name']=='quantum_algorithms')
    monkeypatch.setattr(registry, 'ROUTER_CONFIG', {'scientific':[config]})
    app = FastAPI();registry.register_routers(app, {'domains':['scientific']})
    with TestClient(app) as c:
        for prefix in ('/api/quantum-algorithms','/api/scientific/quantum-algorithms','/api/v1/quantum-algorithms'):
            assert c.get(prefix+'/health').status_code == 200
            assert c.post(prefix+'/vqe/ground-state', json=VQE).status_code == 503

@pytest.mark.parametrize('branch', ['legacy','service'])
def test_pauli_factory_receives_canonical_input_not_an_identity_fallback(surface, monkeypatch, branch):
    module = getattr(surface, branch);calls=[]
    class Factory:
        @staticmethod
        def from_list(terms): calls.append(terms); return terms
    monkeypatch.setattr(module, 'SparsePauliOp', Factory)
    s=module.QuantumAlgorithmsService()
    assert s._dict_to_pauli_op({'Z':1,'ZI':2,'XX':-0.5},2)==[('ZI',3.0),('XX',-0.5)]
    assert len(calls)==1
    calls.clear()
    def broken(terms): calls.append(terms);raise module.QuantumError('fixture conversion failed')
    monkeypatch.setattr(Factory, 'from_list', broken)
    with pytest.raises(module.QuantumError):s._dict_to_pauli_op({'X':1},1)
    assert calls==[[('X',1.0)]]

@pytest.mark.parametrize('branch', ['legacy','service'])
@pytest.mark.parametrize('terms,n', [({'A':1},1),({'XX':1},1),({'Z':True},1),({'Z':float('nan')},1),({'Z':'1'},1),({'Z':1},True)])
def test_permissive_hamiltonian_inputs_rejected_in_both_copies(surface, branch, terms, n):
    s=getattr(surface,branch).QuantumAlgorithmsService()
    with pytest.raises(ValueError):s._dict_to_pauli_op(terms,n)
    with pytest.raises(ValueError):s._dict_to_pennylane_hamiltonian(terms,n)

@pytest.mark.parametrize('branch', ['legacy','service'])
def test_general_qaoa_unitary_does_not_ignore_its_hamiltonian(surface, branch):
    with pytest.raises(NotImplementedError,match='decomposition'):
        getattr(surface,branch).QuantumAlgorithmsService()._apply_problem_unitary({'XI':1},0.3,2)


def noise(surface):
    return surface.load('app.domains.physics.quantum.finite_noise_model').post_circuit_population_noise


def test_depolarization_creates_previously_unobserved_basis_states(surface):
    f = noise(surface)
    assert f({'0':1},1,'depolarizing',0.5) == {'0':0.75,'1':0.25}
    assert f({'11':1},2,'depolarizing',1) == dict.fromkeys(['00','01','10','11'],0.25)


def test_phase_damping_preserves_computational_basis_populations(surface):
    f = noise(surface)
    for gamma in (0,0.25,1):
        assert f({'0':0.3,'1':0.7},1,'phase_damping',gamma) == {'0':0.3,'1':0.7}


def test_independent_amplitude_decay_matches_binomial_oracle(surface):
    f = noise(surface)
    assert f({'11':1},2,'amplitude_damping',0.5) == dict.fromkeys(['00','01','10','11'],0.25)
    assert f({'10':1},2,'amplitude_damping',0.25) == {'00':0.25,'01':0.,'10':0.75,'11':0.}
    assert f({'00':0.5,'11':0.5},2,'amplitude_damping',1) == {'00':1.,'01':0.,'10':0.,'11':0.}

@pytest.mark.parametrize('model', ['depolarizing','amplitude_damping','phase_damping'])
def test_population_channels_preserve_mass_and_zero_noise(surface, model):
    f=noise(surface);initial={format(i,'03b'): (i+1)/36 for i in range(8)}
    assert f(initial,3,model,0)==initial
    result=f(initial,3,model,0.4)
    assert sum(result.values()) == pytest.approx(1,abs=1e-14)
    assert all(0<=v<=1 for v in result.values())

@pytest.mark.parametrize('probabilities,n,model,strength', [
    ({'0':1},1,'unknown',0.5), ({'0':1},1,[],0.5), ({'0':1},1,'depolarizing',True),
    ({'0':1},1,'depolarizing',float('nan')), ({'0':1},1,'depolarizing',10**500),
    ({'0':1},1,'depolarizing',-0.1), ({'0':1},1,'depolarizing',1.1),
    ({'0':1},13,'depolarizing',0.5), ({'00':1},1,'depolarizing',0.5),
    ({'0':True},1,'depolarizing',0.5), ({'0':0.5},1,'depolarizing',0.5),
    ({},1,'depolarizing',0.5), ({'0':float('inf')},1,'depolarizing',0.5),
])
def test_population_model_does_not_normalize_invalid_inputs_into_results(surface, probabilities,n,model,strength):
    with pytest.raises(ValueError):noise(surface)(probabilities,n,model,strength)

@pytest.mark.parametrize('relative', [
    'atlas/app/domains/physics/quantum/quantum_computing_service.py',
    'atlas/app/domains/physics/services/quantum_computing.py'])
def test_sibling_noise_adapters_fail_before_backend_and_use_shared_model(surface, relative):
    # Extract this production method only: importing the entire sibling module
    # would eagerly initialize unrelated optional quantum stacks.
    import ast
    from typing import Dict
    node=next(n for n in ast.walk(ast.parse(source(relative).read_text()))
              if isinstance(n,ast.FunctionDef) and n.name=='_simulate_noisy_circuit_impl')
    module=ast.Module(body=[node],type_ignores=[])
    namespace={'Dict':Dict,'QuantumError':surface.legacy.QuantumError}
    exec(compile(ast.fix_missing_locations(module),str(source(relative)),'exec'),namespace)
    fn=namespace[node.name];calls=[]
    fixture=SimpleNamespace(_simulate_ideal_circuit=lambda *args: calls.append(args) or {'0':1.})
    with pytest.raises(surface.legacy.QuantumError):fn(fixture,SimpleNamespace(num_qubits=1),'depolarizing',-1,100)
    assert calls==[]
    assert fn(fixture,SimpleNamespace(num_qubits=1),'depolarizing',0.5,100)=={'0':0.75,'1':0.25}

@pytest.mark.parametrize('branch', ['legacy','service'])
def test_pennylane_conversion_failure_never_substitutes_pauli_z(surface, monkeypatch, branch):
    module=getattr(surface,branch);calls=[]
    def broken(coeffs,operators):
        calls.append((coeffs,operators));raise module.QuantumError('fixture conversion failure')
    monkeypatch.setattr(module,'qml',SimpleNamespace(PauliX=lambda i:('X',i),Hamiltonian=broken),raising=False)
    with pytest.raises(module.QuantumError):
        module.QuantumAlgorithmsService()._dict_to_pennylane_hamiltonian({'X':2},1)
    assert calls==[([2.0],[('X',0)])]

@pytest.mark.parametrize('branch', ['legacy','service'])
def test_pennylane_qaoa_reports_unimplemented_unitary_without_false_success(surface, monkeypatch, branch):
    import numpy as np
    module=getattr(surface,branch)
    class Optimizer:
        def step_and_cost(self,fn,params):return params,fn(params)
    qml=SimpleNamespace(qnode=lambda device:lambda fn:fn,Hadamard=lambda **kw:None,
        AdamOptimizer=lambda **kw:Optimizer(),GradientDescentOptimizer=lambda **kw:Optimizer())
    monkeypatch.setattr(module,'qml',qml,raising=False);monkeypatch.setattr(module,'pnp',np,raising=False)
    s=module.QuantumAlgorithmsService()
    result=s._solve_qaoa_pennylane(object(),2,1,'adam',1)
    assert result['success'] is False and 'decomposition' in result['error']
    assert 'optimal_value' not in result


@pytest.mark.parametrize('branch', ['legacy', 'service'])
def test_vqe_backend_uses_optimal_point_without_requiring_an_eigenstate(surface, monkeypatch, branch):
    """Backend API doubles exercise the full solver body, not quantum physics."""
    import numpy as np
    module = getattr(surface, branch)
    s = module.QuantumAlgorithmsService()
    backend = s.qiskit_backend = object()
    calls = []
    def estimator(**kwargs):
        assert kwargs == ({'backend': backend} if branch == 'legacy' else {})
        return 'estimator'
    ansatz = SimpleNamespace(num_parameters=2, depth=lambda: 3)
    def solve(operator):
        assert operator == [('Z', 1.0)]
        # Deliberately realistic parameter mapping: dictionaries have no tolist.
        return SimpleNamespace(optimal_point=np.array([0.25, 0.5]),
                               optimal_parameters={object():0.25, object():0.5},
                               optimal_value=-0.75, optimizer_evals=3)
    def vqe(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(compute_minimum_eigenvalue=solve)
    for name, value in {'Estimator':estimator, 'TwoLocal':lambda **kw:ansatz,
                        'COBYLA':lambda **kw:'optimizer', 'VQE':vqe,
                        'SparsePauliOp':SimpleNamespace(from_list=lambda x:x)}.items():
        monkeypatch.setattr(module, name, value, raising=False)
    result = s._solve_vqe_qiskit({'Z':1}, 1, 'hardware_efficient', 'COBYLA', 50)
    assert calls == [{'estimator':'estimator','ansatz':ansatz,'optimizer':'optimizer'}]
    assert result['success'] and result['optimal_parameters'] == [0.25,0.5]
    assert result['eigenstate'] is None and result['ground_state_energy'] == -0.75


@pytest.mark.parametrize('field', ['optimizer_evals', 'ansatz_info'])
def test_nonfinite_nested_backend_metadata_rejected(surface, monkeypatch, field):
    value = float('nan') if field == 'optimizer_evals' else {'depth':float('inf')}
    backend_ready(surface, monkeypatch, {'success':True, 'backend':'qiskit',
        'ground_state_energy':-1.0, 'optimal_parameters':[0.1], field:value})
    r = surface.client.post('/quantum-algorithms/vqe/ground-state', json=VQE)
    assert r.status_code == 502 and r.json()['scientific_result_produced'] is False


@pytest.mark.parametrize('name', ['quantum_computing', 'quantum_physics'])
@pytest.mark.parametrize('path', ['/', '/info', '/examples'])
def test_sibling_http_serialization_preserves_real_data(surface, name, path):
    module = surface.load('app.domains.physics.routers.' + name)
    app = FastAPI();app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get(path)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['success'] and isinstance(body['data'], dict) and body['data']
    assert body['message']


@pytest.mark.parametrize('module_name', ['app.domains.physics.quantum.quantum_computing_service',
                                        'app.domains.physics.services.quantum_computing'])
def test_public_noise_uses_exactly_one_ideal_sample(surface, monkeypatch, module_name):
    import asyncio
    module = surface.load(module_name)
    s = module.QuantumComputingService();s.qiskit_available = True
    circuit = SimpleNamespace(num_qubits=2, depth=lambda:3, size=lambda:4)
    calls = []
    monkeypatch.setattr(s, '_create_bell_circuit', lambda:circuit)
    def sample(*args):
        calls.append(args)
        return {'00':0.25,'11':0.75} if len(calls)==1 else {'00':1.0}
    monkeypatch.setattr(s, '_simulate_ideal_circuit', sample)
    result = asyncio.run(s.simulate_noisy_circuit('bell', 'depolarizing', 0, 100))
    assert len(calls) == 1
    assert result['comparison_metrics']['total_variation_distance'] == 0
    assert result['comparison_metrics']['fidelity'] == pytest.approx(1)
    assert result['noisy_results'] == {'00':0.25,'01':0.,'10':0.,'11':0.75}
    assert result['comparison_metrics']['noise_scope'] == 'post_circuit_computational_basis_populations'


@pytest.mark.parametrize('method,n', [('_create_bell_circuit',2), ('_create_simple_grover_circuit',2), ('_create_random_circuit',3)])
@pytest.mark.parametrize('module_name', ['app.domains.physics.quantum.quantum_computing_service',
                                        'app.domains.physics.services.quantum_computing'])
def test_noise_circuits_allocate_measurement_bits_once(surface, monkeypatch, method, n, module_name):
    module = surface.load(module_name)
    class Circuit:
        def __init__(self, qubits, clbits=0):self.qubits=qubits;self.clbits=clbits
        def __getattr__(self, key):return lambda *a,**kw:None
        def measure_all(self):self.clbits += self.qubits
    monkeypatch.setattr(module, 'QuantumCircuit', Circuit, raising=False)
    circuit = getattr(module.QuantumComputingService(), method)()
    assert circuit.qubits == n and circuit.clbits == n


@pytest.mark.parametrize('extra', [{'noise_strength':True}, {'noise_strength':'0.5'}, {'noise_strength':[]},
                                  {'shots':True}, {'shots':1.5}, {'shots':100001}, {'noise_model':{}}, {'circuit_type':[]}])
def test_noise_http_validates_before_backend(surface, monkeypatch, extra):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    def forbidden(*args, **kwargs):raise AssertionError('invalid request reached backend')
    monkeypatch.setattr(module.service, 'simulate_noisy_circuit', forbidden)
    app=FastAPI();app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        r=client.post('/noisy-simulation', json={'qubits':2,'parameters':extra})
    assert r.status_code == 400, r.text


def test_noise_http_preserves_population_results_and_scope(surface, monkeypatch):
    module=surface.load('app.domains.physics.routers.quantum_computing')
    s=module.service;s.qiskit_available=True
    monkeypatch.setattr(s, '_create_bell_circuit', lambda:SimpleNamespace(num_qubits=2,depth=lambda:3,size=lambda:4))
    monkeypatch.setattr(s, '_simulate_ideal_circuit', lambda *a:{'00':1.})
    app=FastAPI();app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        r=client.post('/noisy-simulation',json={'qubits':2,'parameters':{'noise_strength':0.5}})
    assert r.status_code == 200, r.text
    data=r.json()['data']
    assert data['noisy_results'] == {'00':0.625,'01':0.125,'10':0.125,'11':0.125}
    assert data['noise_modeling_info']['hardware_calibrated'] is False
    assert 'hardware_context' not in data


def test_health_is_degraded_when_only_non_http_backend_available(surface):
    s=surface.router.quantum_service;s.available=True;s.pennylane_device=object()
    data=surface.client.get('/quantum-algorithms/health').json()
    assert data['backend_available'] is True and data['vqe_http_available'] is False
    assert data['status'] == 'degraded'
