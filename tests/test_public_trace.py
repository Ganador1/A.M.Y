"""The public trace must rebuild the sealed root and notice any change."""
import json
from pathlib import Path

import pytest

from core.execution_evidence import EvidenceRun, canonical, digest
from scripts.verify import public_trace

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sealed(tmp_path):
    run = EvidenceRun(tmp_path / "run_test", metadata={"config": {"cell": "unit"}})

    def step(name, payload, span):
        run.event(f"{name}.begin", {"input": payload}, span_id=span)

    def end(name, payload, span):
        run.event(f"{name}.end", {"status": "returned", "output": payload}, span_id=span)

    step("heartbeat.cycle", {"cycle": 1, "goal": "g"}, "s1")
    run.event("llm.transport.begin", {"input": {"payload": {"messages": [{"role": "user", "content": "hi"}]}}}, span_id="s2")
    end("llm.transport", {"response": {"model": "m", "eval_count": 5, "message": {"content": "{}", "thinking": "because"}}}, "s2")
    answer = {"action_type": "experiment", "action_details": {"hypothesis": "2+2=4", "code": "print(4)"}}
    run.event("reasoning.json_selection", {"raw_response_text": json.dumps(answer)})
    run.event("sandbox.output", {"stdout": run.blob("stdout.bin", b"4\n"), "stderr": run.blob("stderr.bin", b"File /var/folders/ab/accountid123/T/x/experiment.py"),
                                 "files": {"experiment.py": run.blob("experiment.py", b"print(4)")}})
    run.event("frontier.candidate_verified", {"accepted": True, "valid": True, "statement": "ok",
                                              "witness_path": "/" + "Users/somebody/secret/w.json"})
    end("heartbeat.cycle", {}, "s1")
    root = run.seal()["root_sha256"]
    out = tmp_path / "trace"
    report = public_trace.export(run.path, out, root=root, thinking={1})
    assert report["verified"], report["errors"]
    return run.path, out, root


def edit(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_trace_rebuilds_the_sealed_root_and_is_readable(sealed):
    _, out, root = sealed
    report = public_trace.verify(out, root=root)
    assert report["verified"] and report["root_sha256"] == root and report["cycles"] == 1
    assert report["items"]["redacted"] == 2
    assert "2+2=4" in (out / "TIMELINE.md").read_text()
    assert "print(4)" in public_trace.show(out, cycle=1, full=True)
    assert (out / "reasoning_cycle_001.txt").read_text().strip() == "because"


def test_private_paths_are_not_exported(sealed):
    _, out, _ = sealed
    for path in out.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "somebody" not in text and "accountid123" not in text


@pytest.mark.parametrize("change", [
    lambda d: d["events"].pop(3),
    lambda d: d["events"][2].__setitem__(0, "2020-01-01T00:00:00+00:00"),
    lambda d: d["events"].__setitem__(slice(2, 4), d["events"][3:1:-1]),
    lambda d: d["seal"].__setitem__("status", "other"),
])
def test_changing_the_chain_is_detected(sealed, change):
    _, out, _ = sealed
    edit(out / "chain.json", change)
    assert not public_trace.verify(out)["verified"]


def test_changing_shown_content_is_detected(sealed):
    _, out, _ = sealed

    def change(d):
        item = next(i for i in d["cycles"][0]["items"] if i["role"] == "program_stdout")
        item["text"] = "5\n"
    edit(out / "trace.json", change)
    assert not public_trace.verify(out)["verified"]


def test_another_root_and_an_altered_run_are_refused(sealed, tmp_path):
    run, out, _ = sealed
    assert not public_trace.verify(out, root="0" * 64)["verified"]
    with pytest.raises(SystemExit):
        public_trace.export(run, tmp_path / "again", root="0" * 64)


def test_published_traces_match_their_listed_roots():
    folder = ROOT / "release_evidence" / "traces"
    roots = json.loads((folder / "ROOTS.json").read_text())["roots"]
    assert set(roots) == {p.name for p in folder.iterdir() if p.is_dir()}
    for name, root in roots.items():
        report = public_trace.verify(folder / name, root=root)
        assert report["verified"], (name, report["errors"])


def test_canonical_form_is_stable():
    assert canonical({"b": 1, "a": "ñ"}) == '{"a":"ñ","b":1}'.encode()
    assert digest(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
