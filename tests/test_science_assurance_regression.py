import json
from pathlib import Path
import pytest
from core.scientific_certificate_checks import check_scientific_certificate
from experiments.no5_exact_audit_20260912.verify import verify

@pytest.mark.parametrize('tool,problem', [
 ('riemann_zeta_certificate','Riemann Hypothesis'),
 ('bsd_elliptic_certificate','Birch and Swinnerton-Dyer Conjecture (BSD)'),
 ('p_vs_np_complexity_certificate','P versus NP'),
 ('yang_mills_lattice_certificate','Yang-Mills Existence and Mass Gap'),
 ('hodge_variety_certificate','Hodge Conjecture'),
 ('lean4_prove_certificate','Formal Theorem Verification (Lean 4)'),
])
def test_legacy_self_assertion_never_becomes_science_certificate(tool, problem):
    cert={'problem':problem,'success':True,'status':'PROVEN',
          'verified_by_lean_kernel':True,'uses_sorry':False,'proven':True}
    from scripts.verify.audit_autonomy_science import audit_scientific_result
    offline = audit_scientific_result(tool, {'unrelated': True}, cert)
    assert offline['passed'] is False and offline['not_evaluated']
    assert offline['status'] == 'unsupported_legacy_certificate'
    for request in [None, {'unrelated':True}]:
        r=check_scientific_certificate(tool,cert,expected_input=request)
        assert not r['valid'] and not r['input_bound'] and r['summary'] is None
        assert r['verification_status']=='unsupported_legacy_certificate'

@pytest.mark.parametrize('points',[[[0.9,0,0]],[[True,0,0]],[['1',0,0]],[[0,0]],[[13,0,0]],[[0,0,0],[0,0,0]]])
def test_no_coordinate_repair(points):
    with pytest.raises(ValueError):verify(points,13)

def test_planes_and_spheres_rejected():
    assert not verify([[0,0,0],[1,0,0],[0,1,0],[2,0,0],[0,2,0]],13)['valid']
    assert not verify([[0,0,0],[1,0,0],[0,1,0],[0,0,1],[1,1,1]],13)['valid']

def test_public_witness_and_corruption():
    p=Path(__file__).resolve().parents[1]/'output/amy-audit-20260912/public-witness-36.json'
    if not p.is_file():
        pytest.skip('the public 36-point set is third-party data and is not distributed')
    pts=json.loads(p.read_text());r=verify(pts,13)
    assert r['valid'] and r['checked_quintets']==376992
    pts[:5]=[[0,0,0],[1,0,0],[0,1,0],[2,0,0],[0,2,0]]
    assert not verify(pts,13)['valid']
