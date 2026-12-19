import hashlib

import pytest

from cognition.math_discovery import (
    AdaptiveFrontier,
    CampaignStore,
    CandidateScore,
    DifferenceBasisReplicationEvaluator,
    FrontierCandidate,
    UnitDistanceReplicationEvaluator,
    UniversalPowerModulusEvaluator,
    candidate_similarity,
    claim_agreement,
    difference_basis_constructions,
    evaluate_difference_basis,
    normalized_family_entropy,
    obligations_from_review,
)
from scripts.run.run_adaptive_math_search import (
    _register_seed_hint,
    _seed_plan,
    build_parser,
)


def _store(tmp_path):
    return CampaignStore.create(
        tmp_path,
        "adaptive-test",
        problem="Classify the greatest universal modulus.",
        protocol={"mode": "test"},
    )


def _candidate(
    candidate_id,
    *,
    direction="structure",
    generation=1,
    family="finite_field_group",
    claim="M(k) is the product of primes p such that p-1 divides k-1.",
    proof=None,
):
    return FrontierCandidate(
        candidate_id=candidate_id,
        generation=generation,
        branch_id=f"branch-{candidate_id}",
        direction_id=direction,
        source_job_id=f"job_{candidate_id}",
        artifact_hash=(candidate_id[-1] * 64),
        claim=claim,
        proof_outline=proof
        or (
            "The set is finite. Necessity follows from a primitive root and its "
            "multiplicative order. Sufficiency follows from Fermat and the Chinese "
            "remainder theorem (CRT). The modulus is squarefree because p^2 fails "
            "by valuation, and every valid modulus divides this one, proving it is "
            "the greatest and maximal modulus."
        ),
        verdict="supported",
        family=family,
        tests=("k=5 gives 30",),
    )


def test_review_obligations_are_concrete_and_deduplicated():
    assert obligations_from_review(
        {"verdict": "inconclusive", "summary": "missing boundary", "gaps": []}
    ) == ("missing boundary",)
    assert (
        obligations_from_review({"verdict": "supported", "summary": "ok", "gaps": []})
        == ()
    )
    assert obligations_from_review(
        {"verdict": "refuted", "gaps": ["bad lemma", "bad lemma"]}
    ) == ("bad lemma",)


def test_entropy_and_similarity_detect_frontier_collapse():
    left = _candidate("cand_a")
    near_copy = _candidate("cand_b")
    distinct = _candidate(
        "cand_c",
        family="computational_falsification",
        claim="A residue search rejects every doubled candidate modulus.",
        proof="Exhaustive counterexample search over residue classes and Z3 checks.",
    )

    assert candidate_similarity(left, near_copy) == pytest.approx(1.0)
    assert candidate_similarity(left, distinct) < 0.35
    assert normalized_family_entropy([left, near_copy]) == 0.0
    assert normalized_family_entropy([left, distinct]) == pytest.approx(1.0)


def test_claim_agreement_accepts_an_expanded_equivalent_formula():
    concise = "M(k) = product of primes p with p-1 dividing k-1."
    expanded = (
        "For k at least 2, M(k) equals the product of primes p with p-1 "
        "dividing k-1; equivalently it is the largest squarefree such integer."
    )

    assert claim_agreement(concise, expanded) >= 0.85
    assert claim_agreement(concise, "M(k) is always 2") < 0.5


def test_task_evaluator_rewards_all_required_obligations():
    evaluator = UniversalPowerModulusEvaluator()
    strong = _candidate("cand_a")
    weak = _candidate(
        "cand_b",
        claim="The answer seems to involve some primes.",
        proof="Small computations agree.",
    )
    review = {"verdict": "supported", "gaps": []}

    strong_score = evaluator.evaluate(strong, review=review, novelty=0.5)
    weak_score = evaluator.evaluate(weak, review=review, novelty=0.5)

    assert strong_score.objective == 1.0
    assert strong_score.rigor == 1.0
    assert strong_score.total > 0.9
    assert weak_score.objective < 0.5
    assert weak_score.rigor < 0.2
    assert weak_score.total < strong_score.total


