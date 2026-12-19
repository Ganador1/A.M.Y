"""Offline route, gate-sequence and trust-boundary regressions; no quantum SDK or LLM."""
import asyncio
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

spec=importlib.util.spec_from_file_location('api_contract_fixtures', Path(__file__).with_name('test_quantum_api_integrity_v3.py'))
fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)
surface=fixtures.surface


class MatrixCircuit:
    """Independent, tiny dense simulator for the actual emitted H/X/CZ gates."""
    def __init__(self,n):
        self.n=n;self.state=np.zeros(2**n,dtype=complex);self.state[0]=1
    def _one(self,matrix,q):
        op=np.array([[1.]])
        for wire in reversed(range(self.n)):
            op=np.kron(op,matrix if wire==q else np.eye(2))
        self.state=op@self.state
    def h(self,q):self._one(np.array([[1,1],[1,-1]])/np.sqrt(2),q)
    def x(self,q):self._one(np.array([[0,1],[1,0]]),q)
    def cz(self,a,b):
        self.state=np.array([(-v if i&(1<<a) and i&(1<<b) else v) for i,v in enumerate(self.state)])


def grover_function(surface,monkeypatch,branch):
    if branch=='module':
        module=surface.load('app.domains.physics.quantum.algorithms.grover')
        monkeypatch.setattr(module,'QISKIT_AVAILABLE',True)
        fn=module.create_grover_search_qiskit
    else:
        module=surface.load('app.domains.physics.services.quantum_computing')
        service=module.QuantumComputingService();service.qiskit_available=True
        fn=service.create_grover_search_qiskit
    monkeypatch.setattr(module,'QuantumCircuit',MatrixCircuit,raising=False)
    monkeypatch.setattr(module,'Statevector',SimpleNamespace(from_instruction=lambda qc:SimpleNamespace(data=qc.state)),raising=False)
    return fn


@pytest.mark.parametrize('target',['00','01','10','11'])
@pytest.mark.parametrize('branch',['module','legacy'])
def test_two_qubit_grover_matches_dense_oracle(surface,monkeypatch,target,branch):
    result=grover_function(surface,monkeypatch,branch)(2,target)
    expected=np.zeros(4);expected[int(target,2)]=1
    assert result['results']['probabilities']==pytest.approx(expected,abs=1e-12)
    assert result['results']['success_probability']==pytest.approx(1)


@pytest.mark.parametrize('branch',['module','legacy'])
@pytest.mark.parametrize('n,target',[(3,'101'),(True,'11'),(2,'1'),(2,'1X'),(2,11)])
def test_grover_never_coerces_the_requested_problem(surface,monkeypatch,branch,n,target):
    fn=grover_function(surface,monkeypatch,branch)
    try:result=fn(n,target)
    except ValueError:return
    assert 'error' in result and 'results' not in result


def test_grover_single_registered_contract_supports_both_clients(surface,monkeypatch):
    module=surface.load('app.domains.physics.routers.quantum_computing')
    calls=[]
    async def simple(request):calls.append(('query',request));return {'results':{'success_probability':1}}
    async def multiple(**kw):calls.append(('body',kw));return {'success_probability':0.5,'quantum_speedup':None}
    monkeypatch.setattr(module.service,'process_request',simple)
    monkeypatch.setattr(module.service,'simulate_grover_search',multiple)
    app=FastAPI();app.include_router(module.router)
    routes=[r for r in module.router.routes if getattr(r,'path',None)=='/grover-search']
    assert len(routes)==1
    with TestClient(app,raise_server_exceptions=False) as c:
        assert c.post('/grover-search?n_qubits=2&target_state=01').status_code==200
        assert c.post('/grover-search',json={'qubits':3,'parameters':{'marked_items':[1,3]}}).status_code==200
        assert c.post('/grover-search?target_state=01',json={'qubits':3}).status_code==422
        schema=c.get('/openapi.json').json()['paths']['/grover-search']['post']
    assert 'requestBody' in schema and {p['name'] for p in schema['parameters']}=={'n_qubits','target_state'}
    assert calls==[('query',{'operation':'create_grover_search_qiskit','n_qubits':2,'target_state':'01'}),
                   ('body',{'database_size':8,'marked_items':[1,3],'max_iterations':50})]


