"""Strict portfolio proposals and bounded, domain-specific equivalences.

Canonical identities detect only the explicitly documented symmetries; they are
not claims of semantic novelty, arbitrary graph isomorphism, or physical truth.
"""
from fractions import Fraction as F
import hashlib
import json
import math
from pathlib import Path
try:
    from .strict_inputs import parse_json
except ImportError:
    from strict_inputs import parse_json

SCHEMA = 'amy.portfolio.proposal.v3'
ROOT = Path(__file__).resolve().parents[2]
# Resolve package overlays in offline tests without loading an obsolete incumbent.
BASELINE_RELATIVE = 'release_evidence/autocorrelation/candidate.json'


def canonical(value):
    def exact_default(item):
        if isinstance(item,F):return str(item)
        raise TypeError('unsupported JSON receipt value')
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False, default=exact_default).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def baseline_path():
    path = ROOT / BASELINE_RELATIVE
    if path.is_file():
        return path
    from experiments.autocorrelation_exact_20260906 import verifier
    return Path(verifier.__file__).resolve().parents[2] / BASELINE_RELATIVE


def autocorrelation_baseline():
    from experiments.autocorrelation_exact_20260906.verifier import verify_document
    document = parse_json(baseline_path().read_text(), limit=1000000)
    checked = verify_document(document)
    if F(document['exact_ratio']) != checked['exact_ratio']:
        raise ValueError('pinned baseline ratio mismatch')
    return document


def protocol(domain):
    common = {'schema': SCHEMA, 'domain': domain, 'response': 'one JSON value; no prose or code execution'}
    rules = {
        'geometry': {'vertices': 16, 'coordinate_range': [-20, 20], 'd': 1, 'objective': 'edges at fixed n=16',
                     'identity': 'point order, translation, triangular-lattice rotations and reflections'},
        'ssh': {'hoppings': 21, 'rational_bits': 128, 'minimum_normalized_hopping': '1/1000000',
                'objective': 'finite open squared gap / max(t)^2', 'identity': 'positive uniform scale and chain reversal'},
        'h6': {'delta_range': [-0.4, 0.4], 'r0': 1, 'method': 'RHF', 'basis': 'sto-3g',
               'geometry': 'alternating radial displacement, equal neighbouring bonds', 'identity': 'delta sign'},
        'li2': {'bond_length_range': [1.5, 6], 'method': 'RHF', 'basis': 'sto-3g', 'identity': 'numeric equality'},
        'difference': {'target_n': 20, 'max_elements': 256, 'identity': 'set, translation and reflection'},
        'biology': {'generations': 4, 'identity': 'exact initial frequency and fitness ratios'},
        'hypothesis': {'assurance': 'unverified hypothesis only', 'identity': 'exact JSON content'},
        'autocorrelation': {'max_edits': 6, 'integer_delta_range': [-2, 2], 'unique_indices': True,
                            'identity': 'effective edits against hashed pinned witness'},
    }
    if domain not in rules:
        raise ValueError('unsupported proposal domain')
    common.update(rules[domain])
    if domain == 'autocorrelation':
        common['baseline_file_sha256'] = hashlib.sha256(baseline_path().read_bytes()).hexdigest()
    return common


def rational(value):
    if type(value) not in (str, int) or len(str(value)) > 100:
        raise ValueError('bounded rational string or integer required')
    number = F(value)
    if max(number.numerator.bit_length(), number.denominator.bit_length()) > 128:
        raise ValueError('rational exceeds 128-bit input budget')
    return number


