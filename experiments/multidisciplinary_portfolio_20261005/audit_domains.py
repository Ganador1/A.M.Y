"""Read-only classification of legacy rows; no producer flag establishes novelty.

Run with a discoveries.jsonl path. Use verify_journal for v2 event integrity.
"""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import sys


def classify_record(record):
    domain = record['domain']
    details = record['details']
    result = {'domain': domain, 'novelty_verified': False}
    if domain == 'p_vs_np_moonshot':
        result.update(status='unverified_hypothesis_not_proof', proof_verified=False,
                      barrier_bypass_verified=False, citations_verified=False)
    elif domain == 'discrete_geometry':
        invalid = Fraction(str(details.get('fractional_chromatic_lower_bound', 0))) > 3
        result.update(status='invalid_chromatic_claim' if invalid else 'not_replayable_geometry',
                      chromatic_universal_upper=3, edge_count_verified=False,
                      reason='Legacy row omits original coordinates and complete edges')
    elif domain == 'quantum_physics':
        from core.scientific_certificate_checks import check_scientific_certificate
        from atlas.app.ssh_certificate_tool import decode_gap_certificate
        request = {'hoppings': details['hoppings'], 'strategy': 'auto', 'iterations': 5}
        audit = check_scientific_certificate('ssh_gap_certificate', details['cert'], expected_input=request)
        result.update(status='verified_finite_SSH_bounds' if audit['valid'] else 'rejected_SSH_certificate', audit=audit)
        if audit['valid']:
            exact = decode_gap_certificate(details['cert']['certificate'])
            scale = max(exact['hoppings'])
            result.update(normalization_max=str(scale),
                          normalized_lower=str(exact['gap_squared_lower'] / scale**2),
                          normalized_upper=str(exact['gap_squared_upper'] / scale**2),
                          topology_verified=False, bulk_gap_verified=False,
                          scope='finite open half-filling gap; legacy witness rescaled for comparison')
    elif domain == 'theoretical_biology':
        result.update(status='not_replayable_biology',
                      reason='Fitness weights and the full trajectory/certificate are absent')
    elif domain.startswith('quantum_chemistry'):
        result.update(status='numerical_observation_without_certificate',
                      reason='AO integrals, matrices and precise geometry are absent')
    else:
        result.update(status='unreviewed_domain')
    return result


def audit_file(path):
    counts = Counter()
    rows = []
    with Path(path).open(encoding='utf-8') as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                result = classify_record(json.loads(line))
            except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
                result = {'status': 'rejected_or_unreadable_record', 'error': str(exc)}
            rows.append({'line': line_number, **result})
            counts[result['status']] += 1
    return {'source': str(path), 'row_count': len(rows), 'counts': dict(counts), 'rows': rows,
            'novelty_verified': False, 'authenticated': False, 'historical_file_modified': False}


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('discoveries', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit_file(args.discoveries), ensure_ascii=False, indent=2))
