"""Module B: concept and script. Every save is a new version; old versions stay."""
import re

from .errors import LabError
from .store import now, read_json, write_json


def _save(ep, folder, content):
    used = [int(m[1]) for p in ep.path(folder).glob("v*.json") if (m := re.match(r"v(\d+)$", p.stem))]
    version = max(used, default=0) + 1
    write_json(ep.path(folder, f"v{version:03d}.json"), {"version": version, "saved_at": now(), **content})
    return version


def latest(ep, folder):
    files = sorted(ep.path(folder).glob("v*.json"))
    return read_json(files[-1]) if files else None


def save_concept(ep, concept):
    if not isinstance(concept, dict) or not str(concept.get("logline", "")).strip():
        raise LabError("A concept needs a logline")
    return _save(ep, "concept", concept)


def save_script(ep, script):
    """script = {"scenes": [{"id", "environment"?, "beats": [{"action", ...}]}]}"""
    scenes = script.get("scenes") if isinstance(script, dict) else None
    if not scenes:
        raise LabError("A script needs at least one scene")
    seen = set()
    for s in scenes:
        if not s.get("id") or s["id"] in seen:
            raise LabError("Every scene needs its own id")
        seen.add(s["id"])
        if not s.get("beats") or not all(b.get("action") for b in s["beats"]):
            raise LabError(f"Scene {s['id']} needs beats, each with an action")
    return _save(ep, "script", script)
