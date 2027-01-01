"""Modules C and D: characters with voices, and environments.

Reusable entries live in assets/. An episode works on its own copy, so a later
change to the library does not silently change an episode in progress.
"""
from pathlib import Path

from . import privacy
from .errors import LabError
from .store import check_slug, read_json, validate, write_json

FOLDER = {"character": "characters", "environment": "environments"}


def _check_refs(root, data):
    known = None
    for ref in data.get("reference_images", []):
        p = (Path(root) / ref).resolve()
        if not p.is_relative_to(Path(root).resolve()):
            raise LabError(f"Reference image {ref} must be inside the project")
        if not p.is_file():
            raise LabError(f"Reference image not found: {ref}")
        known = privacy.known_media(root) if known is None else known
        privacy.refuse_unapproved(p, known)


def add(root, kind, data, episode=None, replace=False):
    data = validate(kind, {"schema_version": 1, **data})
    _check_refs(root, data)
    base = episode.dir if episode else Path(root) / "assets"
    path = base / FOLDER[kind] / f"{data['id']}.json"
    if path.exists() and not replace:
        raise LabError(f"{kind} {data['id']} already exists")
    write_json(path, data)
    return data


def use(ep, kind, item_id):
    """Copy a library entry into an episode."""
    src = ep.root / "assets" / FOLDER[kind] / f"{check_slug(item_id)}.json"
    return add(ep.root, kind, read_json(src), episode=ep)


def load(ep, kind, item_id):
    p = ep.path(FOLDER[kind], check_slug(item_id) + ".json")
    if not p.is_file():
        raise LabError(f"{kind} {item_id} is not in episode {ep.id}")
    data = validate(kind, read_json(p))
    _check_refs(ep.root, data)
    return data
