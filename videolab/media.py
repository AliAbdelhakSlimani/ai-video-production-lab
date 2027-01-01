"""Copies media that Git ignores to or from a backup folder. Never overwrites or deletes."""
import shutil
from pathlib import Path

from .errors import LabError
from .store import sha256

MEDIA = {".mp4", ".mov", ".mkv", ".webm", ".wav", ".mp3", ".flac", ".png", ".jpg", ".jpeg", ".webp"}
AREAS = ("episodes", "assets")


def copy_media(src_root, dst_root):
    src_root, dst_root = Path(src_root).resolve(), Path(dst_root).resolve()
    if src_root == dst_root:
        raise LabError("The backup folder must be a different folder")
    copied, same, conflicts = [], [], []
    for area in AREAS:
        for src in sorted((src_root / area).rglob("*")):
            rel = src.relative_to(src_root)
            if not src.is_file() or src.suffix.lower() not in MEDIA or any(p.startswith(".staging-") for p in rel.parts):
                continue
            dst = dst_root / rel
            if dst.exists():
                (same if sha256(dst) == sha256(src) else conflicts).append(str(rel))
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".tmp")
            shutil.copyfile(src, tmp)
            if sha256(tmp) != sha256(src):
                raise LabError(f"Copy of {rel} does not match the original")
            tmp.rename(dst)
            copied.append(str(rel))
    return {"copied": copied, "already_there": same, "conflicts": conflicts}
