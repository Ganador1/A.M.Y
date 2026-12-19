import json
from pathlib import Path

import pytest

from experiments.wire_ablation_v2_native_20260910.adapter import decode_wire, request_payload, materialize


REQUEST={'name':'amy_population_comparison_lab','arguments':{'case':'base','parameters':{'p0':'1/4','wAA':'1','wAa':'2','waa':'1','generations':3},'prediction':'increase'}}


def test_same_choice_and_native_action_across_wire_encodings():
    native={'done':True,'message':{'tool_calls':[{'function':REQUEST}]}}
    compact={'done':True,'message':{'content':json.dumps(REQUEST)}}
    a=decode_wire(native,'tool_calls');b=decode_wire(compact,'compact_json')
    assert a==b
    assert materialize(*a,[])==materialize(*b,[])


@pytest.mark.parametrize('message',[
    {'content':'{"name":"finish_session","name":"bad","arguments":{}}'},
    {'content':json.dumps({**REQUEST,'extra':True})},
    {'content':'```json\n'+json.dumps(REQUEST)+'\n```'},
    {'content':json.dumps(REQUEST),'tool_calls':[{'function':REQUEST}]},
    {'content':json.dumps({'name':'amy_population_comparison_lab','arguments':'not an object'})},
])
def test_compact_rejects_ambiguous_or_wrong_envelope(message):
    with pytest.raises(ValueError):decode_wire({'done':True,'message':message},'compact_json')


@pytest.mark.parametrize('wire',['tool_calls','compact_json'])
def test_neither_arm_repairs_incomplete_response(wire):
    with pytest.raises(ValueError,match='Incomplete'):
        decode_wire({'done_reason':'length','message':{'content':json.dumps(REQUEST),'tool_calls':[{'function':REQUEST}]}},wire)


def test_same_observations_limits_and_science_contract():
    visible={'cycle':1,'ledger':{'receipts':[]}}
    a=request_payload('glm-5.3',visible,'tool_calls');b=request_payload('glm-5.3',visible,'compact_json')
    for k in ('model','stream','think','options'):assert a[k]==b[k]
    assert a['messages'][1]==b['messages'][1]
    assert b['messages'][0]['content'].startswith(a['messages'][0]['content'])
    assert 'tools' in a and 'format' not in a
    assert 'tools' not in b and b['format']=='json'
    assert visible=={'cycle':1,'ledger':{'receipts':[]}}


def test_scientific_gates_unchanged_from_retained_pilot():
    root=Path(__file__).resolve().parents[1]/'experiments'
    for name in ('bio_lab.py','bio_validator.py'):
        assert (root/'typed_biology_native_20260909'/name).read_bytes()==(root/'wire_ablation_v2_native_20260910'/name).read_bytes()


def test_interface_is_explicit_in_launcher():
    pytest.importorskip("highspy", reason="needs the HiGHS solver (pip install highspy)")
    from experiments.wire_ablation_v2_native_20260910 import launch
    launch.configure('glm-5.2','biology','compact_json');assert launch.WIRE=='compact_json'
    with pytest.raises(ValueError):launch.configure('glm-5.2','biology','other')
