"""Input-bound assessment receipts; no remote calls or scientific discovery claims."""
import copy
from fractions import Fraction
from .candidate_contracts import identity, parse_proposal, digest, validate


def result_input(domain, result):
    if domain == 'hypothesis': return result['details']['hypothesis']
    if domain == 'geometry': return result['points']
    if domain == 'ssh': return result['details']['input']['hoppings']
    if domain in ('h6', 'li2'):
        key = 'delta' if domain == 'h6' else 'bond_length'
        return {key: result['parameters'][key]}
    if domain == 'difference': return result['basis']
    if domain == 'biology': return {k: result['input'][k] for k in ('p0','wAA','wAa','waa')}
    raise ValueError('explicit original proposal required for this domain')


def check_result(domain, proposal, result):
    """Recheck retained output against its actual input before ranking.

    Chemistry checks finite RHF consistency, not independently regenerated AO
    integrals or rigorous energy intervals. It remains a numerical observation.
    """
    from .campaign_runner import evaluate, canonical
    if result.get('valid') is not True and not (domain == 'hypothesis' and result.get('retained') is True):
        raise ValueError('assessment did not pass its evaluator')
    validate(domain, proposal)
    if domain in ('h6','li2'):
        from .domain_quantum_chemistry import audit_rhf_state, h6_coordinates
        key = 'delta' if domain == 'h6' else 'bond_length'
        parameters = {key: proposal[key]}
        if domain == 'h6':
            parameters['r0'] = 1.0
            coords, elements = h6_coordinates(proposal[key]), ['H']*6
            system = 'H6_alternating_radial_displacement'
        else:
            coords, elements = [[0.,0.,0.],[0.,0.,proposal[key]]], ['Li','Li']
            system = 'Li2_dimer'
        if (result['parameters'] != parameters or result['system'] != system or
            result['geometry'] != {'elements':elements,'coordinates':coords,'unit':'angstrom'} or
            result['state']['electron_count'] != 6 or
            result['state']['ao_count'] != (6 if domain == 'h6' else 10) or
            result['model']['method'] != 'RHF' or result['model']['basis'] != 'sto-3g' or
            not audit_rhf_state(result['state'])['valid'] or
            result['energy_hartree'] != result['state']['energy_hartree'] or
            Fraction(result['score']) != -Fraction(str(result['state']['energy_hartree'])) or
            result['comparison_key'] != domain+':RHF:sto-3g'):
            raise ValueError('chemistry input/state/score binding mismatch')
        return 'numerical_observation'
    checked = evaluate(domain, canonical(proposal).decode())
    if canonical(checked) != canonical(result):
        raise ValueError('retained result differs from checked input-bound evaluation')
    return 'hypothesis' if domain == 'hypothesis' else 'verified_finite'


