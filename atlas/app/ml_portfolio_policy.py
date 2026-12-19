"""Read-only, deterministic constraints for the preregistered ML portfolio.

Profiles narrow the trusted graph space; they never enable arbitrary model code.
Random controls sample the same admissible space, not a uniform DAG distribution.
"""
import copy
import json
import os
import random
from pathlib import Path

from .ml_evolution_graph import (
    SPACE, architecture_profile, build_graph, random_graphs, validate,
)

SCHEMA = 'amy.ml_portfolio_profile.v1'
_KEYS = {'schema', 'arm_id', 'replicate', 'literature_enabled', 'topology',
         'anchor', 'max_parameters', 'random_seed',
         'promotion_screening_thresholds', 'control_reserve_seconds'}
_CHECKPOINTS = [12, 12, 24, 24, 36, 36]


def _integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'{name} must be an integer >= {minimum}')


def _parameters(architecture):
    # Model construction initializes weights. Do not perturb the experiment RNG.
    import torch
    with torch.random.fork_rng(devices=[]):
        return sum(p.numel() for p in build_graph(architecture).parameters())


def _validated_profile(profile):
    if not isinstance(profile, dict) or set(profile) != _KEYS:
        raise ValueError('portfolio profile requires exactly the documented keys')
    if profile['schema'] != SCHEMA:
        raise ValueError('unsupported portfolio profile schema')
    if not isinstance(profile['arm_id'], str) or not profile['arm_id'].strip():
        raise ValueError('arm_id must be a nonempty string')
    _integer(profile['replicate'], 'replicate', 1)
    _integer(profile['random_seed'], 'random_seed')
    if type(profile['literature_enabled']) is not bool:
        raise ValueError('literature_enabled must be boolean')
    if profile['topology'] not in ('open', 'fixed'):
        raise ValueError('topology must be open or fixed')
    _integer(profile['max_parameters'], 'max_parameters', 1)
    if profile['max_parameters'] > 250000:
        raise ValueError('max_parameters cannot exceed 250000')
    thresholds = profile['promotion_screening_thresholds']
    if (not isinstance(thresholds, list) or
            any(type(x) is not int for x in thresholds) or thresholds != _CHECKPOINTS):
        raise ValueError('promotion_screening_thresholds must be [12,12,24,24,36,36]')
    if type(profile['control_reserve_seconds']) is not int or profile['control_reserve_seconds'] != 18000:
        raise ValueError('control_reserve_seconds must be 18000')
    result = copy.deepcopy(profile)
    # The anchor defines topology; an efficient arm may narrow its parameter cap
    # below the anchor's size, requiring smaller-channel mutations.
    result['anchor'] = validate(profile['anchor'])
    return result


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key: ' + key)
        result[key] = value
    return result


def load_profile():
    """Read optional environment-selected JSON, without writing or caching it."""
    path = os.environ.get('AMY_ML_PROFILE_PATH')
    if not path:
        return None
    return _validated_profile(json.loads(Path(path).read_text(), object_pairs_hook=_unique_keys))


def check_candidate(a, profile):
    """Return canonical architecture or reject a policy/geometry/compute breach."""
    a = validate(a)
    if not architecture_profile(a)['within_compute_budget']:
        raise ValueError('architecture exceeds 12000000 Conv/Linear MACs per image')
    if profile is not None:
        profile = _validated_profile(profile)
        if profile['topology'] == 'fixed':
            anchor_nodes = profile['anchor']['nodes']
            if (len(a['nodes']) != len(anchor_nodes) or
                    any(any(node[k] != anchor[k] for k in ('inputs', 'merge', 'pool'))
                        for node, anchor in zip(a['nodes'], anchor_nodes))):
                raise ValueError('fixed topology requires anchor node count, inputs, merge and pool')
    cap = profile['max_parameters'] if profile else 250000
    if _parameters(a) > cap:
        raise ValueError(f'architecture exceeds portfolio parameter cap {cap}')
    return a


def random_candidates(seed, count, profile):
    """Deterministic unique controls with bounded outer rejection sampling.

    Open-topology proposals use the existing random_graphs generator (which has
    its own rejection loop). Fixed proposals independently resample each allowed
    axis of the anchor. Both are filtered by exactly check_candidate's policy.
    """
    _integer(seed, 'seed')
    _integer(count, 'count')
    if profile is not None:
        profile = _validated_profile(profile)
    rng = random.Random(seed)
    result, seen = [], set()
    import torch
    # random_graphs also builds initialized networks internally.
    with torch.random.fork_rng(devices=[]):
        for _ in range(5000):
            if len(result) == count:
                return result
            if profile is None or profile['topology'] == 'open':
                a = random_graphs(rng.getrandbits(64), 1)[0]
            else:
                a = copy.deepcopy(profile['anchor'])
                for key in ('stem', 'activation', 'norm', 'dropout', 'head'):
                    a[key] = rng.choice(SPACE[key])
                for node in a['nodes']:
                    for key in ('op', 'channels'):
                        node[key] = rng.choice(SPACE['node'][key])
            try:
                a = check_candidate(a, profile)
            except ValueError:
                continue
            key = json.dumps(a, sort_keys=True, separators=(',', ':'))
            if key not in seen:
                seen.add(key)
                result.append(a)
    if len(result) == count:
        return result
    raise ValueError(f'could not sample {count} unique admissible controls within attempt limit')


def check_promotion(successful_screens, completed_promotions, profile):
    """Gate new confirmations; cached promotions must be handled by the caller."""
    _integer(successful_screens, 'successful_screens')
    _integer(completed_promotions, 'completed_promotions')
    if profile is None:
        return
    profile = _validated_profile(profile)
    thresholds = profile['promotion_screening_thresholds']
    if completed_promotions >= len(thresholds):
        raise ValueError('all six promotion slots have been used')
    required = thresholds[completed_promotions]
    if successful_screens < required:
        raise ValueError(f'premature promotion: requires {required} successful distinct screens')
