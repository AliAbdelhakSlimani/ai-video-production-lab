"""Logging, retries and running FFmpeg."""
import json
import logging
import logging.handlers
import shutil
import subprocess
import time

from .errors import LabError, TransientProviderError
from .store import now

log = logging.getLogger("videolab")


def setup_logging(root, verbose=False):
    folder = root / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    log.setLevel(logging.DEBUG)
    f = logging.handlers.RotatingFileHandler(
        folder / "lab.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    f.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(f)
    if verbose:
        log.addHandler(logging.StreamHandler())


def event(root, kind, **data):
    """Append one machine-readable line to logs/events.jsonl."""
    path = root / "logs" / "events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": now(), "event": kind, **data}, ensure_ascii=False) + "\n")
    log.info("%s %s", kind, data)


def retry(fn, attempts=3, base_delay_s=2.0, max_delay_s=30.0, sleep=time.sleep):
    """Retry only failures marked transient. Returns (result, attempts used)."""
    for n in range(1, attempts + 1):
        try:
            return fn(), n
        except TransientProviderError as e:
            log.warning("attempt %d of %d failed: %s", n, attempts, e)
            if n == attempts:
                raise
            sleep(min(max_delay_s, base_delay_s * 2 ** (n - 1)))


def run(cmd, cwd=None, timeout=1800):
    if not shutil.which(cmd[0]):
        raise LabError(f"{cmd[0]} is not installed or not on PATH. See docs/setup.md")
    log.debug("run %s", cmd)
    try:
        p = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise LabError(f"{cmd[0]} took longer than {timeout}s and was stopped") from None
    if p.returncode:
        log.error("%s failed: %s", cmd[0], p.stderr[-4000:])
        raise LabError(f"{cmd[0]} failed: {p.stderr.strip()[-600:]}")
    return p


def ffmpeg(*args, cwd=None):
    return run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n", *args], cwd=cwd)


def probe(path):
    out = run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams", str(path)])
    data = json.loads(out.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    return {
        "duration_s": float(data.get("format", {}).get("duration", 0) or 0),
        "width": video and video["width"],
        "height": video and video["height"],
        "has_video": video is not None,
        "has_audio": any(s["codec_type"] == "audio" for s in streams),
    }
