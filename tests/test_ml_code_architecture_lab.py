import hashlib
import json

import pytest

from atlas.app import ml_code_architecture_lab as code_lab


SOURCE = '''MODEL = graph(
 stem=16, activation="relu", norm=True, dropout=0.0, head="spatial",
 nodes=[
  node(inputs=[-1], merge="add", op="conv3", channels=32, pool=True),
  node(inputs=[0], merge="add", op="sep3", channels=64, pool=True),
 ])
'''


def test_candidate_program_compiles_to_valid_graph():
    architecture = code_lab.compile_candidate(SOURCE)
    assert architecture["family"] == "graph"
    assert architecture["nodes"][1]["op"] == "sep3"


@pytest.mark.parametrize("source", [
    "import os\nMODEL = graph()",
    "MODEL = __import__('os')",
    "open('/tmp/escape', 'w')",
    "MODEL = graph(**{})",
    "MODEL = graph(stem=(1).__class__)",
])
def test_candidate_program_has_no_external_capabilities(source):
    with pytest.raises((ValueError, SyntaxError)):
        code_lab.compile_candidate(source)


def test_write_creates_immutable_hashed_revision(tmp_path, monkeypatch):
    pytest.importorskip("torch", reason="needs PyTorch (see requirements-ml-lab.txt)")
    monkeypatch.setattr(code_lab.lab, "execute", lambda request, root: {"phase": "search"})
    result = code_lab._write_revision(tmp_path, {
        "operation": "write", "source": SOURCE, "parents": [], "rationale": "Fresh code hypothesis"})
    path = tmp_path / "code-workspace/revision-001/candidate.py"
    assert result["revision"]["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert json.loads((tmp_path / "code-workspace/index.json").read_text())["revisions"][0]["id"] == "revision-001"


def test_semantic_duplicate_does_not_create_a_second_revision(tmp_path, monkeypatch):
    pytest.importorskip("torch", reason="needs PyTorch (see requirements-ml-lab.txt)")
    monkeypatch.setattr(code_lab.lab, "execute", lambda request, root: {"phase": "search"})
    request = {"operation": "write", "source": SOURCE, "parents": [], "rationale": "First hypothesis"}
    code_lab._write_revision(tmp_path, request)
    duplicate = code_lab._write_revision(tmp_path, {**request, "rationale": "Same architecture again"})
    assert duplicate["status"] == "semantic_duplicate"
    assert len(code_lab._index(tmp_path)["revisions"]) == 1


def test_status_exposes_only_code_operations(tmp_path, monkeypatch):
    monkeypatch.setattr(code_lab.lab, "execute", lambda request, root: {
        "schema": "inner", "phase": "search", "operations": "evaluate(architecture)"})
    result = code_lab.execute({"operation": "status"}, tmp_path)
    assert result["schema"] == code_lab.SCHEMA and result["laboratory_schema"] == "inner"
    assert "evaluate(revision)" in result["operations"]
    assert "evaluate(architecture)" not in result["operations"]


def test_adaptive_code_cannot_mislabel_itself_as_random_control(tmp_path, monkeypatch):
    pytest.importorskip("torch", reason="needs PyTorch (see requirements-ml-lab.txt)")
    monkeypatch.setattr(code_lab.lab, "execute", lambda request, root: {"phase": "search"})
    with pytest.raises(ValueError, match="random-control"):
        code_lab._write_revision(tmp_path, {
            "operation": "write", "source": SOURCE, "parents": [],
            "rationale": "This is the random control"})


def test_code_failure_is_hash_chained_and_recovered(tmp_path, monkeypatch):
    pytest.importorskip("torch", reason="needs PyTorch (see requirements-ml-lab.txt)")
    monkeypatch.setattr(code_lab.lab, "execute", lambda request, root: {"phase": "search"})
    bad = {"operation": "write", "source": "MODEL = forbidden()", "parents": [], "rationale": "bad"}
    with pytest.raises(ValueError):
        code_lab.execute(bad, tmp_path)
    good = {"operation": "write", "source": SOURCE, "parents": [], "rationale": "corrected"}
    result = code_lab.execute(good, tmp_path)
    assert result["code_event"]["recovery_of"] == "code-event-0001"
    assert result["recovery_metrics"] == {"attempts": 2, "failures": 1,
                                           "recovered_failures": 1, "unresolved_failures": 0}


def test_literature_revision_binds_real_receipt(tmp_path, monkeypatch):
    pytest.importorskip("torch", reason="needs PyTorch (see requirements-ml-lab.txt)")
    receipt = {"schema": "amy.literature_receipt.v1", "id": "literature-real",
               "sequence": 1, "query": "residual networks", "domain": "computer_science", "result": {"papers": []}}
    path = tmp_path / "literature-receipts.jsonl"
    path.write_text(json.dumps(receipt) + "\n")
    monkeypatch.setenv("AMY_ML_LITERATURE_RECEIPTS", str(path))
    monkeypatch.setattr(code_lab, "CODE_PROTOCOL", "pilot-v2")
    monkeypatch.setattr(code_lab, "CODE_ARM", "open_literature")
    monkeypatch.setattr(code_lab.lab, "execute", lambda request, root: {"phase": "search"})
    result = code_lab._write_revision(tmp_path, {"operation": "write", "source": SOURCE, "parents": [],
                                      "rationale": "test cited idea", "literature_receipts": ["literature-real"]})
    assert result["revision"]["literature_receipts"] == ["literature-real"]
    with pytest.raises(ValueError, match="unknown literature"):
        code_lab._write_revision(tmp_path, {"operation": "write", "source": SOURCE.replace('sep3', 'sep5'),
                                 "parents": [], "rationale": "fabricated citation",
                                 "literature_receipts": ["literature-made-up"]})