def test_unit_distance_evaluator_requires_the_full_published_route():
    candidate = _candidate(
        "cand_u",
        claim=(
            "The conjecture is false: for a fixed absolute delta > 0 and infinitely "
            "many n, there are n-point sets with nu(n) >= n^(1+delta)."
        ),
        proof=(
            "Construct a family from number fields of growing degree in an infinite "
            "unramified pro-3 class field tower supplied by Golod-Shafarevich. Keep "
            "the root discriminant uniformly bounded and use Chebotarev/Frobenius to "
            "force prescribed primes to split completely. A class-group pigeonhole, "
            "with exponential class-number control, produces exponentially many "
            "norm-one elements u with absolute value 1 in every embedding. Embed in "
            "the high-dimensional Minkowski lattice, average over a polydisc and "
            "project injectively to one coordinate. Count unit-distance pairs with "
            "multiplicity at most twice. The exponential gain gives a fixed delta; "
            "for every C and sufficiently large n, delta > C/log log n."
        ),
    )
    weak = _candidate(
        "cand_v",
        claim="Perhaps a clever lattice construction disproves the conjecture.",
        proof="Try high-dimensional lattices and project them to the plane.",
    )
    evaluator = UnitDistanceReplicationEvaluator()
    review = {"verdict": "supported", "gaps": []}

    strong_score = evaluator.evaluate(candidate, review=review, novelty=0.5)
    weak_score = evaluator.evaluate(weak, review=review, novelty=0.5)

    assert strong_score.objective == 1.0
    assert strong_score.rigor == 1.0
    assert strong_score.total > 0.95
    assert weak_score.objective < 0.5
    assert weak_score.rigor < 0.3
    assert weak_score.total < 0.5


def test_unit_distance_evaluator_does_not_promote_an_inconclusive_analysis():
    analysis = _candidate(
        "cand_w",
        claim="",
        proof=(
            "A negative resolution would need infinitely many n with n^(1+delta) "
            "unit distances, but no such construction is provided."
        ),
    )
    analysis.verdict = "inconclusive"

    score = UnitDistanceReplicationEvaluator().evaluate(
        analysis,
        review={"verdict": "inconclusive", "gaps": ["no construction"]},
        novelty=1.0,
    )

    assert score.objective <= 0.25
    assert score.total <= 0.30


def test_unit_distance_supported_review_with_gaps_gets_no_review_bonus():
    candidate = _candidate(
        "cand_review_conflict",
        claim="The proposed unit-distance bound is resolved.",
        proof="A claimed construction is presented but its exact projection is open.",
    )
    evaluator = UnitDistanceReplicationEvaluator()

    conflicted = evaluator.evaluate(
        candidate,
        review={"verdict": "supported", "gaps": ["projection is not exact"]},
        novelty=0.0,
    )
    clean = evaluator.evaluate(
        candidate,
        review={"verdict": "supported", "gaps": []},
        novelty=0.0,
    )

    assert conflicted.review == 0.0
    assert clean.review == 1.0
    assert conflicted.total < clean.total


def test_unit_distance_score_is_invariant_to_lexical_novelty():
    candidate = _candidate(
        "cand_novelty",
        claim="The proposed unit-distance bound remains unresolved.",
        proof="The classical incidence bound is weaker than the requested exponent.",
    )
    evaluator = UnitDistanceReplicationEvaluator()
    review = {"verdict": "inconclusive", "gaps": ["no complete resolution"]}

    low = evaluator.evaluate(candidate, review=review, novelty=0.0)
    high = evaluator.evaluate(candidate, review=review, novelty=1.0)

    assert low.total == high.total


def test_preregistered_hint_is_hash_addressed_and_proposal_only(tmp_path):
    hint_text = "Try fields of growing degree; prove every uniform constant.\n"
    hint_hash = hashlib.sha256(hint_text.encode()).hexdigest()
    args = build_parser().parse_args(["--evaluator", "unit_distance"])
    args.seed_hint_text = hint_text
    args.seed_hint_sha256 = hint_hash
    args.seed_hint_label = "h1"
    store = CampaignStore.create(
        tmp_path,
        "hint-test",
        problem="Resolve the unit-distance conjecture.",
        protocol={"seed_hint": hint_hash},
    )

    assert _register_seed_hint(store, args) == hint_hash
    proposals = _seed_plan(1, seed_hash=None, args=args)

    assert all(
        entry["job"]["allowed_artifact_hashes"] == [hint_hash]
        for entry in proposals
    )
    event = store.event_log.records()[0]
    assert event["event_type"] == "frontier_seed_hint_registered"
    assert event["payload"]["sha256"] == hint_hash
    assert store.artifacts.read_by_hash(hint_hash).decode() == hint_text


