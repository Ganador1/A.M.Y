import json

import pytest

from cognition.math_discovery import (
    CampaignProvenance,
    CampaignStore,
    ConstructProgramCompiler,
    DifferenceBasisLocalEvolution,
    DifferenceBasisProgramRunner,
    affine_residues,
    extract_construct_program,
    exact_difference_basis_metrics,
    layered_difference_basis,
    singer_residue_set,
    validate_construct_program,
)


class _FakeExecutor:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def execute(self, code, language):
        self.calls.append((code, language))
        return {
            "success": True,
            "stdout": json.dumps(self.payload),
            "stderr": "",
            "return_code": 0,
        }


class _FakeBroker:
    def __init__(self, content):
        self.content = content
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "message": {"content": self.content},
            "done_reason": "stop",
            "prompt_eval_count": 100,
            "eval_count": 20,
        }


def _store(tmp_path):
    return CampaignStore.create(
        tmp_path,
        "program-frontier-test",
        problem="Find an explicit difference basis.",
        protocol={"execution": "test"},
    )


def test_extract_and_validate_construct_program():
    source = extract_construct_program(
        "Explanation\n```python\ndef helper(x):\n    return x + 1\n\n"
        "def construct():\n    return [0, helper(0), 4, 6]\n```"
    )

    assert source.startswith("def helper")
    validate_construct_program(source)


def test_exact_metrics_expose_gap_and_unique_coverage():
    metrics = exact_difference_basis_metrics([0, 1, 4, 6])

    assert metrics["covered_through"] == 6
    assert metrics["first_missing"] == 7
    assert metrics["ratio"] == pytest.approx(8 / 3)
    assert set(metrics["unique_coverage_by_mark"]) == {0, 1, 4, 6}


def test_exact_metrics_support_an_explicit_larger_audit_limit():
    basis = list(range(501))

    assert not exact_difference_basis_metrics(basis)["valid"]
    metrics = exact_difference_basis_metrics(basis, max_size=501)

    assert metrics["valid"]
    assert metrics["size"] == 501
    assert metrics["covered_through"] == 500


def test_singer_recipe_reproduces_the_public_difference_basis_incumbent():
    q = 89
    modulus = q * q + q + 1
    seed = singer_residue_set(
        q,
        linear_coefficient=1,
        constant_coefficient=4,
    )
    residues = affine_residues(
        seed,
        modulus=modulus,
        multiplier=568,
        shift=4253,
    )
    basis = layered_difference_basis(
        residues,
        modulus=modulus,
        heights=[0, 1, 4, 6],
    )
    metrics = exact_difference_basis_metrics(basis)

    assert len(seed) == 90
    assert basis[:10] == [0, 1, 70, 83, 255, 297, 384, 391, 550, 555]
    assert metrics["size"] == 360
    assert metrics["covered_through"] == 49109
    assert metrics["first_missing"] == 49110
    assert metrics["ratio"] == pytest.approx(2.639027469506608)


def test_local_population_evolution_is_deterministic_and_elitist():
    engine = DifferenceBasisLocalEvolution(population_size=8, seed=17)
    seeds = [
        engine.member([0, 1, 4, 6], "baseline"),
        engine.member([0, 1, 4, 7, 9], "alternate"),
        engine.member([0, 1, 4, 10, 12, 17], "repair"),
    ]
    population = engine.evolve(
        [member for member in seeds if member is not None],
        rounds=4,
        mutations_per_parent=5,
    )

    assert population
    assert population[0].ratio <= 8 / 3
    assert len({member.basis for member in population}) == len(population)
    repeated = DifferenceBasisLocalEvolution(population_size=8, seed=17).evolve(
        [member for member in seeds if member is not None],
        rounds=4,
        mutations_per_parent=5,
    )
    assert [member.basis for member in repeated] == [
        member.basis for member in population
    ]


@pytest.mark.parametrize(
    "source",
    [
        "import os\ndef construct(): return [0, 1]",
        "print('side effect')\ndef construct(): return [0, 1]",
        "def construct(x): return [0, 1]",
        "def construct(): return open('/etc/passwd').read()",
    ],
)
def test_program_validation_rejects_unsafe_or_wrong_contract(source):
    with pytest.raises(ValueError):
        validate_construct_program(source)


@pytest.mark.asyncio
async def test_program_runner_retains_exact_evaluation(tmp_path):
    store = _store(tmp_path)
    executor = _FakeExecutor(
        {
            "valid": True,
            "basis": [0, 1, 4, 6],
            "size": 4,
            "covered_through": 6,
            "ratio": 8 / 3,
        }
    )
    runner = DifferenceBasisProgramRunner(store, executor=executor)

    evaluation, feedback = await runner.evaluate(
        "def construct():\n    return [0, 1, 4, 6]\n",
        candidate_id="prog_test",
        lane="product",
        generation=1,
    )

    assert evaluation.valid is True
    assert evaluation.ratio == pytest.approx(8 / 3)
    assert evaluation.diagnostics["basis_sha256"]
    assert evaluation.diagnostics["strict_improvement"] is False
    assert feedback["sha256"]
    assert executor.calls[0][1] == "python"
    assert "_audit(construct())" in executor.calls[0][0]
    assert CampaignProvenance(store).verify()["integrity_verified"] is True


@pytest.mark.asyncio
async def test_compiler_transcribes_program_and_records_provenance(tmp_path):
    store = _store(tmp_path)
    broker = _FakeBroker("```python\ndef construct():\n    return [0, 1, 4, 6]\n```")
    compiler = ConstructProgramCompiler(
        store,
        broker,
        model="test-model",
        model_digest="a" * 64,
        num_ctx=4096,
        max_tokens=1024,
    )

    source = await compiler.compile(
        candidate_id="prog_compile_test",
        lane="repair",
        generation=1,
        draft={"summary": "retain the known basis"},
        parent_feedback={
            "program": "def construct():\n    return [0, 1, 4, 6]\n",
            "evaluation": {"valid": True, "ratio": 8 / 3},
        },
        parse_error="no program",
    )

    assert source == "def construct():\n    return [0, 1, 4, 6]\n"
    assert broker.calls[0]["temperature"] == 0.0
    assert broker.calls[0]["think"] is False
    events = store.event_log.records()
    assert any(event["event_type"] == "llm_call" for event in events)
    assert any(event["event_type"] == "construct_program_compiled" for event in events)
    assert CampaignProvenance(store).verify()["integrity_verified"] is True