@pytest.mark.parametrize('payload',[{'error':'Qiskit not available'}, {'status':'unavailable'},
    {'success':True,'result':{'error':'solver failed'}}, {'success':True,'scientific_result_produced':False},
    {'success':'false'}, {'status':'ERROR'}, {'status':'unsupported'}, {'error':{'code':'missing_backend'}},
    '{"success":false,"success":true}', '{"success":true,"energy":NaN}'])
def test_structured_failures_are_never_usable(payload):
    from core.atlas_tools import assess_tool_output
    output=json.dumps(payload) if isinstance(payload,dict) else payload
    result=assess_tool_output(output,'service_quantumcomputingservice')
    assert result['usable'] is False and result['evidence_level']=='none'
    assert result['certificate_verified'] is False


@pytest.mark.parametrize('payload',[{'success':True,'error_estimate':0.02}, {'success':True,'error':0.02},
    {'result':{'measurement':{'status':'unavailable'}}}, {'status':'hypothesis','certificate_verified':True}])
def test_observations_and_self_certification_remain_operational_only(payload):
    from core.atlas_tools import assess_tool_output
    result=assess_tool_output(json.dumps(payload),'unknown_tool')
    assert result['usable'] and result['evidence_level']=='operational_only'
    assert not result['certificate_verified'] and not result['scientific_truth_verified']


@pytest.mark.parametrize('mutation',[lambda r:r.pop('success'),lambda r:r.update(success=1),
    lambda r:r['assessment'].pop('usable'),lambda r:r['assessment'].update(usable=1),
    lambda r:r.update(result='different bytes'),lambda r:r.update(result='{"status":"unavailable"}')])
def test_receipt_requires_explicit_success_and_matching_summary(mutation):
    from core.experiment_context import compact_receipt
    r={'experiment_id':'fixture','tool_name':'fixture','result':'raw','success':True,
       'assessment':{'usable':True,'certificate_verified':True,'input_bound':True,
                     'verified_summary':{'raw_output_sha256':hashlib.sha256(b'raw').hexdigest()}}}
    mutation(r)
    receipt=compact_receipt(r)
    assert receipt['certificate_verified'] is False and 'verified_summary' not in receipt


@pytest.mark.parametrize('exit_code',[1,None,True])
def test_nonzero_or_unknown_execution_cannot_produce_verified_tool_record(tmp_path,exit_code):
    from cognition.math_discovery import CampaignStore,DiscoveryGatekeeper
    from cognition.math_discovery.tools.recording import ToolRecorder
    from cognition.math_discovery.tools.models import VerificationStatus
    store=CampaignStore.create(tmp_path,'fixture',problem='x',protocol={})
    result=ToolRecorder(store).record(job_id='j',agent_id='a',tool_name='z3_unsat_check',command='fixture',
        stdin=b'fixture',stdout=b'unsat',stderr=b'',exit_code=exit_code,duration_seconds=0,
        status=VerificationStatus.PROVEN,summary='fixture',metadata={'truth_verified':True})
    assert result.status is VerificationStatus.ERROR
    assert result.metadata['truth_verified'] is False and result.metadata['result_verified'] is False
    assert DiscoveryGatekeeper(store).computational((result,)).passed is False


@pytest.mark.parametrize('status_name',['ERROR','UNKNOWN','PROVEN','DISPROVEN'])
def test_tool_metadata_cannot_self_assert_claim_truth(tmp_path,status_name):
    from cognition.math_discovery import CampaignStore
    from cognition.math_discovery.tools.recording import ToolRecorder
    from cognition.math_discovery.tools.models import VerificationStatus
    store=CampaignStore.create(tmp_path,'fixture',problem='x',protocol={})
    r=ToolRecorder(store).record(job_id='j',agent_id='a',tool_name='fixture',command='fixture',
        stdin=b'',stdout=b'',stderr=b'',exit_code=0,duration_seconds=0,status=VerificationStatus(status_name),
        summary='fixture',metadata={'truth_verified':True})
    assert r.metadata['truth_verified'] is False


