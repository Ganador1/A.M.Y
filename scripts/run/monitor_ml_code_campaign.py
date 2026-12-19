"""Adopt read-only custody of the running code pilot after supervisor handoff."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time


def utc(): return datetime.now(timezone.utc).isoformat()
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path, value):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def table():
    raw = subprocess.run(["/bin/ps", "-axo", "pid=,pgid=,lstart=,command="],
                         text=True, capture_output=True, check=True).stdout
    rows = {}
    pattern = re.compile(r"^\s*(\d+)\s+(\d+)\s+(\S+\s+\S+\s+\d+\s+\d+:\d+:\d+\s+\d+)\s+(.*)$")
    for line in raw.splitlines():
        match = pattern.match(line)
        if match:
            pid, pgid, started, command = match.groups()
            rows[int(pid)] = {"pid": int(pid), "pgid": int(pgid), "started": " ".join(started.split()), "command": command}
    return rows


def authorized(row, launch):
    if not row or row["pid"] != launch["pid"] or row["pgid"] != launch["pgid"]:
        return False
    old = launch.get("identity") or ""
    # The venv launcher legitimately resolves to the framework Python path.
    old_start = " ".join(old.split()[2:7]) if old else ""
    return (row["started"] == old_start and
            str(launch["run"]) in row["command"] and
            "run_ml_code_architecture_study.py execute" in row["command"])


def main(base):
    base = Path(base).resolve()
    original = json.loads((base / "operator-receipt.json").read_text())
    receipt_path = base / "monitor-receipt.json"
    if receipt_path.exists(): raise FileExistsError("monitor is never restarted")
    receipt = {"schema": "amy.ml_code_campaign_monitor.v1", "started_utc": utc(),
               "monitor_sha256": sha(__file__), "adopted_launches": original["launches"],
               "deadline_unix": original["deadline_unix"], "force_stop_unix": original["force_stop_unix"],
               "supersedes_only_operational_identity_checks": True,
               "original_supervisor_errors_preserved": original.get("errors", []), "signals": [], "errors": []}
    current = table()
    for launch in receipt["adopted_launches"]:
        if not authorized(current.get(launch["pid"]), launch):
            raise RuntimeError("cannot adopt verified launch identity: " + launch["arm"])
    write(receipt_path, receipt)
    caffeinate = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())], start_new_session=True)
    try:
        while True:
            current = table(); active = False; now = time.time()
            for launch in receipt["adopted_launches"]:
                leader = current.get(launch["pid"])
                members = [row for row in current.values() if row["pgid"] == launch["pgid"]]
                launch["live_group_members"] = members
                if leader is None and not members:
                    launch["finished"] = True
                    continue
                active = True
                if now >= receipt["deadline_unix"] and not launch.get("term_sent"):
                    fresh = table().get(launch["pid"])
                    if authorized(fresh, launch):
                        os.killpg(launch["pgid"], signal.SIGTERM); launch["term_sent"] = True
                        receipt["signals"].append({"at": utc(), "arm": launch["arm"], "signal": "SIGTERM", "identity": fresh})
                    else:
                        receipt["errors"].append({"at": utc(), "arm": launch["arm"], "error": "identity_refused_at_deadline"})
                if now >= receipt["force_stop_unix"] and not launch.get("kill_sent"):
                    fresh = table().get(launch["pid"])
                    if authorized(fresh, launch):
                        os.killpg(launch["pgid"], signal.SIGKILL); launch["kill_sent"] = True
                        receipt["signals"].append({"at": utc(), "arm": launch["arm"], "signal": "SIGKILL", "identity": fresh})
            write(receipt_path, receipt)
            write(base / "status.json", {**receipt, "phase": "running" if active else "campaign_finished", "checked_utc": utc()})
            if not active: break
            time.sleep(10)
    finally:
        if caffeinate.poll() is None: caffeinate.terminate()
        receipt["finished_utc"] = utc(); write(receipt_path, receipt)
    return int(bool(receipt["errors"]))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