def validate(domain, value):
    if domain == 'geometry':
        if (not isinstance(value, list) or len(value) != 16 or any(
            not isinstance(p, list) or len(p) != 2 or any(type(x) is not int or abs(x) > 20 for x in p)
            for p in value) or len({tuple(p) for p in value}) != 16):
            raise ValueError('geometry requires exactly 16 distinct integer pairs in [-20,20]')
    elif domain == 'ssh':
        if not isinstance(value, list) or len(value) != 21:
            raise ValueError('SSH requires exactly 21 rational strings or integers')
        numbers = [rational(x) for x in value]
        if min(numbers) <= 0 or min(numbers) / max(numbers) < F(1, 1000000):
            raise ValueError('SSH hoppings must be positive with min/max >= 1/1000000')
    elif domain in ('h6', 'li2'):
        key, lo, hi = ('delta', -.4, .4) if domain == 'h6' else ('bond_length', 1.5, 6)
        if (not isinstance(value, dict) or key not in value or set(value)-{key, 'rationale'} or
            type(value[key]) not in (int, float) or not math.isfinite(value[key]) or not lo <= value[key] <= hi or
            ('rationale' in value and not isinstance(value['rationale'], str))):
            raise ValueError(f'{domain} requires explicit numeric {key} in [{lo},{hi}]; no default candidate')
    elif domain == 'difference':
        if (not isinstance(value, list) or not 2 <= len(value) <= 256 or
            any(type(x) is not int or not 0 <= x <= 1000000 for x in value)):
            raise ValueError('difference basis requires 2..256 bounded nonnegative integers')
    elif domain == 'biology':
        keys = {'p0', 'wAA', 'wAa', 'waa'}
        if not isinstance(value, dict) or not keys <= value.keys() or set(value)-keys-{'rationale'}:
            raise ValueError('biology requires p0,wAA,wAa,waa')
        p, *fitness = [rational(value[k]) for k in ('p0', 'wAA', 'wAa', 'waa')]
        if not 0 <= p <= 1 or min(fitness) <= 0:
            raise ValueError('biology requires a probability and positive fitnesses')
    elif domain == 'autocorrelation':
        n = len(autocorrelation_baseline()['heights_over_denom'])
        if (not isinstance(value, list) or not 1 <= len(value) <= 6 or any(
            not isinstance(p, list) or len(p) != 2 or any(type(x) is not int for x in p) or
            not 0 <= p[0] < n or not -2 <= p[1] <= 2 for p in value) or
            len({p[0] for p in value}) != len(value)):
            raise ValueError('autocorrelation requires 1..6 unique bounded integer index/delta pairs')
    elif domain == 'hypothesis':
        if not isinstance(value, dict) or not value:
            raise ValueError('hypothesis requires a nonempty JSON object')
    else:
        raise ValueError('unsupported proposal domain')
    return value


def parse_proposal(domain, text):
    return validate(domain, parse_json(text))


def identity(domain, proposal):
    value = validate(domain, proposal)
    if domain == 'geometry':
        points = [tuple(p) for p in value]; alternatives = []
        for reflection in (False, True):
            transformed = [(b, a) if reflection else (a, b) for a, b in points]
            for _ in range(6):
                anchor = min(transformed)
                alternatives.append(sorted((a-anchor[0], b-anchor[1]) for a, b in transformed))
                transformed = [(-b, a+b) for a, b in transformed]
        normalized = min(alternatives)
    elif domain == 'ssh':
        numbers = [rational(x) for x in value]; scale = max(numbers)
        normalized = min([str(x/scale) for x in numbers], [str(x/scale) for x in reversed(numbers)])
    elif domain in ('li2', 'h6'):
        key = 'delta' if domain == 'h6' else 'bond_length'
        number = F(str(value[key])); normalized = str(abs(number) if domain == 'h6' else number)
    elif domain == 'difference':
        numbers = sorted(set(value)); normalized = min([x-numbers[0] for x in numbers], [numbers[-1]-x for x in reversed(numbers)])
    elif domain == 'biology':
        numbers = [rational(value[k]) for k in ('wAA', 'wAa', 'waa')]; scale = max(numbers)
        normalized = [str(rational(value['p0']))] + [str(x/scale) for x in numbers]
    elif domain == 'autocorrelation':
        normalized = sorted(p for p in value if p[1] != 0)
    else:
        normalized = value
    return digest({'protocol': protocol(domain), 'candidate': normalized})