@pytest.mark.parametrize('branch',['quantum.quantum_computing_service','services.quantum_computing'])
@pytest.mark.parametrize('size,items,iterations',[(4,[1,1],2),(1,[0],1),(4,[True],1),(4,[1.0],1),
    (4,[1],-1),(4,[1],True),(2**21,[1],1),('4',[1],1)])
def test_general_grover_validates_before_backend(surface,branch,size,items,iterations):
    module=surface.load('app.domains.physics.'+branch)
    s=module.QuantumComputingService()
    r=asyncio.run(s.simulate_grover_search(size,items,iterations))
    assert 'error' in r and r['error']!='Qiskit not available'


@pytest.mark.parametrize('branch',['quantum.quantum_computing_service','services.quantum_computing'])
@pytest.mark.parametrize('method',['_apply_grover_oracle','_apply_grover_diffuser'])
def test_general_grover_does_not_swallow_circuit_failures(surface,branch,method):
    module=surface.load('app.domains.physics.'+branch)
    s=module.QuantumComputingService()
    class BrokenCircuit:
        def __getattr__(self,key):
            def fail(*a,**kw):raise module.QuantumError('fixture gate failed')
            return fail
    args=(BrokenCircuit(),[0,1])+(([1],4) if method.endswith('oracle') else ())
    with pytest.raises(module.QuantumError):getattr(s,method)(*args)


@pytest.mark.parametrize('extra',[{'database_size':4},{'marked_items':[1,1]}, {'max_iterations':-1},
                                  {'marked_items':[True]}, {'database_size':'8'}])
def test_json_grover_rejects_wrong_or_ambiguous_problem(surface,monkeypatch,extra):
    module=surface.load('app.domains.physics.routers.quantum_computing')
    async def forbidden(**kw):raise AssertionError('invalid request reached backend')
    monkeypatch.setattr(module.service,'simulate_grover_search',forbidden)
    app=FastAPI();app.include_router(module.router)
    with TestClient(app,raise_server_exceptions=False) as c:
        r=c.post('/grover-search',json={'qubits':3,'parameters':extra})
    assert r.status_code==422,r.text


