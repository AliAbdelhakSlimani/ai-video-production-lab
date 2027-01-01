"""Module I: the approval gate. This is the only module that writes APPROVED or REJECTED.

An approval is tied to one version and to the SHA-256 of its file, so swapping
the file after approval makes it unusable.
"""
from .errors import ApprovalError
from .runtime import event, probe
from .store import STILLS, lock, now, read_json, sha256, write_json


def _records_path(ep, shot_id):
    return ep.path("approvals", shot_id + ".json")


def records(ep, shot_id):
    p = _records_path(ep, shot_id)
    return read_json(p)["decisions"] if p.exists() else []


def waiting(ep):
    return [s for s in ep.references() + ep.shots() if s["status"] in ("GENERATED", "REVIEW_REQUIRED")]


def decide(ep, shot_id, version, decision, user, words, reason=""):
    """Record the user's own decision about one version of one shot or reference image."""
    if decision not in ("APPROVED", "REJECTED"):
        raise ApprovalError("The decision must be APPROVED or REJECTED")
    if not user.strip() or not words.strip():
        raise ApprovalError("Record who decided and their exact words. Nobody can decide for the user.")
    with lock(ep.dir):
        shot = ep.item(shot_id)
        allowed = ("REVIEW_REQUIRED",) if decision == "APPROVED" else ("REVIEW_REQUIRED", "APPROVED")
        if shot["status"] not in allowed:
            raise ApprovalError(f"{shot_id} is {shot['status']}, so it cannot become {decision}")
        if version != shot["current_version"]:
            raise ApprovalError(f"{shot_id} v{version} is not the version under review (v{shot['current_version']})")
        meta = read_json(ep.version_dir(shot_id, version) / "metadata.json")
        clip = ep.version_dir(shot_id, version) / meta["file"]
        if decision == "APPROVED" and (not clip.is_file() or sha256(clip) != meta["sha256"]):
            raise ApprovalError(f"{shot_id} v{version}: the file is missing or changed since it was generated")
        raw = ep.version_dir(shot_id, version) / meta["raw_file"]
        if decision == "APPROVED" and meta.get("raw_sha256") and (not raw.is_file() or sha256(raw) != meta["raw_sha256"]):
            raise ApprovalError(f"{shot_id} v{version}: the original is missing or changed since it was generated")
        record = {"at": now(), "version": version, "decision": decision, "sha256": meta["sha256"],
                  "raw_sha256": meta.get("raw_sha256"),
                  "by": user, "words": words, "reason": reason}
        # The record goes first: a crash here leaves the shot unapproved, never approved without proof.
        write_json(_records_path(ep, shot_id), {"shot": shot_id, "decisions": records(ep, shot_id) + [record]})
        shot["status"] = decision
        shot["approved_version"] = version if decision == "APPROVED" else None
        shot["history"].append({"at": record["at"], "event": decision.lower(), "status": decision, "version": version})
        ep.save_item(shot)
    event(ep.root, "decision", episode=ep.id, shot=shot_id, version=version, decision=decision)
    return shot


def approved_clip(ep, shot):
    """The approved file, or an error. Assembly and reference images come only from here."""
    return _approved(ep, shot)[0]


def approved_still(ep, shot):
    """The original picture behind an approved still shot, unchanged since approval."""
    _, record, meta = _approved(ep, shot)
    sid, version = shot["id"], shot["approved_version"]
    raw = ep.version_dir(sid, version) / meta["raw_file"]
    if raw.suffix.lower() not in STILLS:
        raise ApprovalError(f"{sid} v{version} is a video, not a still, so a clip cannot start from it")
    if not record.get("raw_sha256"):
        raise ApprovalError(f"{sid} v{version} was approved before originals were recorded. Generate it again.")
    if not raw.is_file() or sha256(raw) != record["raw_sha256"]:
        raise ApprovalError(f"{sid} v{version}: the original still is missing or is not the one that was approved")
    return raw


def _approved(ep, shot):
    sid, version = shot["id"], shot.get("approved_version")
    if shot["status"] != "APPROVED" or not version:
        raise ApprovalError(f"{sid} is {shot['status']}, not APPROVED")
    last = next((r for r in reversed(records(ep, sid)) if r["version"] == version), None)
    if not last or last["decision"] != "APPROVED":
        raise ApprovalError(f"{sid} says APPROVED but has no matching approval record")
    meta = read_json(ep.version_dir(sid, version) / "metadata.json")
    clip = ep.version_dir(sid, version) / meta["file"]
    if not clip.is_file():
        raise ApprovalError(f"{sid} v{version}: the approved file is missing. Restore it from your media backup.")
    if sha256(clip) != last["sha256"]:
        raise ApprovalError(f"{sid} v{version}: the file is not the one that was approved")
    return clip, last, meta


def technical_check(clip, expected_s, config):
    """Warnings to help the reviewer. They never approve or reject anything."""
    import re

    from .runtime import run
    info, warnings = probe(clip), []
    if abs(info["duration_s"] - expected_s) > config["duration_tolerance_s"]:
        warnings.append(f"Length is {info['duration_s']:.2f}s, planned {expected_s:.2f}s")
    out = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(clip), "-vf", "blackdetect=d=0.1", "-an", "-f", "null", "-"]).stderr
    black = sum(float(x) for x in re.findall(r"black_duration:([\d.]+)", out))
    if info["duration_s"] and black / info["duration_s"] > config["max_black_ratio"]:
        warnings.append(f"{black:.1f}s of the shot is black")
    return {**info, "warnings": warnings}
