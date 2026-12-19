import copy
from itertools import combinations
import pytest
from experiments.unit_distance_addition_bound_20260910.proof import produce
from experiments.unit_distance_addition_bound_20260910.verify import verify,geometry

def case(threshold=5):
    points=[[i,0,0,0] for i in range(9)];source={'pool':points,'pool_edges':[list(e) for e in sorted(geometry(points))],'baseline':{'points':points[:3]}}
    return produce(source,threshold=threshold),{'pool':points,'baseline_points':points[:3]}

def test_complete_branch_coverage_and_bound():
    c,e=case(4);r=verify(c,e);assert r['valid'] and r['subsets_covered']==15 and c['nodes']>1
    outside=list(range(3,9));mx=max(sum(int(v==3) for v in vs)+sum(abs(a-b)==1 for a,b in combinations(vs,2)) for vs in combinations(outside,4));assert mx==4

def test_false_bound_discovers_counterexample():
    with pytest.raises(ValueError,match='Counterexample'):case(3)

@pytest.mark.parametrize('bad',['omitted','upper','input'])
def test_corruption_rejected(bad):
    c,e=case(4)
    if bad=='omitted':c['proof']['children'].pop()
    elif bad=='upper':c['proof']={'upper':0};c['nodes']=c['leaves']=1
    else:e['baseline_points']=e['baseline_points'][1:]
    with pytest.raises(ValueError):verify(c,e)