@pytest.mark.parametrize('raw,require_certificate',[
    ('{"error":"Qiskit not available"}',False),
    ('{"success":true,"result":{"status":"unavailable"}}',False),
    ('{"status":"hypothesis","certificate_verified":true,"claim":"2+2=5"}',True),
])
async def test_worker_to_reflection_to_ledger_preserves_non_certificate(tmp_path,monkeypatch,raw,require_certificate):
    from core.atlas_tools import AtlasTools
    import core.atlas_tools as tools
    from core.heartbeat import Heartbeat
    from core.provenance import ProvenanceManager
    from core.execution_evidence import EvidenceRun,verify_run
    from memory.episodic import EpisodicMemory
    from memory.semantic import SemanticMemory
    from cognition.reflection import ReflectionModule
    from cognition.math_discovery import CampaignStore,CampaignLedger,Claim
    from cognition.math_discovery.tools.recording import ToolRecorder
    from cognition.math_discovery.tools.models import VerificationStatus
    manager=ProvenanceManager(tmp_path/'experiments')
    monkeypatch.setattr('core.provenance.get_provenance_manager',lambda:manager)
    # Preflight policy and worker I/O are explicit fixtures; actual tool wrapper,
    # heartbeat dispatch, classifier, receipts, disk memory and ledger run below.
    monkeypatch.setattr(tools,'_evaluate_atlas_misuse_or_fail_closed',lambda **kw:{'allowed':True})
    monkeypatch.setattr(tools,'_evaluate_safety_or_fail_closed',lambda **kw:{'allowed':True})
    worker=AtlasTools.__new__(AtlasTools)
    worker.available=True;worker._req_id=0;worker._worker=None;worker._worker_ready=False
    worker._ensure_worker=AsyncMock();worker._send_request=AsyncMock(return_value={'result':raw})
    ep=EpisodicMemory({'episodic_log_path':str(tmp_path/'episodes.jsonl')})
    sem=SemanticMemory({'knowledge_graph_path':str(tmp_path/'memory.json')})
    world=SimpleNamespace(update_with_observations=AsyncMock(),prune_low_confidence=AsyncMock())
    goals=SimpleNamespace(mission_id=None,push_subgoal=AsyncMock())
    deps=dict.fromkeys(('world_model','goal_stack','curiosity','reflection','reasoning','workspace',
        'episodic_memory','semantic_memory','procedural_memory','skill_library','web_sensor','time_sensor',
        'breakthrough_detector','report_generator'))
    deps.update(world_model=world,goal_stack=goals,episodic_memory=ep,semantic_memory=sem)
    hb=Heartbeat(config={'base_interval_seconds':0,'allowed_actions':['run_scientific_tool'],
                        'allowed_scientific_tools':['fixture_tool'],'require_tool_certificate':require_certificate},**deps)
    hb._atlas_tools=worker
    run=EvidenceRun(tmp_path/'evidence',metadata={'fixture':True,'model_calls':0,'worker_IO_doubled':True})
    with run.activate():
        result=await hb._act({'action_type':'run_scientific_tool','tool_name':'fixture_tool',
                             'tool_input':'{}','domain':'mathematics'})
        assert result['success'] is False and result['assessment']['certificate_verified'] is False
        world.update_with_observations.assert_not_awaited()
        receipt=hb._experiment_receipts[result['experiment_id']]
        assert receipt['execution_success'] is False and not receipt['certificate_verified']
        reflection=ReflectionModule(ep,sem);reflection.reasoning_engine=object()
        reflection._extract_patterns_llm=AsyncMock(return_value={'insights':[{
            'topic':'fixture','content':'2+2=5','confidence':1,
            'experiment_ids':[result['experiment_id']],'truth_verified':True}]})
        await reflection.reflect(world,goals,experiment_receipts=hb._experiment_receipts)
        await sem.flush()
    assert not sem.facts
    assert all(c['verification_status']=='unverified_model_claim' for c in sem.claims.values())
    seal=run.seal();assert verify_run(run.path,expected_root=seal['root_sha256'])['integrity_verified']
    store=CampaignStore.create(tmp_path/'campaign-fixture','local',problem='2+2=5',protocol={})
    ledger=CampaignLedger(store);claim=Claim('2+2=5','arithmetic','proposer');ledger.create_claim(claim)
    r=ToolRecorder(store).record(job_id='reviewer',agent_id='fixture',tool_name='lean_compile',command='fixture',
        stdin=b'2+2=5',stdout=raw.encode(),stderr=b'',exit_code=0,duration_seconds=0,
        status=VerificationStatus.UNKNOWN,summary='unverified observation',metadata={'truth_verified':True})
    with pytest.raises(ValueError,match='successful PROVEN'):
        ledger.require_formal_receipt(claim,reviewer_job_id='reviewer',evidence_hashes=r.evidence_hashes,
                                     verification_method='lean',verification_event_hash=r.event_hash)
    assert ledger.claims()[claim.claim_id].truth_verified is False
    assert (manager.base_dir/result['experiment_id']/'output.txt').read_text()==raw


@pytest.mark.parametrize('exit_code',[1,None,True])
def test_direct_gate_cannot_bypass_recorder_failure(tmp_path,exit_code):
    from cognition.math_discovery import CampaignStore,DiscoveryGatekeeper,ToolResult,VerificationStatus
    store=CampaignStore.create(tmp_path,'fixture',problem='x',protocol={})
    artifact=store.artifacts.write('observation.txt',b'not a proof','text/plain')
    result=ToolResult('fixture',VerificationStatus.PROVEN,'j','a','fixture','f'*64,(artifact,),exit_code,0)
    assert not DiscoveryGatekeeper(store).computational((result,)).passed


@pytest.mark.parametrize('payload,code', [
    ({'qubits': True}, 422), ({'qubits': '2'}, 422),
    ({'qubits': 2, 'marked_items': [1]}, 422),
    ({'qubits': 2, 'parameters': {'shots': 100}}, 422),
    ({'qubits': 2, 'shots': 100}, 501),
    ({'qubits': 2, 'framework': 'cirq'}, 501),
])
def test_grover_rejects_silently_ignored_options(surface, monkeypatch, payload, code):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    async def forbidden(**kw):
        raise AssertionError('unsupported request reached backend')
    monkeypatch.setattr(module.service, 'simulate_grover_search', forbidden)
    app = FastAPI(); app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post('/grover-search', json=payload)
    assert response.status_code == code, response.text


