#!/usr/bin/env python3
"""Resume an interrupted CA follow-up campaign in place.

Each cell restarts in its own folder, so A.M.Y restores its memory, goals, receipts and workspace. Nothing of the first
leg is overwritten: new config, log, run-state and evidence run. Only the budget (cycles, hours) changes in the config.
"""
import argparse, asyncio, json, os, signal, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parent))
import launch_ca_followup_pass as L

now = lambda: datetime.now(timezone.utc).isoformat()


def prepare(cdir, plan, leg, cycles, wall):
    out = {}
    for info in plan["cells"]:
        src = Path(info["config_path"])
        assert L._sha(src.read_bytes()) == info["config_sha256"], f"config changed: {src}"
        cfg = yaml.safe_load(src.read_text())
        hb = cfg["heartbeat"]
        old = (f"{plan['max_cycles']} cycles and about {round(plan['wall_timeout_seconds'] / 3600, 1)} h",
               f"around cycle {plan['max_cycles'] - 3} ")
        new = (f"{cycles} cycles and about {round(wall / 3600, 1)} h", f"around cycle {cycles - 3} ")
        for a, b in zip(old, new):
            assert hb["operating_contract"].count(a) == 1, a
            hb["operating_contract"] = hb["operating_contract"].replace(a, b)
        hb["max_cycles"] = cycles
        data = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode()
        dst = src.with_name(f"config.{leg}.yaml")
        dst.write_bytes(data)
        out[info["cell"]] = {"config_path": str(dst), "config_sha256": L._sha(data)}
    return out


async def run(cdir, leg, cycles, wall, grace, stagger):
    plan = json.loads((cdir / "campaign_plan.json").read_text())
    state_path = cdir / f"campaign_run.{leg}.json"
    if state_path.exists():
        raise SystemExit(f"{leg} already started")
    src = L.source_manifest()
    if src["tree_sha256"] != plan["source_tree_sha256_at_launch"]:
        raise SystemExit("source tree differs from the first leg")
    cfgs = prepare(cdir, plan, leg, cycles, wall)
    env = dict(os.environ)
    env.update({"PYTHONPATH": str(L.ROOT), "AMY_MAX_CONCURRENT_LLM_CALLS": "1", "PYTHONUNBUFFERED": "1"})
    env.update({k: "1" for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
                                 "NUMEXPR_NUM_THREADS", "AMY_USE_LLM_ENHANCER", "AMY_USE_LLM_JUDGE", "AMY_USE_EVOLUTION",
                                 "AMY_USE_LLM_METAREVIEW", "AMY_PUBLICATION_LITERATURE_AUDIT")})
    env.update({k: L.MODEL_NAME for k in ("AMY_ENHANCER_MODEL", "AMY_RANKING_MODEL", "AMY_EVOLUTION_MODEL")})
    state = {"schema": L.SCHEMA + ".resume", "leg": leg, "started_utc": now(), "max_cycles": cycles,
             "wall_timeout_seconds": wall, "status": "running", "cells": {}}

    def save():
        tmp = state_path.with_suffix(".tmp"); tmp.write_text(json.dumps(state, indent=2) + "\n"); os.replace(tmp, state_path)

    def event(e):
        with (cdir / "campaign_manifest.jsonl").open("a") as fh:
            fh.write(json.dumps({"leg": leg, "utc": now(), **e}, sort_keys=True) + "\n")

    stop = asyncio.Event()
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        asyncio.get_running_loop().add_signal_handler(s, stop.set)
    event({"event": "resume", "source_tree_sha256": src["tree_sha256"], "max_cycles": cycles, "wall_timeout_seconds": wall,
           "launcher_sha256": L._sha(Path(__file__).read_bytes()), "configs": cfgs})
    procs, waiters = {}, []

    async def wait_one(cell, d, p):
        rc = await p.wait(); r = state["cells"][cell]
        r.update(exit_code=rc, stopped_by=r["stopped_by"] or "self", finished_utc=now()); save()
        event({"event": "cell_exit", "cell": cell, "exit_code": rc, "stopped_by": r["stopped_by"], **L._seal_root(d)})
        print(now(), cell, "exit", rc, r["stopped_by"], flush=True)

    for i, info in enumerate(plan["cells"]):
        if i:
            await asyncio.sleep(stagger)
        if stop.is_set():
            break
        d, cell = Path(info["cell_dir"]), info["cell"]
        with (d / f"amy_stdout.{leg}.log").open("wb") as fh:
            p = await asyncio.create_subprocess_exec(str(L.VENV_PYTHON), "-B", str(L.AMY_ENTRY), "--config", cfgs[cell]["config_path"],
                                                     cwd=str(d), env=env, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
        procs[cell] = p
        state["cells"][cell] = {"pid": p.pid, "exit_code": None, "stopped_by": None, "started_utc": now()}
        save(); waiters.append(asyncio.create_task(wait_one(cell, d, p)))
    stopper = asyncio.create_task(stop.wait())
    await asyncio.wait([asyncio.gather(*waiters), stopper], timeout=wall, return_when=asyncio.FIRST_COMPLETED)
    live = [c for c, p in procs.items() if p.returncode is None]
    if live:
        why = "launcher_signal" if stop.is_set() else "wall_timeout"
        for c in live:
            state["cells"][c]["stopped_by"] = why + "_sigterm"; procs[c].send_signal(signal.SIGTERM)
        save()
        await asyncio.wait(waiters, timeout=grace)
        for c, p in procs.items():
            if p.returncode is None:
                state["cells"][c]["stopped_by"] = why + "_sigkill"; p.kill()
        await asyncio.wait(waiters)
    stopper.cancel()
    for info in plan["cells"]:
        for jd in (Path(info["workspace"]) / "jobs").glob("*"):
            if jd.is_dir() and not (jd / "exit_code").exists():
                (jd / "cancel").write_text("campaign finished")
    same = L.source_manifest()["tree_sha256"] == src["tree_sha256"]
    state.update(status="completed", finished_utc=now(), source_unchanged_during_run=same); save()
    event({"event": "finish", "source_unchanged_during_run": same})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--campaign-dir", type=Path, required=True); ap.add_argument("--leg", default="resume1")
    ap.add_argument("--max-cycles", type=int, default=150); ap.add_argument("--wall-timeout", type=int, default=57600)
    ap.add_argument("--grace-seconds", type=int, default=960); ap.add_argument("--stagger-seconds", type=int, default=30)
    a = ap.parse_args()
    asyncio.run(run(a.campaign_dir.resolve(), a.leg, a.max_cycles, a.wall_timeout, a.grace_seconds, a.stagger_seconds))