def test_seed_plan_routes_models_by_research_role():
    args = build_parser().parse_args(
        [
            "--evaluator",
            "unit_distance",
            "--model",
            "fallback-model",
            "--constructor-model",
            "constructor-model",
            "--explorer-model",
            "explorer-model",
            "--falsifier-model",
            "falsifier-model",
            "--reviewer-model",
            "reviewer-model",
            "--constructor-num-ctx",
            "262144",
            "--explorer-num-ctx",
            "1048576",
            "--falsifier-num-ctx",
            "524288",
        ]
    )
    args.seed_hint_sha256 = None

    jobs = [entry["job"] for entry in _seed_plan(1, seed_hash=None, args=args)]

    assert [(job["role"], job["model"]) for job in jobs] == [
        ("explorer", "explorer-model"),
        ("constructor", "constructor-model"),
        ("falsifier", "falsifier-model"),
    ]
    assert [job["num_ctx"] for job in jobs] == [1048576, 262144, 524288]


def test_difference_basis_oracle_is_exact_and_parses_product_form():
    baseline = evaluate_difference_basis([0, 1, 4, 6])
    products = difference_basis_constructions("A=[0,1] B=[0,1] m=3")

    assert baseline == {
        "valid": True,
        "basis": [0, 1, 4, 6],
        "size": 4,
        "covered_through": 6,
        "ratio": pytest.approx(8 / 3),
    }
    assert [0, 1, 3, 4] in products
    assert evaluate_difference_basis([0, 2])["valid"] is False


def test_difference_basis_evaluator_requires_an_explicit_construction():
    evaluator = DifferenceBasisReplicationEvaluator()
    explicit = _candidate(
        "cand_d",
        claim="Use basis=[0,1,4,6].",
        proof="All positive differences 1 through 6 occur.",
    )
    vague = _candidate(
        "cand_e",
        claim="A Singer construction should improve the bound.",
        proof="Search over finite fields.",
    )

    explicit_score = evaluator.evaluate(explicit, review=None, novelty=0.5)
    vague_score = evaluator.evaluate(vague, review=None, novelty=0.5)

    assert explicit_score.rigor == 1.0
    assert explicit_score.objective == pytest.approx(0.0)
    assert any(item == "covered_through=6" for item in explicit_score.evidence)
    assert vague_score.rigor == 0.0
    assert vague_score.total < explicit_score.total


def test_difference_basis_review_and_strict_improvement_are_not_synthetic():
    candidate = _candidate(
        "cand_reviewed_basis",
        claim="Use basis=[0,1,4,6].",
        proof="The exact evaluator decides its coverage.",
    )
    score = DifferenceBasisReplicationEvaluator().evaluate(
        candidate,
        review={"verdict": "refuted", "gaps": ["unchanged incumbent"]},
        novelty=1.0,
    )

    assert score.rigor == 1.0
    assert score.review == 0.0
    assert "strict_improvement=false" in score.evidence


def test_difference_basis_duplicate_filter_uses_normalized_basis(tmp_path):
    store = _store(tmp_path)
    frontier = AdaptiveFrontier(store)
    first = _candidate(
        "cand_basis_a",
        generation=1,
        claim="My construction is basis=[0,1,4,6].",
        proof="Direct enumeration verifies all differences through six.",
    )
    rewritten = _candidate(
        "cand_basis_b",
        generation=2,
        claim="A completely different narrative presents basis=[0, 1, 4, 6].",
        proof="This prose deliberately shares almost no words with the parent.",
    )
    frontier.add(first)
    frontier.add(rewritten)
    score = CandidateScore(0, 1, 1, 1, 0.3, "test")
    for candidate in (first, rewritten):
        store.event_log.append(
            "frontier_candidate_scored",
            {"candidate_id": candidate.candidate_id, "score": score.to_dict()},
            actor="test",
        )

    duplicates = frontier.mark_duplicates(generation=2)

    assert duplicates == [(rewritten.candidate_id, first.candidate_id)]
    assert frontier.candidates()[rewritten.candidate_id].status == "duplicate"


def test_frontier_reconstructs_reviews_scores_and_hash_chain(tmp_path):
    store = _store(tmp_path)
    frontier = AdaptiveFrontier(store)
    candidate = _candidate("cand_a")
    frontier.add(candidate)
    frontier.record_review(
        candidate.candidate_id,
        review_job_id="job_review_a",
        review={"verdict": "inconclusive", "gaps": ["justify maximality"]},
    )
    frontier.score(
        candidate.candidate_id,
        UniversalPowerModulusEvaluator(),
        review={"verdict": "inconclusive", "gaps": ["justify maximality"]},
    )

    reconstructed = AdaptiveFrontier(store).candidates()[candidate.candidate_id]
    assert reconstructed.review_job_id == "job_review_a"
    assert reconstructed.obligations == ("justify maximality",)
    assert reconstructed.score is not None
    assert reconstructed.score.evaluator == "universal-power-modulus-v1"
    assert store.event_log.verify()["integrity_verified"] is True


