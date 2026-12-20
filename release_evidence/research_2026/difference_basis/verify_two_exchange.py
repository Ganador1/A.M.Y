"""Standalone integer verifier: no solver, NumPy, model, or producer import."""
import json
import sys
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integers(values):
    return isinstance(values, list) and all(type(x) is int for x in values) and values == sorted(set(values))


def verify(c):
    require(isinstance(c, dict) and set(c) == {'schema', 'status', 'basis', 'target',
            'obstruction_gaps', 'ordinary_point_gap_bound', 'exceptional_additions', 'rows', 'max_exchanges'},
            'Exact certificate fields required')
    require(c['schema'] == 'amy.two_exchange_obstruction.v1' and c['status'] == 'certified_obstruction', 'Certificate kind')
    basis, gaps, target, bound = c['basis'], c['obstruction_gaps'], c['target'], c['ordinary_point_gap_bound']
    require(integers(basis) and 2 <= len(basis) <= 360 and all(abs(x) <= 100000 for x in basis), 'Basis schema')
    require(type(target) is int and 1 <= target <= 49110, 'Target schema')
    require(integers(gaps) and 1 <= len(gaps) <= 24 and all(1 <= g <= target for g in gaps), 'Gap schema')
    require(type(bound) is int and 0 <= bound <= 24 and len(gaps) > 2 * bound + 1, 'Pigeonhole bound')
    require(type(c['max_exchanges']) is int and c['max_exchanges'] == 2, 'Exchange scope')
    old = set(basis)
    # Any new mark repairing an old gap via an old mark occurs in these finite sets.
    gap_options = []
    for gap in gaps:
        require(not any(x + gap in old for x in old), 'Obstruction gap is already present')
        gap_options.append(({x - gap for x in old} | {x + gap for x in old}) - old)
    possible = set().union(*gap_options)
    exceptional = sorted(x for x in possible if sum(x in opts for opts in gap_options) > bound)
    require(integers(c['exceptional_additions']) and c['exceptional_additions'] == exceptional,
            'Complete exceptional additions required')
    # Two ordinary additions repair at most 2*bound old gaps, plus their one
    # mutual difference. Since there are more gaps, at least one is exceptional.
    expected = {(a, r) for a in exceptional for r in basis}
    require(isinstance(c['rows'], list) and len(c['rows']) == len(expected), 'Complete removal case count')
    seen = set()
    witnesses = 0
    for row in c['rows']:
        require(isinstance(row, dict) and set(row) == {'addition', 'remove', 'missing_in_superset'}, 'Case fields')
        a, r, missing = row['addition'], row['remove'], row['missing_in_superset']
        require(type(a) is int and type(r) is int and (a, r) in expected and (a, r) not in seen, 'Case identity')
        require(integers(missing) and 1 <= len(missing) <= target and all(1 <= d <= target for d in missing), 'Case gaps')
        augmented = old | {a}
        superset = augmented - {r}
        intersection = None
        for gap in missing:
            require(not any(x + gap in superset for x in superset), 'Superset witness is present')
            repairs = ({x + gap for x in superset} | {x - gap for x in superset}) - augmented
            intersection = repairs if intersection is None else intersection & repairs
        require(intersection == set(), 'An unexcluded second addition remains')
        # The true final set deletes a second old mark from this superset. Such
        # deletion cannot restore a missing positive difference.
        seen.add((a, r))
        witnesses += len(missing)
    require(seen == expected, 'Omitted removal case')
    return {'verified': True, 'basis_size': len(basis), 'target': target, 'max_exchanges': 2,
            'exceptional_additions': exceptional, 'removal_cases': len(seen), 'missing_witnesses': witnesses,
            'scope': 'This explicit basis cannot cover 1..target after at most two equal-cardinality exchanges with arbitrary integer additions.',
            'novelty_verified': False, 'global_optimality_verified': False, 'Lean_verified': False}


def load(path):
    def unique(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate JSON key')
            result[key] = value
        return result
    data = Path(path).read_bytes()
    require(len(data) <= 4000000, 'Certificate size limit')
    return json.loads(data, object_pairs_hook=unique)


if __name__ == '__main__':
    print(json.dumps(verify(load(sys.argv[1]))))
