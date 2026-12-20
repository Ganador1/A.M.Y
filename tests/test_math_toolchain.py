import json

import re
import shutil
import pytest

from cognition.math_discovery import CampaignProvenance, CampaignStore
from cognition.math_discovery.tools import (
    ExactComputationRunner,
    FiniteEnumerationSpec,
    LeanRunner,
    VerificationStatus,
    Z3Runner,
)


def _store(tmp_path, campaign_id="toolchain-test"):
    return CampaignStore.create(
        tmp_path,
        campaign_id,
        problem="Verify a precisely scoped mathematical statement.",
        protocol={"tool_network": "none"},
    )


class _FakeExecutor:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def execute(self, code, language):
        self.calls.append((code, language))
        return self.result


@pytest.mark.parametrize(
    "predicate",
    ["__import__('os').system('id')", "open('/etc/passwd').read()", "other == 1"],
)
def test_exact_enumeration_rejects_non_dsl_expressions(predicate):
    with pytest.raises(ValueError, match="forbidden syntax|only reference"):
        FiniteEnumerationSpec(predicate, 0, 10)


@pytest.mark.asyncio
async def test_exact_enumeration_proves_only_bounded_scope(tmp_path):
    store = _store(tmp_path)
    executor = _FakeExecutor(
        {
            "success": True,
            "stdout": json.dumps(
                {
                    "status": "PROVEN",
                    "summary": "all bounded cases passed",
                    "counterexample": None,
                }
            ),
            "stderr": "",
            "return_code": 0,
        }
    )
    runner = ExactComputationRunner(store, executor=executor)

    result = await runner.run(
        FiniteEnumerationSpec("n * n >= 0", -100, 100),
        job_id="job_exact",
        agent_id="agent_exact",
    )

    assert result.status is VerificationStatus.PROVEN
    assert result.metadata["checked_cases"] == 201
    assert result.metadata["universal_claim_verified"] is False
    assert "n * n >= 0" in executor.calls[0][0]
    assert CampaignProvenance(store).verify()["integrity_verified"] is True


@pytest.mark.asyncio
async def test_exact_enumeration_retains_counterexample_and_timeout_is_unknown(tmp_path):
    disproven_store = _store(tmp_path, "exact-disproven")
    disproven = ExactComputationRunner(
        disproven_store,
        executor=_FakeExecutor(
            {
                "success": True,
                "stdout": json.dumps(
                    {
                        "status": "DISPROVEN",
                        "summary": "counterexample found",
                        "counterexample": {"n": 1},
                    }
                ),
                "stderr": "",
                "return_code": 0,
            }
        ),
    )
    result = await disproven.run(
        FiniteEnumerationSpec("n % 2 == 0", 0, 4),
        job_id="job_disprove",
        agent_id="agent_disprove",
    )
    assert result.status is VerificationStatus.DISPROVEN
    assert result.counterexample == {"n": 1}
    assert result.metadata["counterexample_verified"] is True
    assert result.metadata["result_decisive"] is True

    timeout_store = _store(tmp_path, "exact-timeout")
    timeout = ExactComputationRunner(
        timeout_store,
        executor=_FakeExecutor(
            {
                "success": False,
                "stdout": "",
                "stderr": "Docker timeout",
                "return_code": -1,
            }
        ),
    )
    unknown = await timeout.run(
        FiniteEnumerationSpec("n == n", 0, 4),
        job_id="job_timeout",
        agent_id="agent_timeout",
    )
    assert unknown.status is VerificationStatus.UNKNOWN
    assert unknown.metadata["counterexample_verified"] is False
    assert unknown.metadata["result_decisive"] is False


@pytest.mark.skipif(shutil.which("z3") is None, reason="needs the z3 program (pip install z3-solver)")
@pytest.mark.asyncio
async def test_z3_proves_unsat_and_retains_sat_model(tmp_path):
    store = _store(tmp_path)
    runner = Z3Runner(store)
    # Every integer has one residue in [0, 23], so this finite reduction is
    # equivalent to searching all modular counterexamples without NIA divergence.
    negated_modular_claim = """
(declare-const r Int)
(assert (<= 0 r))
(assert (< r 24))
(assert (= (mod r 2) 1))
(assert (not (= (mod r 3) 0)))
(assert (not (= (mod (* r r) 24) 1)))
"""
    proven = await runner.prove_unsat(
        negated_modular_claim,
        job_id="job_z3_prove",
        agent_id="agent_z3",
    )
    assert proven.status is VerificationStatus.PROVEN
    assert re.match(r"Z3 version \d+\.\d+", proven.metadata["version"])

    false_universal_claim = """
(declare-const n Int)
(assert (not (= (mod (* n n) 24) 1)))
"""
    disproven = await runner.prove_unsat(
        false_universal_claim,
        job_id="job_z3_disprove",
        agent_id="agent_z3",
    )
    assert disproven.status is VerificationStatus.DISPROVEN
    assert "define-fun n" in disproven.counterexample
    assert CampaignProvenance(store).verify()["integrity_verified"] is True


