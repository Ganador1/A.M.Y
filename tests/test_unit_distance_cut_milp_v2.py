import pytest

pytest.importorskip("highspy", reason="needs the HiGHS solver (pip install highspy)")

import copy,json
from pathlib import Path
import pytest
from experiments.unit_distance_cut_milp_v2_20260910.model import formulation,build,snapshot
from experiments.unit_distance_cut_milp_v2_20260910.verify import verify_model,candidate
ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture
def problem():return json.loads((ROOT/'experiments/unit_distance_milp_20260909/run-01/protocol.json').read_text())

def test_actual_highs_model_matches_input_and_only_cut_differs(problem):
    a=formulation(problem,'at_most_four');b=formulation(problem,'exactly_four');changed=copy.deepcopy(a);changed['rows'][-2]['upper']=96;assert changed==b
    for arm,data in [('at_most_four',a),('exactly_four',b)]:
        h=build(data,{'output_flag':False,'threads':1});actual=snapshot(h)
        assert actual==data and verify_model(actual,problem,arm)['input_bound']
        bad=copy.deepcopy(actual);bad['rows'][0]['terms'][0][1]=1
        with pytest.raises(ValueError):verify_model(bad,problem,arm)

def test_baseline_439_never_counts_as_440(problem):
    old={tuple(x) for x in problem['baseline']['points']};values=[int(tuple(x) in old) for x in problem['pool']]+[0]*len(problem['pool_edges'])
    r=candidate(values,problem,'at_most_four');assert r['edge_count']==439 and not r['target_verified']
