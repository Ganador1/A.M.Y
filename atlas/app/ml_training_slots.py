"""FIFO cross-process CPU admission with kernel-released locks and deadlines."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import time


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _tickets(root):
    result = []
    for path in root.glob("ticket-*.wait"):
        try:
            row = json.loads(path.read_text())
            if not _pid_alive(int(row["pid"])):
                path.unlink(missing_ok=True)
                _event(root, "stale_ticket_removed", ticket=path.name)
                continue
            result.append(path)
        except (ValueError, KeyError, OSError):
            # Malformed queue state is retained and fails closed: deleting an
            # unknown live waiter's ticket could silently violate fairness.
            raise RuntimeError("Malformed training-slot ticket: " + path.name)
    return sorted(result, key=lambda path: path.name)


def _event(root, event, **fields):
    row = {"time_unix": time.time(), "event": event, "pid": os.getpid(),
           "lab": os.environ.get("AMY_ML_LAB_ROOT"), **fields}
    with (root / "events.jsonl").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.write(json.dumps(row) + "\n")
        stream.flush()


@contextmanager
def training_slot():
    directory = os.environ.get("AMY_ML_TRAINING_SLOT_ROOT")
    if not directory:
        yield
        return
    root = Path(directory)
    if not root.is_dir():
        raise RuntimeError("Operator training-slot directory is missing")
    count = int(os.environ.get("AMY_ML_TRAINING_SLOTS", "3"))
    if not 1 <= count <= 3:
        raise ValueError("This CPU campaign supports one to three simultaneous trainings")
    deadline = float(os.environ["AMY_ML_DEADLINE_UNIX"])
    started = time.time()
    sequence = time.time_ns()
    ticket = root / f"ticket-{sequence:020d}-{os.getpid():010d}.wait"
    fd = os.open(ticket, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({"pid": os.getpid(), "created_unix": started,
                   "lab": os.environ.get("AMY_ML_LAB_ROOT")}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    _event(root, "waiting", ticket=ticket.name)
    handle = None
    slot = None
    coordinator = (root / "queue.lock").open("a")
    try:
        while handle is None:
            if time.time() >= deadline - 120:
                raise TimeoutError("Absolute deadline leaves insufficient time to admit another training seed")
            fcntl.flock(coordinator, fcntl.LOCK_EX)
            try:
                queue = _tickets(root)
                if queue and queue[0] == ticket:
                    for index in range(count):
                        candidate = (root / f"slot-{index}.lock").open("a")
                        try:
                            fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            candidate.close()
                            continue
                        handle, slot = candidate, index
                        ticket.unlink()
                        break
            finally:
                fcntl.flock(coordinator, fcntl.LOCK_UN)
            if handle is None:
                time.sleep(0.25)
        _event(root, "acquired", slot=slot, ticket=ticket.name,
               wait_seconds=time.time()-started)
        yield
    finally:
        ticket.unlink(missing_ok=True)
        coordinator.close()
        if handle is not None:
            _event(root, "released", slot=slot)
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()
