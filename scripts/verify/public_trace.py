#!/usr/bin/env python3
"""Publish, check and read the inside of a sealed AMY run.

    python scripts/verify/public_trace.py export RUN_DIR OUT_DIR --root ROOT [--thinking 12,13] [--identifiers FILE]
    python scripts/verify/public_trace.py verify TRACE_DIR [--root ROOT]
    python scripts/verify/public_trace.py show TRACE_DIR [--cycle N] [--full]

A sealed run holds one hash-chained event per instrumented step and the exact bytes of every input and output.
Those bytes can be hundreds of megabytes and can contain private paths, so a public trace has two parts:

* ``chain.json``: every event and the seal, without loss. ``verify`` rebuilds each event, recomputes the whole
  chain and the root. Removing, adding or reordering a step changes the root.
* ``trace.json``: for each cycle, the content a reader needs: the focus, the model's complete visible answer
  (with its code), tool inputs and outputs, program output, verifier decisions and reflections. An item marked
  ``exact`` must hash to the value in the chain. An item marked ``redacted`` had a private path or name replaced,
  so its hash is listed but cannot be recomputed from the public text.

``verify`` and ``show`` use the standard library only and need no model, key or network. A valid chain shows that
the records were not changed after sealing. It does not show that a claim is true, who produced the records, or
which model the provider really ran.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

SCHEMA = "amy.public_trace.v1"
EVENT_FIELDS = ["timestamp_utc", "kind", "actor", "span_id", "parent_id", "sha256", "size_bytes"]
CONTENT_KINDS = {
    "heartbeat.attend.end": "focus",
    "reasoning.json_selection": "model_answer",
    "atlas.scientific_tool.begin": "tool_input",
    "atlas.scientific_tool.end": "tool_output",
    "frontier.candidate_verified": "host_verifier",
    "frontier.dead_end_recorded": "dead_end",
    "reflection.parsed_response": "reflection",
    "frontier.candidate_rejected": "host_verifier",
    "mission.proposal.end": "mission_change",
    "run.session_finish": "session_finish",
    "reasoning.parse_failed": "failure",
    "reasoning.completion_rejected": "failure",
    "reasoning.failed": "failure",
    "reflection.completion_rejected": "failure",
    "atlas.tool_exception": "failure",
    "operator.tool_blocked": "blocked_request",
    "operator.action_blocked": "blocked_request",
}
OUTPUT_LIMIT = 20_000
# macOS names each account's temporary folder with an identifier that stays the same.
ACCOUNT_TEMP = re.compile(r"(?:/private)?/var/folders/[^/\s]+/[^/\s]+/T\b")


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob_path(sha: str) -> str:
    return f"blobs/{sha}.bin"


# ---------------------------------------------------------------- export
def export(run_dir: Path, out_dir: Path, *, root: str, thinking=(), identifiers=()):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from core.execution_evidence import verify_run
    from scripts.release.privacy import EMAIL, findings, sanitize

    checked = verify_run(run_dir, expected_root=root)
    if not checked["integrity_verified"]:
        raise SystemExit("refusing to export: " + "; ".join(checked["errors"][:5]))
    if out_dir.exists():
        raise SystemExit("output must be a new directory")

    def raw(ref):
        return (run_dir / ref["path"]).read_bytes()

    def clean(text):
        text, changes = sanitize(text, identifiers)
        text, n = EMAIL.subn("contact@example.invalid", text)
        text, m = ACCOUNT_TEMP.subn("/tmp", text)
        if findings(text, identifiers):
            raise SystemExit("private data left after sanitizing")
        return text, bool(changes or n or m)

    def item(ref, *, as_json):
        data = raw(ref)
        text, redacted = clean(data.decode("utf-8", "replace"))
        out = {"sha256": ref["sha256"], "size_bytes": ref["size_bytes"]}
        if as_json:
            out["status"] = "redacted" if redacted else "exact"
            out["content"] = json.loads(text)
        else:
            cut = len(text) > OUTPUT_LIMIT
            out["status"] = "redacted" if redacted else "shortened" if cut else "exact"
            out["text"] = text[:OUTPUT_LIMIT]
            if not redacted and not cut and text.encode("utf-8") != data:
                out["status"] = "redacted"
        return out

    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    seal = json.loads((run_dir / "seal.json").read_bytes())
    seal["blobs"] = {name[6:-4]: ref["size_bytes"] for name, ref in seal["blobs"].items()}
    rows = []
    for e in events:
        p = e["payload"]
        if p["label"] != e["kind"] + ".json" or p["media_type"] != "application/json" or p["path"] != blob_path(p["sha256"]):
            raise SystemExit("unexpected payload reference")
        rows.append([e["timestamp_utc"], e["kind"], e["actor"], e["span_id"], e["parent_id"], p["sha256"], p["size_bytes"]])

    cycles, current, thoughts = [], None, {}
    opening = {"cycle": 0, "events": [1, None], "items": [], "model_calls": []}
    for number, e in enumerate(events, 1):
        kind, ref = e["kind"], e["payload"]
        if kind == "heartbeat.cycle.begin":
            current = {"cycle": json.loads(raw(ref))["input"]["cycle"], "started_utc": e["timestamp_utc"],
                       "events": [number, None], "items": [], "model_calls": []}
            cycles.append(current)
        target = current or opening
        target["events"][1] = number
        if kind == "run.started":
            start = json.loads(raw(ref))
            text, _ = clean(json.dumps(start["metadata"], ensure_ascii=False))
            opening["run"] = {"environment": start["environment"], "configuration": json.loads(text),
                              "source_files": {clean(Path(k).name)[0]: v["sha256"] for k, v in start["sources"].items()}}
        elif kind == "llm.transport.begin" and not opening.get("first_request"):
            opening["first_request"] = dict(item(ref, as_json=True), event=number)
        elif kind == "llm.transport.end":
            out = json.loads(raw(ref)).get("output") or {}
            answer = out.get("response") or {} if isinstance(out, dict) else {}
            message = answer.get("message") or {}
            hidden = message.get("thinking") or ""
            target["model_calls"].append({
                "event": number, "model": answer.get("model"), "done_reason": answer.get("done_reason"),
                "input_tokens": answer.get("prompt_eval_count"), "output_tokens": answer.get("eval_count"),
                "visible_characters": len(message.get("content") or ""), "reasoning_characters": len(hidden)})
            if hidden and target["cycle"] in thinking:
                thoughts.setdefault(target["cycle"], []).append(clean(hidden)[0])
        elif kind == "sandbox.output":
            evidence = json.loads(raw(ref))
            for name in ("stdout", "stderr"):
                if evidence.get(name, {}).get("size_bytes"):
                    target["items"].append(dict(item(evidence[name], as_json=False), event=number, role="program_" + name))
            code = evidence.get("files", {}).get("experiment.py")
            if code:
                target["items"].append({"event": number, "role": "executed_code", "status": "hash_only",
                                        "sha256": code["sha256"], "size_bytes": code["size_bytes"]})
        elif kind == "reasoning.decision.end":
            decision = dict(item(ref, as_json=True), event=number, role="decision")
            if not _answer(target):  # no raw answer in older runs, or an answer that is not one plain JSON object
                target["items"].append(decision)
        elif kind == "heartbeat.act.end":
            output = json.loads(raw(ref)).get("output")
            if isinstance(output, dict) and output.get("type") == "search_literature":
                target["items"].append(dict(item(ref, as_json=True), event=number, role="literature_result"))
        elif kind in CONTENT_KINDS:
            target["items"].append(dict(item(ref, as_json=True), event=number, role=CONTENT_KINDS[kind]))

    out_dir.mkdir(parents=True)
    (out_dir / "chain.json").write_text(json.dumps(
        {"schema": SCHEMA, "run_id": seal["run_id"], "event_fields": EVENT_FIELDS, "seal": seal, "events": rows},
        ensure_ascii=False, separators=(",", ":")).replace('],["', '],\n["') + "\n", encoding="utf-8")
    (out_dir / "trace.json").write_text(json.dumps(
        {"schema": SCHEMA, "run_id": seal["run_id"], "root_sha256": seal["root_sha256"], "opening": opening, "cycles": cycles},
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for cycle, texts in thoughts.items():
        (out_dir / f"reasoning_cycle_{cycle:03d}.txt").write_text("\n\n===== next model call =====\n\n".join(texts) + "\n", encoding="utf-8")
    (out_dir / "TIMELINE.md").write_text(timeline(out_dir), encoding="utf-8")
    return verify(out_dir, root=root)


# ---------------------------------------------------------------- verify
def verify(trace_dir: Path, *, root: str | None = None) -> dict:
    chain = json.loads((trace_dir / "chain.json").read_text(encoding="utf-8"))
    trace = json.loads((trace_dir / "trace.json").read_text(encoding="utf-8"))
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    check(chain["schema"] == trace["schema"] == SCHEMA and chain["event_fields"] == EVENT_FIELDS, "schema")
    previous, lines, known, rows = "", hashlib.sha256(), set(), chain["events"]
    for number, (when, kind, actor, span, parent, sha, size) in enumerate(rows, 1):
        event = {"schema_version": 1, "run_id": chain["run_id"], "sequence": number, "previous_hash": previous,
                 "timestamp_utc": when, "kind": kind, "actor": actor, "span_id": span, "parent_id": parent,
                 "payload": {"path": blob_path(sha), "sha256": sha, "size_bytes": size,
                             "media_type": "application/json", "label": kind + ".json"}}
        event["event_hash"] = previous = digest(canonical(event))
        lines.update(canonical(event) + b"\n")
        known.add(sha)
    seal = dict(chain["seal"])
    claimed = seal.pop("root_sha256")
    blobs = seal["blobs"]
    seal["blobs"] = {blob_path(sha): {"sha256": sha, "size_bytes": size} for sha, size in blobs.items()}
    check(lines.hexdigest() == seal["events_sha256"], "event stream differs from the seal")
    check(previous == seal["last_event_hash"] and len(rows) == seal["event_count"], "event count or last hash")
    check(seal["run_id"] == chain["run_id"] == trace["run_id"], "run id")
    check(known <= set(blobs), "event refers to an unsealed blob")
    check(digest(canonical(seal)) == claimed == trace["root_sha256"], "seal root")
    if root is not None:
        check(claimed == root, "root differs from the one you supplied")
    counts = {"exact": 0, "redacted": 0, "shortened": 0, "hash_only": 0}
    sections = [trace["opening"], *trace["cycles"]]
    items = [i for s in sections for i in s["items"]] + [trace["opening"]["first_request"]] * ("first_request" in trace["opening"])
    for i in items:
        counts[i["status"]] += 1
        check(blobs.get(i["sha256"]) == i["size_bytes"], f"event {i['event']}: content not in the seal")
        check(1 <= i["event"] <= len(rows), "event number")
        if i["status"] == "exact":
            data = canonical(i["content"]) if "content" in i else i["text"].encode("utf-8")
            check(digest(data) == i["sha256"], f"event {i['event']}: content differs from its hash")
        if "content" in i:
            check(rows[i["event"] - 1][5] == i["sha256"], f"event {i['event']}: content belongs to another event")
    return {"verified": not errors, "errors": errors[:20], "run_id": chain["run_id"], "root_sha256": claimed,
            "compared_with_supplied_root": root is not None, "events": len(rows), "cycles": len(trace["cycles"]), "items": counts,
            "scope": "Unchanged records since sealing; not the truth of a claim, novelty, or provider identity."}


# ---------------------------------------------------------------- read
def _answer(cycle):
    """The last complete visible answer of the cycle, decoded."""
    found = {}
    for i in cycle["items"]:
        if i["role"] == "decision" and isinstance(i["content"].get("output"), dict):
            found = i["content"]["output"]
        if i["role"] == "model_answer":
            text = i["content"].get("raw_response_text", "")
            try:
                value = json.loads(text[text.index("{"):text.rindex("}") + 1])
            except ValueError:
                continue
            if isinstance(value, dict) and ("action_type" in value or "action" in value):
                found = value
    return found


def _line(text, limit=240):
    text = " ".join(str(text).split()).replace("|", "\\|")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _details(answer):
    d = answer.get("action_details") or answer.get("details") or {}
    return d if isinstance(d, dict) else {}


def timeline(trace_dir: Path) -> str:
    trace = json.loads((trace_dir / "trace.json").read_text(encoding="utf-8"))
    calls = [c for s in trace["cycles"] for c in s["model_calls"]]
    total = lambda key: sum(c[key] or 0 for c in calls)
    out = [f"# Timeline of `{trace['run_id']}`", "",
           f"Root: `{trace['root_sha256']}`", "",
           f"{len(trace['cycles'])} cycles, {len(calls)} model calls, {total('input_tokens'):,} input and {total('output_tokens'):,} output tokens. "
           "Generated from `trace.json`; text is shortened here and complete there.", "",
           "| Cycle | Action | What the model set out to do | What happened |", "|---:|---|---|---|"]
    for c in trace["cycles"]:
        a = _answer(c)
        d = _details(a)
        goal = d.get("hypothesis") or d.get("query") or d.get("tool_name") or a.get("content") or a.get("observation") or ""
        happened = []
        for i in c["items"]:
            if i["role"] == "host_verifier":
                v = i["content"]
                if v.get("accepted") or not v.get("valid"):
                    happened.append(("**accepted** " if v.get("accepted") else "**rejected** ") + str(v.get("statement") or v.get("target") or v.get("reason") or ""))
            elif i["role"] == "dead_end":
                happened.append("dead end: " + str(i["content"].get("family", "")))
            elif i["role"] in ("program_stdout", "program_stderr"):
                lines = [x for x in i["text"].splitlines() if x.strip()]
                happened.append(("output: " if i["role"].endswith("out") else "error output: ") + (lines[-1] if lines else ""))
            elif i["role"] == "tool_output":
                happened.append("tool: " + str(i["content"].get("output", "")))
            elif i["role"] == "literature_result":
                found = i["content"].get("output") or {}
                papers = next((v for k, v in found.items() if k in ("papers", "results") and isinstance(v, list)), [])
                happened.append(f"literature: {len(papers)} results")
            elif i["role"] in ("failure", "blocked_request"):
                v = i["content"] if isinstance(i["content"], dict) else {}
                happened.append(i["role"].replace("_", " ") + ": " + str(v.get("reason") or v.get("error") or v.get("tool_name") or ""))
            elif i["role"] == "mission_change":
                happened.append("the agent proposed a new mission")
            elif i["role"] == "session_finish":
                happened.append("session closed")
        out.append(f"| {c['cycle']} | {_line(a.get('action_type') or a.get('action') or 'no usable answer', 40)} | {_line(goal)} | {' · '.join(_line(x, 170) for x in happened[:5]) or '–'} |")
    return "\n".join(out) + "\n"


def show(trace_dir: Path, *, cycle: int | None, full: bool) -> str:
    if cycle is None:
        return timeline(trace_dir)
    trace = json.loads((trace_dir / "trace.json").read_text(encoding="utf-8"))
    chosen = [trace["opening"]] if cycle == 0 else [c for c in trace["cycles"] if c["cycle"] == cycle]
    if not chosen:
        raise SystemExit(f"no cycle {cycle}")
    limit = None if full else 4000
    out = []
    for c in chosen:
        out.append(f"CYCLE {c['cycle']}  events {c['events'][0]}-{c['events'][1]}  {c.get('started_utc', '')}")
        if cycle == 0:
            out += ["\n--- configuration", json.dumps(c.get("run"), ensure_ascii=False, indent=1)[:limit]]
            for m in c.get("first_request", {}).get("content", {}).get("input", {}).get("payload", {}).get("messages", []):
                out += [f"\n--- first request, role {m.get('role')}", str(m.get("content"))[:limit]]
        for m in c["model_calls"]:
            out.append("model call: " + ", ".join(f"{k}={v}" for k, v in m.items()))
        for i in c["items"]:
            out.append(f"\n--- {i['role']}  (event {i['event']}, {i['status']}, sha256 {i['sha256'][:16]}…)")
            if i["role"] == "model_answer":
                text = i["content"].get("raw_response_text", "")
                try:
                    value = json.loads(text[text.index("{"):text.rindex("}") + 1])
                    code = value.get("action_details", {}).pop("code", None) if isinstance(value.get("action_details"), dict) else None
                    out.append(json.dumps(value, ensure_ascii=False, indent=1)[:limit])
                    if code:
                        out += ["\n[code]", str(code)[:limit]]
                except (ValueError, AttributeError):
                    out.append(text[:limit])
            elif "text" in i:
                out.append(i["text"][:limit])
            elif "content" in i:
                out.append(json.dumps(i["content"], ensure_ascii=False, indent=1)[:limit])
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("export", help="write a public trace from a sealed run")
    p.add_argument("run_dir", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--root", required=True, help="root recorded outside the run, for example in the campaign manifest")
    p.add_argument("--thinking", default="", help="cycles whose returned reasoning text is also published, e.g. 12,13")
    p.add_argument("--identifiers", type=Path, help="local JSON list of private names to replace; do not publish it")
    p = sub.add_parser("verify", help="recompute the chain, the root and every exact item")
    p.add_argument("trace_dir", type=Path)
    p.add_argument("--root")
    p = sub.add_parser("show", help="print the timeline or one cycle (0 is the opening configuration and prompt)")
    p.add_argument("trace_dir", type=Path)
    p.add_argument("--cycle", type=int)
    p.add_argument("--full", action="store_true", help="do not shorten long content")
    args = parser.parse_args(argv)
    if args.command == "show":
        print(show(args.trace_dir, cycle=args.cycle, full=args.full))
        return 0
    if args.command == "export":
        names = json.loads(args.identifiers.read_text()) if args.identifiers else ()
        report = export(args.run_dir, args.out_dir, root=args.root, identifiers=names,
                        thinking={int(x) for x in args.thinking.split(",") if x})
    else:
        report = verify(args.trace_dir, root=args.root)
    print(json.dumps(report, indent=1))
    return 0 if report["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
