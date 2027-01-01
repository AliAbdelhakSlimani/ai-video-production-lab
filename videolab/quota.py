"""Daily limit protection for free services. One ledger per account.

A run is reserved before it is submitted. It counts in full unless we know that
it never reached the service, or that the service refused it before using a GPU.
The ledger only ever makes us stop earlier than the service would. It holds no
account names or keys, so it can be committed.
"""
import contextlib
import datetime as dt
import time
import uuid

from .errors import LabError, QuotaExceeded
from .store import lock, read_json, write_json

COUNTED = {"RESERVED", "ACCEPTED", "DONE", "FAILED", "UNKNOWN"}
NOT_COUNTED = {"RELEASED", "REFUSED"}


def utcnow():
    return dt.datetime.now(dt.timezone.utc)


class Ledger:
    def __init__(self, root, name, clock=utcnow):
        self.name, self.clock = name, clock
        self.folder = root / "quota"
        self.path = self.folder / f"{name}.json"
        limits = read_json(root / "config" / "quotas.json").get(name)
        if not limits:
            raise LabError(f"config/quotas.json has no limits for {name}")
        self.limits = limits
        self.window = dt.timedelta(hours=limits["window_hours"])

    @contextlib.contextmanager
    def _locked(self):
        """Waits for a short turn, so that the result of a finished run is not lost."""
        self.folder.mkdir(parents=True, exist_ok=True)
        for left in range(100, -1, -1):
            turn = lock(self.folder)
            try:
                turn.__enter__()
                break
            except LabError:
                if not left:
                    raise
                time.sleep(0.1)
        try:
            yield
        finally:
            turn.__exit__(None, None, None)

    def _read(self):
        return read_json(self.path) if self.path.exists() else {"blocked_until": None, "runs": []}

    def _window(self, data):
        """Runs of the current window and when it ends. It starts at the first counted run."""
        runs, end = [], None
        for r in data["runs"]:
            if r["state"] not in COUNTED:
                continue
            at = dt.datetime.fromisoformat(r["at"])
            if end is None or at >= end:
                # The end of the first run is later than its real first GPU use, so this errs towards waiting.
                runs, end = [], dt.datetime.fromisoformat(r.get("settled_at") or r["at"]) + self.window
            runs.append(r)
        if end and self.clock() >= end:
            return [], None
        return runs, end

    def report(self, data=None):
        data = data or self._read()
        runs, end = self._window(data)
        used = sum(r["counted_s"] for r in runs)
        total, most = self.limits["official"]["gpu_seconds"], self.limits["unverified"]["runs"]
        blocked = data["blocked_until"]
        if blocked and dt.datetime.fromisoformat(blocked) <= self.clock():
            blocked = None
        return {
            "service": self.name,
            "official_gpu_seconds": {"limit": total, "used": used, "left": max(0, total - used)},
            "unverified_runs": {"limit": most, "used": len(runs), "left": max(0, most - len(runs))},
            "window_resets_at": end and end.isoformat(timespec="seconds"),
            "blocked_by_service_until": blocked,
            "assumption": self.limits.get("assumption"),
        }

    def check(self, seconds):
        self._check(self._read(), seconds)

    def _check(self, data, seconds):
        r = self.report(data)
        when = f" Resets at {r['window_resets_at']}." if r["window_resets_at"] else ""
        if r["blocked_by_service_until"]:
            raise QuotaExceeded(f"{self.name} said the quota is used up. Not before {r['blocked_by_service_until']}.")
        gpu, runs = r["official_gpu_seconds"], r["unverified_runs"]
        if seconds > gpu["left"]:
            raise QuotaExceeded(f"Not submitted: this run needs {seconds} GPU seconds and {gpu['left']} of the official "
                                f"{gpu['limit']} are left.{when}")
        if runs["left"] < 1:
            raise QuotaExceeded(f"Not submitted: {runs['used']} runs used. The limit of {runs['limit']} runs is unverified, "
                                f"but it is respected.{when}")

    def reserve(self, seconds, **about):
        """Check and record in one locked step. Returns the run's id."""
        with self._locked():
            data = self._read()
            self._check(data, seconds)
            run = {"id": uuid.uuid4().hex[:12], "at": self.clock().isoformat(), "state": "RESERVED",
                   "reserved_s": seconds, "counted_s": seconds, **about}
            data["runs"].append(run)
            write_json(self.path, data)
        return run["id"]

    def settle(self, run_id, state, blocked_until=None, **facts):
        if state not in COUNTED | NOT_COUNTED:
            raise LabError(f"Unknown run state {state}")
        with self._locked():
            data = self._read()
            run = next((r for r in data["runs"] if r["id"] == run_id), None)
            if run is None:
                raise LabError(f"No run {run_id} in {self.path}")
            run.update(facts, state=state)
            if state != "ACCEPTED":
                run["settled_at"] = self.clock().isoformat()
            if state in NOT_COUNTED:
                run["counted_s"] = 0
            if blocked_until:
                data["blocked_until"] = blocked_until.isoformat(timespec="seconds")
            write_json(self.path, data)
        return run

    def window_end(self):
        return self._window(self._read())[1]
