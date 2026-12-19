"""Finite open SSH half-filling gap, with an explicit scale-invariant score."""
import json
from fractions import Fraction
try:
    from .strict_inputs import parse_json
except ImportError:
    from strict_inputs import parse_json

DEFAULT_HOPPINGS = ['1/2','3/2']*10+['1/2']

def evaluate_ssh_chain(hoppings):
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate, decode_gap_certificate
    from core.scientific_certificate_checks import check_scientific_certificate
    if not isinstance(hoppings,list) or len(hoppings)!=21:
        return False, Fraction(0), {'error':'portfolio comparisons require exactly 21 hoppings'}
    request = {'hoppings':hoppings,'strategy':'auto','iterations':5}
    try:
        cert = json.loads(ssh_gap_certificate(json.dumps(request,allow_nan=False)))
        audit = check_scientific_certificate('ssh_gap_certificate',cert,expected_input=request)
        if not audit['valid'] or not audit['input_bound']:
            return False, Fraction(0), {'error':'independent input-bound audit failed','audit':audit}
        exact = decode_gap_certificate(cert['certificate']); scale=max(exact['hoppings'])
        # Rank a canonical normalized instance, avoiding even tiny witness-rounding
        # differences when two inputs differ only by an overall rational scale.
        normalized_request={**request,'hoppings':[str(x/scale) for x in exact['hoppings']]}
        normalized_cert=json.loads(ssh_gap_certificate(json.dumps(normalized_request)))
        normalized_audit=check_scientific_certificate('ssh_gap_certificate',normalized_cert,expected_input=normalized_request)
        if not normalized_audit['valid'] or not normalized_audit['input_bound']:
            return False,Fraction(0),{'error':'normalized certificate rejected','audit':normalized_audit}
        normalized_exact=decode_gap_certificate(normalized_cert['certificate'])
        low=normalized_exact['gap_squared_lower']; high=normalized_exact['gap_squared_upper']
        return True, low, {'schema':'amy.portfolio_ssh.v2','input':request,
            'certificate_tool_result':cert,'audit':audit,
            'normalized_certificate_tool_result':normalized_cert,'normalized_audit':normalized_audit,
            'normalization':{'kind':'max_hopping','scale':str(scale),
                'sum_hoppings':str(sum(exact['hoppings'])),'hopping_count':21,
                'normalized_hoppings':[str(x/scale) for x in exact['hoppings']]},
            'normalized_gap_squared_lower':str(low),'normalized_gap_squared_upper':str(high),
            'metric':'finite_open_half_filling_gap_squared_over_max_hopping_squared',
            'topology_verified':False,'bulk_gap_verified':False,'novelty_verified':False,
            'comparison_note':'A larger lower bound alone does not prove a larger actual gap; compare disjoint intervals.'}
    except (ValueError,TypeError,KeyError,ZeroDivisionError,OverflowError) as exc:
        return False,Fraction(0),{'error':f'{type(exc).__name__}: {exc}'}

def build_quantum_physics_prompt(agent_role,best_gap_sq):
    return ('Finite open SSH normalized gap',
        f'Design exactly 21 positive rational hoppings for a finite open 22-site '
        f'zero-onsite SSH chain. The objective is the certified lower bound on '
        f'the half-filling gap squared divided by max(hopping)^2. Current score: {float(best_gap_sq):.6g}. '
        'Uniform scaling cannot improve this objective. This includes edge states and does '
        'not certify topology, a bulk gap or an infinite-system limit. '
        'Return only a JSON array of 21 rational strings, with quotes around each fraction '
        '(for example "1/20"). Bare fractions such as 1/20 are not JSON. '
        'Use at most 128 bits for numerator and denominator and min(t)/max(t) >= 1/1000000. '
        'No prose, ellipsis or code fences.',0.6)

def parse_hoppings_from_text(text):
    try:
        try:
            from .candidate_contracts import parse_proposal
        except ImportError:
            from candidate_contracts import parse_proposal
        return [str(x) for x in parse_proposal('ssh',text)]
    except (ValueError,TypeError,RecursionError,ZeroDivisionError):
        return []  # Legacy invalid-input sentinel; never a default chain.
