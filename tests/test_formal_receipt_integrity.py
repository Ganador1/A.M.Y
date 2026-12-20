"""Adversarial promotion checks; synthetic receipts are fixtures, not math proofs."""
import hashlib
import json

import pytest

from cognition.math_discovery import (
    CampaignLedger, CampaignStore, Claim, ClaimStatus, DiscoveryGatekeeper, assess_formalization,
)
from cognition.math_discovery.ledger import claim_statement_sha256
from cognition.math_discovery.storage import canonical_json_bytes, sha256_bytes
from cognition.math_discovery.tools.recording import ToolRecorder
from cognition.math_discovery.tools.models import VerificationStatus


LEAN_SOURCE = 'theorem tiny : True := by trivial'


def prepared_claim(tmp_path, statement='2+2=5'):
    store = CampaignStore.create(tmp_path, 'receipt-test', problem=statement, protocol={})
    ledger = CampaignLedger(store)
    claim = Claim(statement, 'arithmetic', 'job_generator')
    ledger.create_claim(claim)
    artifact = store.artifacts.write('review.txt', b'synthetic prerequisite', 'text/plain')
    for status in (ClaimStatus.COMPUTATIONALLY_SUPPORTED, ClaimStatus.LITERATURE_CHECKED,
                   ClaimStatus.ADVERSARIALLY_SURVIVED, ClaimStatus.INDEPENDENTLY_REDERIVED):
        ledger.transition(claim.claim_id, status, reviewer_job_id='job_reviewer',
                          evidence_hashes=[artifact['sha256']], reason='fixture prerequisite')
    return store, ledger, claim, artifact


def test_false_claim_and_invented_evidence_cannot_promote_formally(tmp_path):
    _, ledger, claim, _ = prepared_claim(tmp_path)
    with pytest.raises(ValueError, match='execution receipt|retained evidence'):
        ledger.transition(claim.claim_id, ClaimStatus.FORMALLY_VERIFIED,
                          reviewer_job_id='invented-reviewer', evidence_hashes=['0' * 64],
                          reason='no tool was executed', verification_method='lean')
    assert ledger.claims()[claim.claim_id].truth_verified is False


def test_retained_text_and_method_label_still_need_execution_receipt(tmp_path):
    _, ledger, claim, artifact = prepared_claim(tmp_path)
    with pytest.raises(ValueError, match='execution receipt'):
        ledger.transition(claim.claim_id, ClaimStatus.FORMALLY_VERIFIED,
                          reviewer_job_id='job_reviewer', evidence_hashes=[artifact['sha256']],
                          reason='a text file is not execution', verification_method='lean')


def test_legacy_formal_transition_without_receipt_is_explicitly_invalid(tmp_path):
    store, ledger, claim, artifact = prepared_claim(tmp_path)
    store.ledger_log.append('claim_transition', {
        'claim_id': claim.claim_id, 'from_status': ClaimStatus.INDEPENDENTLY_REDERIVED.value,
        'to_status': ClaimStatus.FORMALLY_VERIFIED.value,
        'evidence_hashes': [artifact['sha256']], 'reason': 'historical unbacked promotion',
        'verification_method': 'lean', 'truth_verified': True,
    }, actor='job_reviewer')
    original = store.ledger_log.path.read_bytes()
    result = ledger.verify()
    assert result['integrity_verified'] is False
    assert any('execution receipt' in error for error in result['errors'])
    assert store.ledger_log.path.read_bytes() == original