def retain(campaign, agent, cycle, domain, result, proposal=None, *, prior=False):
    result = copy.deepcopy(result)
    category = 'error'
    reason = result.get('reason', result.get('details', {}).get('error'))
    signature = None
    try:
        if proposal is None: proposal = result_input(domain, result)
        category = check_result(domain, proposal, result)
        signature = identity(domain, proposal)
    except (ValueError, TypeError, KeyError, ZeroDivisionError, OverflowError) as exc:
        reason = reason or f'{type(exc).__name__}: {exc}'
        category = 'error'
    duplicate_of = campaign.seen_candidates.get(signature) if signature else None
    original_category = category
    if duplicate_of:
        category = 'duplicate'
    if prior and category not in ('error','hypothesis','duplicate'):
        category = 'prior_incumbent'
    elif prior:
        category = 'error';reason = 'prior requires an independently checked finite or numerical assessment'
    receipt = {'schema':'amy.portfolio.assessment.v3','run_id':campaign.run_id,
               'domain':domain,'agent':agent,'cycle':cycle,'classification':category,
               'assurance':original_category,'protocol_sha256':campaign.protocol_hash,
               'verifier_sources_sha256':digest(campaign.sources),'proposal':proposal,
               'proposal_sha256':digest(proposal),'canonical_candidate_sha256':signature,
               'result':result,'result_sha256':digest(result),'novelty_verified':False,
               'duplicate_of':duplicate_of,'reason':reason}
    witness_hash = digest(receipt)
    relative = 'assessments/'+witness_hash+'.json'
    from .campaign_runner import atomic
    (campaign.path/'assessments').mkdir(exist_ok=True)
    atomic(campaign.path/relative, receipt)
    event_hash = campaign.emit('candidate_assessed',{'agent':agent,'cycle':cycle,'domain':domain,
        'result':result,'classification':category,'witness':relative,'witness_sha256':witness_hash})
    entry = {'run_id':campaign.run_id,'domain':domain,'classification':category,'assurance':original_category,
             'agent':agent,'cycle':cycle,'candidate_hash':signature,'witness':relative,
             'witness_sha256':witness_hash,'assessment_event_hash':event_hash,
             'protocol_sha256':campaign.protocol_hash,'verifier_sources_sha256':digest(campaign.sources),
             'novelty_verified':False,'duplicate_of':duplicate_of}
    campaign.assessments.append(entry)
    if category == 'error':
        campaign.counts['rejected_candidates'] += 1
        return entry
    if not duplicate_of: campaign.seen_candidates[signature] = entry.copy()
    if category == 'duplicate':
        campaign.counts['duplicate_candidates'] += 1
        if domain == 'hypothesis': campaign.counts['duplicate_hypotheses'] += 1
        return entry
    if category == 'hypothesis':
        campaign.counts['hypotheses_retained'] += 1
        return entry
    entry.update(score=str(Fraction(result['score'])), upper=result.get('score_upper'))
    key = result['comparison_key']
    entry['comparison_key'] = key
    if prior:
        campaign.incumbents[key] = entry
        return entry
    campaign.counts['numerical_observations' if category == 'numerical_observation' else 'verified_finite_candidates'] += 1
    if not hasattr(campaign, 'highest_upper'):
        campaign.highest_upper = {}
    # Snapshot the historical maximum upper bound of *earlier* entries only; the
    # candidate's own upper must never be part of its comparison set.
    prior_highest_upper = campaign.highest_upper.get(key)
    if entry.get('upper'):
        campaign.highest_upper[key] = max(prior_highest_upper or Fraction(0), Fraction(entry['upper']))
    comparators = [x for x in (campaign.best.get(key), campaign.incumbents.get(key)) if x is not None]
    previous = max(comparators, key=lambda x: Fraction(x['score'])) if comparators else None
    score = Fraction(entry['score'])
    entry['strict_actual_gap_improvement'] = None
    entry['improvement_over_previous'] = None if previous is None else score > Fraction(previous['score'])
    if domain == 'ssh' and previous:
        known_uppers = [Fraction(x['upper']) for x in comparators if x.get('upper')]
        if prior_highest_upper is not None:
            known_uppers.append(prior_highest_upper)
        highest_known_upper = max(known_uppers) if known_uppers else Fraction(previous['score'])
        entry['strict_actual_gap_improvement'] = score > highest_known_upper
        entry['improvement_over_previous'] = entry['strict_actual_gap_improvement']
    if previous is None:
        campaign.counts['first_observations'] += 1
    elif entry['improvement_over_previous']:
        campaign.counts['record_improvements'] += 1
    current = campaign.best.get(key)
    if current is None or score > Fraction(current['score']):
        campaign.best[key] = entry
    return entry


def duplicate(campaign, agent, cycle, domain, proposal):
    """Skip an already checked candidate without claiming another evaluation."""
    signature = identity(domain, proposal)
    previous = campaign.seen_candidates.get(signature)
    if previous is None: return False
    entry = {'run_id':campaign.run_id,'domain':domain,'agent':agent,'cycle':cycle,
             'classification':'duplicate','evaluated':False,'candidate_hash':signature,
             'proposal':proposal,'proposal_sha256':digest(proposal),'duplicate_of':previous,
             'protocol_sha256':campaign.protocol_hash,'novelty_verified':False}
    campaign.emit('candidate_duplicate',entry)
    campaign.assessments.append(entry)
    campaign.counts['duplicate_candidates'] += 1
    if domain == 'hypothesis': campaign.counts['duplicate_hypotheses'] += 1
    return True