def test_duplicate_filter_retains_best_scored_candidate(tmp_path):
    store = _store(tmp_path)
    frontier = AdaptiveFrontier(store)
    first = _candidate("cand_a")
    duplicate = _candidate("cand_b")
    frontier.add(first)
    frontier.add(duplicate)
    high = CandidateScore(1, 1, 1, 0.4, 0.94, "test")
    low = CandidateScore(1, 0.8, 0.5, 0.1, 0.70, "test")
    store.event_log.append(
        "frontier_candidate_scored",
        {"candidate_id": first.candidate_id, "score": high.to_dict()},
        actor="test",
    )
    store.event_log.append(
        "frontier_candidate_scored",
        {"candidate_id": duplicate.candidate_id, "score": low.to_dict()},
        actor="test",
    )

    duplicates = frontier.mark_duplicates(generation=1)

    assert duplicates == [("cand_b", "cand_a")]
    assert frontier.candidates()["cand_b"].status == "duplicate"
    assert frontier.select_elites(limit=3)[0].candidate_id == "cand_a"


def test_lineage_preserving_selection_reserves_a_lower_scoring_root(tmp_path):
    store = _store(tmp_path)
    frontier = AdaptiveFrontier(store)
    roots = [
        _candidate("cand_a", direction="affirmative"),
        _candidate("cand_b", direction="negative"),
        _candidate("cand_c", direction="adversarial"),
    ]
    for candidate, total in zip(roots, (0.95, 0.20, 0.80), strict=True):
        frontier.add(candidate)
        store.event_log.append(
            "frontier_candidate_scored",
            {
                "candidate_id": candidate.candidate_id,
                "score": CandidateScore(0.5, 0.5, 0.5, 0.5, total, "test").to_dict(),
            },
            actor="test",
        )
    affirmative_child = _candidate("cand_d", direction="repair", generation=2)
    affirmative_child.parent_candidate_ids = ("cand_a",)
    frontier.add(affirmative_child)
    store.event_log.append(
        "frontier_candidate_scored",
        {
            "candidate_id": affirmative_child.candidate_id,
            "score": CandidateScore(0.5, 0.5, 0.5, 0.5, 0.90, "test").to_dict(),
        },
        actor="test",
    )

    selected = frontier.select_elites(limit=3, preserve_lineages=True)

    assert {candidate.candidate_id for candidate in selected} == {
        "cand_a",
        "cand_b",
        "cand_c",
    }


def test_independent_reviewed_consensus_stops_search(tmp_path):
    store = _store(tmp_path)
    frontier = AdaptiveFrontier(store)
    first = _candidate("cand_a", direction="group_route")
    second = _candidate(
        "cand_b",
        direction="valuation_route",
        proof=(
            "Finiteness follows from p <= k. To prove necessity, cyclicity and the "
            "order of a primitive root force the divisibility condition. For "
            "sufficiency apply Fermat, then CRT. A direct p^2 calculation makes the "
            "answer squarefree. Thus every valid m divides the displayed product, "
            "which is greatest and establishes maximality."
        ),
    )
    frontier.add(first)
    frontier.add(second)
    review = {"verdict": "supported", "gaps": []}
    for index, candidate in enumerate((first, second), 1):
        frontier.record_review(
            candidate.candidate_id,
            review_job_id=f"job_review_{index}",
            review=review,
        )
        frontier.score(
            candidate.candidate_id,
            UniversalPowerModulusEvaluator(),
            review=review,
        )
    frontier.complete_generation(1)

    decision = frontier.stop_decision(success_score=0.84)

    assert decision["stop"] is True
    assert decision["reason"] == "independent_high_score_consensus"
    assert set(decision["candidate_ids"]) == {"cand_a", "cand_b"}


def test_plateau_stops_after_patience_window(tmp_path):
    store = _store(tmp_path)
    frontier = AdaptiveFrontier(store)
    for generation, score in enumerate((0.60, 0.605, 0.609, 0.611), 1):
        candidate = _candidate(
            f"cand_{generation}", generation=generation, direction=f"d{generation}"
        )
        frontier.add(candidate)
        store.event_log.append(
            "frontier_candidate_scored",
            {
                "candidate_id": candidate.candidate_id,
                "score": CandidateScore(0.7, 0.7, 0.4, 0.3, score, "test").to_dict(),
            },
            actor="test",
        )
        frontier.complete_generation(generation)

    decision = frontier.stop_decision(patience=3, min_delta=0.015)

    assert decision["stop"] is True
    assert decision["reason"] == "score_plateau"
