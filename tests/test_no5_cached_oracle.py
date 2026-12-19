import itertools,json,random
from pathlib import Path
import pytest
from experiments.no5_cached_oracle_20260912.oracle import ExtensionOracle,row
from experiments.no5_exact_audit_20260912.verify import determinant,verify


def test_every_query_on_small_grid_against_independent_exact_checker():
    base=[[0,0,0],[1,0,0],[0,1,0],[0,0,1]]
    for k in range(5):
        o=ExtensionOracle(base[:k],3)
        for p in itertools.product(range(3),repeat=3):
            expected=tuple(p)not in map(tuple,base[:k]) and verify(base[:k]+[list(p)],3)['valid']
            assert o.can_add(p)==expected


def test_integer_coefficients_and_real_positive_negative_extensions():
    path=Path(__file__).resolve().parents[1]/'output/amy-audit-20260912/public-witness-36.json'
    if not path.is_file():
        pytest.skip('the public 36-point set is third-party data and is not distributed')
    pts=json.loads(path.read_text());base=pts[:12];o=ExtensionOracle(base,13)
    for i,q in enumerate(itertools.combinations(base,4)):
        for p in [pts[12], [12,12,12], [0,0,0]]:
            v=sum(int(a)*b for a,b in zip(o.coefficients[i],row(p)))
            assert v==determinant([list(row(p))]+[list(row(t))for t in q])
    assert all(o.can_add(p)for p in pts[12:])
    rng=random.Random(42)
    for _ in range(30):
        p=[rng.randrange(13)for _ in range(3)]
        expected=tuple(p)not in map(tuple,base) and verify(base+[p],13)['valid']
        assert o.can_add(p)==expected


def test_contract_and_bound():
    with pytest.raises(ValueError):ExtensionOracle([],14)
    with pytest.raises(ValueError):ExtensionOracle([[0,0,0]]*2,13)
    o=ExtensionOracle([],13)
    for p in [[.1,0,0],[True,0,0],['1',0,0],[13,0,0]]:
        with pytest.raises(ValueError):o.can_add(p)
    assert o.arithmetic_bound<2**63
