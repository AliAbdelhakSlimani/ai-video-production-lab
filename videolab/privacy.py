"""Decides which images may leave this project for an outside service.

Only approved images that the system generated itself may go. Anything that came
from the user, or was made from such a file, needs the user's permission first.
"""
from pathlib import Path

from .errors import ApprovalError, LabError, ProviderBlocked
from .store import now, read_json, sha256, write_json


def known_media(root):
    """SHA-256 of every generated original, with what we know about it."""
    found = {}
    for p in (Path(root) / "episodes").glob("*/generated/*/v[0-9][0-9][0-9]/metadata.json"):
        meta = read_json(p)
        item, version = p.parent.parent.name, int(p.parent.name[1:])
        records = p.parents[3] / "approvals" / f"{item}.json"
        last = next((d for d in reversed(read_json(records)["decisions"] if records.exists() else [])
                     if d["version"] == version), None)
        approved = bool(last) and last["decision"] == "APPROVED"
        for key in ("raw_sha256", "sha256"):
            if meta.get(key):
                old = found.get(meta[key])
                found[meta[key]] = {
                    "item": item, "version": version, "approved": approved or bool(old and old["approved"]),
                    # Missing means an older version, so assume the cautious answer.
                    "user_media": meta.get("contains_user_media", True) or bool(old and old["user_media"])}
    return found


def refuse_unapproved(path, known):
    """Stops a generated picture from slipping in as if the user had supplied it."""
    k = known.get(sha256(path))
    if k and not k["approved"]:
        raise ApprovalError(f"{Path(path).name} is {k['item']} v{k['version']}, which the user has not approved")


def has_user_media(path, known):
    k = known.get(sha256(path))
    return k is None or k["user_media"]


def _allowed(root):
    p = Path(root) / "config" / "shareable_images.json"
    return read_json(p)["images"] if p.exists() else []


def allow_upload(root, path, user, words):
    """Record the user's own permission to send one exact file to outside services."""
    if not Path(path).is_file():
        raise LabError(f"No such file: {path}")
    if not user.strip() or not words.strip():
        raise ApprovalError("Record who allowed it and their exact words")
    entry = {"sha256": sha256(path), "at": now(), "by": user, "words": words}
    write_json(Path(root) / "config" / "shareable_images.json", {"images": _allowed(root) + [entry]})
    return entry


def clear_for_upload(root, files, provider):
    """Return the hashes that may be sent, or raise before anything is sent."""
    known, allowed = known_media(root), {a["sha256"] for a in _allowed(root)}
    cleared = []
    for f in files:
        h = sha256(f)
        k = known.get(h)
        if k and not k["approved"]:
            raise ApprovalError(f"{k['item']} v{k['version']} is not approved, so it cannot be sent to {provider}")
        if h not in allowed and (k is None or k["user_media"]):
            raise ProviderBlocked(
                f"{Path(f).name} came from the user, or was made from a file that did. It is not sent to {provider} "
                "unless the user allows it. Never send private photos of people.")
        cleared.append(h)
    return cleared