def test_registered_wrapper_dispatches_main_and_aliases(surface, monkeypatch):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    surface.load('app.routers.quantum_computing')
    registry = surface.load('app.routers.router_registry')
    config = next(row for rows in registry.ROUTER_CONFIG.values() for row in rows
                  if row['name'] == 'quantum_computing')
    # Retain the real selected config, resolver, importer, and mounting logic.
    monkeypatch.setattr(registry, 'ROUTER_CONFIG', {'fixture': [config]})
    calls = []
    async def simple(request):
        calls.append(request)
        return {'results': {'success_probability': 1}}
    monkeypatch.setattr(module.service, 'process_request', simple)
    app = FastAPI(); registry.register_routers(app, {'domains': ['fixture']})
    with TestClient(app, raise_server_exceptions=False) as client:
        for prefix in [config['prefix'], *config['aliases']]:
            response = client.post(prefix + '/grover-search?target_state=10')
            assert response.status_code == 200, response.text
        schema = client.get('/openapi.json').json()
    assert len(calls) == 3 and all(c['target_state'] == '10' for c in calls)
    assert len([p for p in schema['paths'] if p.endswith('/grover-search')]) == 3


@pytest.mark.parametrize('output', [
    '[{"status":"unavailable"}]', '{"result":[{"success":false}]}',
    '{"success":true,"energy":1e999}',
])
def test_array_envelopes_and_overflow_remain_failed(output):
    from core.atlas_tools import assess_tool_output
    assert assess_tool_output(output, 'unknown')['usable'] is False


@pytest.mark.parametrize('branch', ['quantum.quantum_computing_service', 'services.quantum_computing'])
@pytest.mark.parametrize('iterations,expected', [(0, .25), (1, 1.)])
def test_general_grover_real_gate_sequence_and_zero_iterations(surface, monkeypatch, branch, iterations, expected):
    import sys
    from types import ModuleType
    module = surface.load('app.domains.physics.' + branch)
    service = module.QuantumComputingService(); service.qiskit_available = True
    class Circuit(MatrixCircuit):
        def __init__(self, qreg, creg):
            super().__init__(len(qreg))
        def h(self, q):
            for bit in q if isinstance(q, list) else [q]:
                super().h(bit)
        def x(self, q):
            for bit in q if isinstance(q, list) else [q]:
                super().x(bit)
        def mcx(self, controls, target):
            result = self.state.copy()
            for state, amplitude in enumerate(self.state):
                if all(state & (1 << q) for q in controls):
                    result[state ^ (1 << target)] = amplitude
            self.state = result
        def measure(self, *args): pass
        def depth(self): return 0  # Introspection is outside this numerical test.
        def size(self): return 0
    qiskit = ModuleType('qiskit')
    qiskit.QuantumCircuit = Circuit
    qiskit.QuantumRegister = qiskit.ClassicalRegister = lambda n, name: list(range(n))
    aer = ModuleType('qiskit_aer')
    def run(qc, shots):
        counts = {format(i, '02b'): round(float(abs(v)**2) * shots) for i, v in enumerate(qc.state)}
        return SimpleNamespace(result=lambda: SimpleNamespace(get_counts=lambda circuit: counts))
    aer.Aer = SimpleNamespace(get_backend=lambda name: SimpleNamespace(run=run))
    monkeypatch.setitem(sys.modules, 'qiskit', qiskit)
    monkeypatch.setitem(sys.modules, 'qiskit_aer', aer)
    result = asyncio.run(service.simulate_grover_search(4, [1], iterations))
    assert result['iterations_performed'] == iterations
    assert result['success_probability'] == pytest.approx(expected)
    assert result['theoretical_success_probability'] == pytest.approx(expected)
    assert result['quantum_speedup'] is None and result['advantage_verified'] is False