def bound_receipt(store, claim, *, method='lean', change=None):
    """An explicitly synthetic runner-contract fixture; does not run a kernel."""
    command = 'lean /fixture/Main.lean'
    stdin = (LEAN_SOURCE + '\n\n#print axioms tiny\n').encode()
    stdout = b"'tiny' does not depend on any axioms\n"
    metadata = {
        'theorem_name': 'tiny', 'reported_axioms': [],
        'audited_source_sha256': hashlib.sha256(stdin).hexdigest(),
        'toolchain_identity': {'execution': 'explicit_local_opt_in',
                               'sha256': hashlib.sha256(b'synthetic fixture verifier').hexdigest()},
    }
    if method == 'z3':
        command = 'z3 -in -smt2'
        stdin = b'(set-option :timeout 1000)\n(set-option :memory_max_size 256)\n(assert false)\n(check-sat)\n'
        stdout = b'unsat\n'
        metadata = {'proof_semantics': 'negated claim must be UNSAT',
                    'binary_sha256': hashlib.sha256(b'synthetic fixture solver').hexdigest()}
    elif method == 'exact_computation':
        command = 'python /fixture/script.py'
        stdin, stdout = b"print('PROVEN')\n", b'PROVEN\n'
        metadata = {'scope': 'finite_integer_interval', 'universal_claim_verified': False}
    metadata['verification_binding'] = {
        'claim_id': claim.claim_id, 'exact_statement_sha256': claim_statement_sha256(claim),
        'verification_method': method, 'formal_input_sha256': hashlib.sha256(stdin).hexdigest(),
        'command_sha256': hashlib.sha256(command.encode()).hexdigest(),
        'scope': 'declared_formal_input',
    }
    kwargs = dict(job_id='job_reviewer', agent_id='agent_observer',
                  tool_name={'lean': 'lean_compile', 'z3': 'z3_unsat_check',
                             'exact_computation': 'exact_python_finite_enumeration'}[method],
                  command=command, stdin=stdin, stdout=stdout, stderr=b'', exit_code=0,
                  duration_seconds=.01, status=VerificationStatus.PROVEN,
                  summary='synthetic receipt fixture; not a mathematical certificate', metadata=metadata)
    if change:
        change(kwargs)
    return ToolRecorder(store).record(**kwargs)


def promote(ledger, claim, result, *, method='lean', reviewer='job_reviewer'):
    return ledger.transition(claim.claim_id, ClaimStatus.FORMALLY_VERIFIED,
                             reviewer_job_id=reviewer, evidence_hashes=list(result.evidence_hashes),
                             reason='synthetic receipt contract check', verification_method=method,
                             verification_event_hash=result.event_hash)


def test_bound_lean_contract_replays_and_refutation_removes_current_truth(tmp_path):
    store, ledger, claim, artifact = prepared_claim(tmp_path, LEAN_SOURCE)
    receipt = bound_receipt(store, claim)
    formal_event = promote(ledger, claim, receipt)
    assert ledger.claims()[claim.claim_id].truth_verified is True
    assert ledger.verify()['integrity_verified'] is True
    ledger.transition(claim.claim_id, ClaimStatus.REFUTED, reviewer_job_id='job_falsifier',
                      evidence_hashes=[artifact['sha256']], reason='fixture retraction')
    state = ledger.claims()[claim.claim_id]
    assert state.truth_verified is False
    assert state.verification_method is None
    assert state.status is ClaimStatus.REFUTED
    assert any(e['event_hash'] == formal_event['event_hash'] and e['payload']['truth_verified']
               for e in store.ledger_log.records())
    assert ledger.verify()['integrity_verified'] is True


def test_bound_z3_contract_is_scoped_to_literal_unsat_input(tmp_path):
    store, ledger, claim, _ = prepared_claim(tmp_path, 'UNSAT\n(assert false)')
    receipt = bound_receipt(store, claim, method='z3')
    promote(ledger, claim, receipt, method='z3')
    assert ledger.claims()[claim.claim_id].truth_verified is True


def test_true_lean_source_cannot_be_declared_a_proof_of_false_natural_claim(tmp_path):
    store, ledger, claim, _ = prepared_claim(tmp_path, '2+2=5')
    receipt = bound_receipt(store, claim)
    with pytest.raises(ValueError, match='literal checked Lean source'):
        promote(ledger, claim, receipt)
    assert ledger.claims()[claim.claim_id].truth_verified is False


def test_print_proven_is_not_a_formal_exact_computation_certificate(tmp_path):
    store, ledger, claim, _ = prepared_claim(tmp_path)
    receipt = bound_receipt(store, claim, method='exact_computation')
    with pytest.raises(ValueError, match='scoped computational support'):
        promote(ledger, claim, receipt, method='exact_computation')