@pytest.mark.asyncio
async def test_z3_rejects_caller_control_commands(tmp_path):
    store = _store(tmp_path)
    result = await Z3Runner(store).prove_unsat(
        "(assert true)\n(check-sat)",
        job_id="job_z3_invalid",
        agent_id="agent_z3",
    )
    assert result.status is VerificationStatus.ERROR
    assert "forbidden" in result.summary

    include = await Z3Runner(store).prove_unsat(
        '(include "/etc/passwd")',
        job_id="job_z3_include",
        agent_id="agent_z3",
    )
    assert include.status is VerificationStatus.ERROR
    assert "include" in include.summary

    exit_with_space = await Z3Runner(store).prove_unsat(
        '( exit)\n(echo "unsat")',
        job_id="job_z3_exit_space",
        agent_id="agent_z3",
    )
    assert exit_with_space.status is VerificationStatus.ERROR
    assert "forbidden" in exit_with_space.summary

    echo_unsat = await Z3Runner(store).prove_unsat(
        '(echo "unsat")',
        job_id="job_z3_echo",
        agent_id="agent_z3",
    )
    assert echo_unsat.status is VerificationStatus.ERROR
    assert "forbidden" in echo_unsat.summary

    comment_evasion = await Z3Runner(store).prove_unsat(
        '(;inline comment\n exit)',
        job_id="job_z3_comment",
        agent_id="agent_z3",
    )
    assert comment_evasion.status is VerificationStatus.ERROR
    assert "forbidden" in comment_evasion.summary


@pytest.mark.asyncio
async def test_z3_process_timeout_is_unknown(tmp_path):
    store = _store(tmp_path)
    fake_z3 = tmp_path / "fake-z3"
    fake_z3.write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
    fake_z3.chmod(0o700)
    result = await Z3Runner(
        store,
        binary=str(fake_z3),
        timeout_seconds=0.02,
    ).prove_unsat(
        "(assert false)",
        job_id="job_z3_timeout",
        agent_id="agent_z3",
    )
    assert result.status is VerificationStatus.UNKNOWN


def test_z3_result_parser_accepts_diagnostic_before_unknown():
    assert Z3Runner._result_token(b"unsupported\nunknown\n") == "unknown"
    assert Z3Runner._result_token(b"warning\nunsat\n") == "unsat"
    assert Z3Runner._result_token(b"sat\nunsat\n") == ""


@pytest.mark.asyncio
async def test_lean_fails_closed_without_isolated_toolchain(tmp_path):
    store = _store(tmp_path)
    result = await LeanRunner(store).verify(
        "theorem tiny : True := by trivial",
        theorem_name="tiny",
        job_id="job_lean",
        agent_id="agent_lean",
    )
    assert result.status is VerificationStatus.ERROR
    assert "local execution refused" in result.summary


@pytest.mark.asyncio
async def test_lean_rejects_sorry_before_execution(tmp_path):
    store = _store(tmp_path)
    result = await LeanRunner(store, allow_local=True, binary="/does/not/exist").verify(
        "theorem tiny : True := by sorry",
        theorem_name="tiny",
        job_id="job_lean_sorry",
        agent_id="agent_lean",
    )
    assert result.status is VerificationStatus.ERROR
    assert "sorry" in result.summary


@pytest.mark.asyncio
async def test_lean_compile_success_and_invalid_proof_are_distinct(tmp_path):
    success_store = _store(tmp_path, "lean-success")
    fake_success = tmp_path / "lean-success-bin"
    fake_success.write_text(
        "#!/bin/sh\necho \"'tiny' does not depend on any axioms\"\nexit 0\n",
        encoding="utf-8",
    )
    fake_success.chmod(0o700)
    success = await LeanRunner(
        success_store,
        binary=str(fake_success),
        allow_local=True,
    ).verify(
        "theorem tiny : True := by trivial",
        theorem_name="tiny",
        job_id="job_lean_success",
        agent_id="agent_lean",
    )
    assert success.status is VerificationStatus.PROVEN
    assert success.metadata["reported_axioms"] == []
    assert success.metadata["toolchain_identity"]["sha256"] != "unknown"

    invalid_store = _store(tmp_path, "lean-invalid")
    fake_invalid = tmp_path / "lean-invalid-bin"
    fake_invalid.write_text("#!/bin/sh\necho 'type mismatch' >&2\nexit 1\n", encoding="utf-8")
    fake_invalid.chmod(0o700)
    invalid = await LeanRunner(
        invalid_store,
        binary=str(fake_invalid),
        allow_local=True,
    ).verify(
        "theorem tiny : True := by trivial",
        theorem_name="tiny",
        job_id="job_lean_invalid",
        agent_id="agent_lean",
    )
    assert invalid.status is VerificationStatus.UNKNOWN


def test_lean_rejects_invalid_container_profile(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(ValueError, match="container_profile"):
        LeanRunner(store, container_profile="untrusted")


@pytest.mark.asyncio
async def test_lean_local_lake_project_identity_is_retained(tmp_path):
    store = _store(tmp_path)
    project = tmp_path / "lean-project"
    project.mkdir()
    for name, content in {
        "lean-toolchain": "leanprover/lean4:v4.32.1\n",
        "lakefile.toml": 'name = "test"\n',
        "lake-manifest.json": '{"version": "1.1.0"}\n',
    }.items():
        (project / name).write_text(content, encoding="utf-8")
    fake_lake = tmp_path / "lake"
    fake_lake.write_text(
        "#!/bin/sh\necho \"'tiny' does not depend on any axioms\"\nexit 0\n",
        encoding="utf-8",
    )
    fake_lake.chmod(0o700)
    fake_lean = tmp_path / "lean"
    fake_lean.write_text("#!/bin/sh\necho 'Lean test version'\n", encoding="utf-8")
    fake_lean.chmod(0o700)

    result = await LeanRunner(
        store,
        binary=str(fake_lean),
        lake_binary=str(fake_lake),
        local_project_dir=project,
        allow_local=True,
    ).verify(
        "theorem tiny : True := by trivial",
        theorem_name="tiny",
        job_id="job_lean_lake",
        agent_id="agent_lean",
    )

    assert result.status is VerificationStatus.PROVEN
    assert f"--dir={project.resolve()}" in store.event_log.records()[-1]["payload"]["command"]
    identity = result.metadata["toolchain_identity"]["project"]
    assert identity["lake-manifest.json_sha256"] != "unavailable"