@pytest.mark.parametrize('branch', ['quantum.quantum_computing_service', 'services.quantum_computing'])
def test_missing_aer_is_explicit_even_if_core_sdk_available(surface, monkeypatch, branch):
    module = surface.load('app.domains.physics.' + branch)
    service = module.QuantumComputingService(); service.qiskit_available = True
    result = asyncio.run(service.simulate_grover_search(4, [1]))
    assert 'backend unavailable' in result['error'] and 'success_probability' not in result


@pytest.mark.parametrize('body', [None, {'qubits': 2}])
def test_grover_unavailable_http_returns_explicit_error_without_result(surface, body):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    app = FastAPI(); app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post('/grover-search', json=body)
    assert response.status_code == 400, response.text
    assert response.json()['detail'] and 'data' not in response.json()


def test_process_dispatch_defaults_match_two_qubit_contract(surface, monkeypatch):
    import importlib
    module = surface.load('app.domains.physics.quantum.quantum_computing_service')
    algorithms = importlib.import_module('app.domains.physics.quantum.algorithms')
    calls = []
    def solve(n_qubits, target_state):
        calls.append((n_qubits, target_state))
        return {'fixture': True}
    monkeypatch.setattr(algorithms, 'create_grover_search_qiskit', solve)
    assert asyncio.run(module.QuantumComputingService().process_request(
        {'operation': 'create_grover_search_qiskit'})) == {'fixture': True}
    assert calls == [(2, '11')]


BELL_QFT_ROUTES = [
    ('POST', '/bell-state?framework=qiskit', 'create_bell_state_qiskit'),
    ('POST', '/bell-state?framework=cirq', 'create_bell_state_cirq'),
    ('POST', '/quantum-fourier-transform?n_qubits=2', 'create_quantum_fourier_transform_qiskit'),
    ('GET', '/quick-bell/qiskit', 'create_bell_state_qiskit'),
    ('GET', '/quick-bell/cirq', 'create_bell_state_cirq'),
]


@pytest.mark.parametrize('method,path,operation', BELL_QFT_ROUTES)
def test_sibling_adapters_preserve_backend_data(surface, monkeypatch, method, path, operation):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    calls = []
    probabilities = {'00': .75, '11': .25}  # Explicit contract fixture, not a Bell result.
    async def process(request):
        calls.append(request)
        return {'results': {'probabilities': probabilities}, 'fixture': True}
    monkeypatch.setattr(module.service, 'process_request', process)
    app = FastAPI(); app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.request(method, path)
    assert response.status_code == 200, response.text
    assert calls == [{'operation': operation, **({'n_qubits': 2} if 'fourier' in path else {})}]
    data = response.json()['data']
    if 'quick-bell' in path:
        assert data['measurement_probabilities'] == probabilities
        assert data['entanglement_verified'] is False
    else:
        assert data['results']['probabilities'] == probabilities and data['fixture'] is True


@pytest.mark.parametrize('method,path,operation', BELL_QFT_ROUTES)
def test_sibling_adapters_missing_backend_is_explicit(surface, method, path, operation):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    app = FastAPI(); app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.request(method, path)
    assert response.status_code == 400, response.text
    assert response.json()['detail'] and 'data' not in response.json()


@pytest.mark.parametrize('probabilities', [None, [], [.5, .5], {'00': .75}, {'00': True}, {'00': float('nan')}])
def test_quick_bell_never_substitutes_invalid_output_with_textbook_numbers(surface, monkeypatch, probabilities):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    async def process(request): return {'results': {'probabilities': probabilities}}
    monkeypatch.setattr(module.service, 'process_request', process)
    app = FastAPI(); app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get('/quick-bell/qiskit')
    assert response.status_code == 502 and 'data' not in response.json(), response.text


def test_quick_bell_accepts_statevector_probability_order(surface, monkeypatch):
    module = surface.load('app.domains.physics.routers.quantum_computing')
    async def process(request): return {'results': {'probabilities': [.75, 0, 0, .25]}}
    monkeypatch.setattr(module.service, 'process_request', process)
    app = FastAPI(); app.include_router(module.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get('/quick-bell/qiskit')
    assert response.status_code == 200, response.text
    assert response.json()['data']['measurement_probabilities'] == {'00': .75, '01': 0, '10': 0, '11': .25}