@pytest.mark.parametrize('mutation', [
    lambda k: k.update(exit_code=1),
    lambda k: k.update(status=VerificationStatus.UNKNOWN),
    lambda k: k.update(stdout=b'PROVEN\n'),
    lambda k: k['metadata'].update(reported_axioms=['sorryAx']),
    lambda k: k['metadata']['toolchain_identity'].update(sha256='unknown'),
    lambda k: k['metadata']['verification_binding'].update(claim_id='clm_another'),
    lambda k: k['metadata']['verification_binding'].update(exact_statement_sha256='0' * 64),
    lambda k: k['metadata']['verification_binding'].update(formal_input_sha256='0' * 64),
    lambda k: k['metadata']['verification_binding'].update(command_sha256='0' * 64),
    lambda k: k['metadata']['verification_binding'].update(verification_method='z3'),
    lambda k: k['metadata']['verification_binding'].update(scope='universal_natural_language'),
])
def test_formal_receipt_rejects_inconsistent_or_unchecked_results(tmp_path, mutation):
    store, ledger, claim, _ = prepared_claim(tmp_path, LEAN_SOURCE)
    receipt = bound_receipt(store, claim, change=mutation)
    with pytest.raises(ValueError):
        promote(ledger, claim, receipt)
    assert ledger.claims()[claim.claim_id].truth_verified is False


def test_receipt_reviewer_must_match_actual_tool_job(tmp_path):
    store, ledger, claim, _ = prepared_claim(tmp_path, LEAN_SOURCE)
    receipt = bound_receipt(store, claim)
    with pytest.raises(ValueError, match='reviewer/actor mismatch'):
        promote(ledger, claim, receipt, reviewer='job_someone_else')


def test_deleting_formal_output_invalidates_replay_without_rewriting_history(tmp_path):
    store, ledger, claim, _ = prepared_claim(tmp_path, LEAN_SOURCE)
    receipt = bound_receipt(store, claim)
    promote(ledger, claim, receipt)
    original = store.ledger_log.path.read_bytes()
    stdout = next(a for a in receipt.artifacts if a['name'].endswith('-stdout.bin'))
    (store.path / stdout['path']).unlink()
    result = ledger.verify()
    assert result['integrity_verified'] is False
    assert any('retained evidence' in e for e in result['errors'])
    assert store.ledger_log.path.read_bytes() == original


def test_gatekeeper_validates_receipt_and_statement_before_and_during_apply(tmp_path):
    store, ledger, claim, _ = prepared_claim(tmp_path, LEAN_SOURCE)
    receipt = bound_receipt(store, claim)
    report = assess_formalization(exact_statement_sha256=claim_statement_sha256(claim),
                                  required_lemmas=('whole_source',),
                                  results={'whole_source': receipt})
    gate = DiscoveryGatekeeper(store)
    decision = gate.formalization(report, verification_event_hash=receipt.event_hash)
    assert decision.passed is True
    with pytest.raises(ValueError, match='reviewer/actor mismatch'):
        gate.apply(claim.claim_id, decision, reviewer_job_id='job_other',
                   verification_method='lean')
    event = gate.apply(claim.claim_id, decision, reviewer_job_id='job_reviewer',
                       verification_method='lean')
    assert event['payload']['verification_scope'] == 'declared_formal_input'
    assert event['payload']['verification_trust'] == 'local_runner_observation'
    assert event['payload']['authenticated'] is False
    assert ledger.claims()[claim.claim_id].truth_verified is True


def test_gatekeeper_rejects_a_report_for_a_different_statement(tmp_path):
    store, _, claim, _ = prepared_claim(tmp_path, LEAN_SOURCE)
    receipt = bound_receipt(store, claim)
    report = assess_formalization(exact_statement_sha256=hashlib.sha256(b'2+2=5').hexdigest(),
                                  required_lemmas=('whole_source',),
                                  results={'whole_source': receipt})
    decision = DiscoveryGatekeeper(store).formalization(report, verification_event_hash=receipt.event_hash)
    assert decision.passed is False
    assert 'statement differs' in decision.reason


@pytest.mark.parametrize('field,value', [
    ('verification_scope', 'universal_natural_language'),
    ('verification_trust', 'externally_authenticated'),
    ('authenticated', True), ('reported_axioms', ['invented']),
])
def test_rehash_cannot_upgrade_declared_formal_scope_or_authentication(tmp_path, field, value):
    store, ledger, claim, _ = prepared_claim(tmp_path, LEAN_SOURCE)
    receipt = bound_receipt(store, claim)
    promote(ledger, claim, receipt)
    rows = store.ledger_log.records()
    rows[-1]['payload'][field] = value
    rows[-1].pop('event_hash')
    rows[-1]['event_hash'] = sha256_bytes(canonical_json_bytes(rows[-1]))
    store.ledger_log.path.write_bytes(b''.join(canonical_json_bytes(e) + b'\n' for e in rows))
    result = ledger.verify()
    assert result['integrity_verified'] is False
    assert any('scope, trust or axioms' in error for error in result['errors'])
