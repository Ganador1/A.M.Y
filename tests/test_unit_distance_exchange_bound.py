import copy
import pytest
from experiments.unit_distance_exchange_bound_20260910.produce import construct
from experiments.unit_distance_exchange_bound_20260910.verify import verify_certificate

def example():
    points=[[i,0,0,0] for i in range(8)]
    return construct({'pool':points,'pool_edges':[[i,i+1] for i in range(7)],'baseline':{'points':points[:4]}})

def test_incident_union_matches_degree_subtraction():
    expected,c=example();r=verify_certificate(c,expected)
    assert r['valid'] and r['baseline_edges']==3 and len(r['rows'])==4

@pytest.mark.parametrize('mutation',['bound','input','geometry','witness','boolean'])
def test_altered_certificate_rejected(mutation):
    expected,c=example();c=copy.deepcopy(c)
    if mutation=='bound':c['rows'][2]['minimum_edges_lost']+=1
    elif mutation=='input':expected['baseline_points'][0]=[7,0,0,0]
    elif mutation=='geometry':c['pool_edges']+=1
    elif mutation=='witness':c['rows'][1]['minimum_loss_witness']=[0,0]
    else:c['rows'][0]['removed_and_added']=True
    with pytest.raises(ValueError):verify_certificate(c,expected)
