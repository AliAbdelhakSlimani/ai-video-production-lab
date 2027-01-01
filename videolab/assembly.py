"""Module H: builds the final video from approved clips only."""
import re

from . import approvals
from .errors import ApprovalError, LabError
from .project import project_config
from .runtime import event, ffmpeg, probe
from .store import lock, now, sha256, write_json


def assemble(ep, music=None, music_db=-20.0, approved_only=False):
    """approved_only makes a preview that skips shots that are not approved yet."""
    enc = project_config(ep.root)["encode"]
    with lock(ep.dir):
        every = ep.shots()
        shots = [s for s in every if s.get("in_final", True)]
        if not shots:
            raise LabError("This episode has no shots")
        pending = [s for s in shots if s["status"] != "APPROVED"]
        if pending and not approved_only:
            raise ApprovalError("Not assembled. Not approved yet: " + ", ".join(f"{s['id']} ({s['status']})" for s in pending))
        used = [s for s in shots if s["status"] == "APPROVED"]
        if not used:
            raise ApprovalError("Not assembled. No shot is approved.")
        clips = [(s, approvals.approved_clip(ep, s)) for s in used]

        kind = "preview" if pending else "final"
        taken = [int(m[1]) for p in ep.path("final").iterdir() if (m := re.match(kind + r"_v(\d+)\.", p.name))]
        name = f"{kind}_v{max(taken, default=0) + 1:03d}"
        out, tmp = ep.path("final", name + ".mp4"), ep.path("final", f"{name}.part.mp4")
        args = [x for _, c in clips for x in ("-i", str(c))]
        n = len(clips)
        chain = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][talk];"
        if music:
            if not probe(music)["has_audio"]:
                raise LabError(f"{music} has no audio")
            args += ["-stream_loop", "-1", "-i", str(music)]
            chain += f"[{n}:a]volume={music_db}dB[m];[talk][m]amix=inputs=2:duration=first:normalize=0[mix];"
        else:
            chain += "[talk]anull[mix];"
        chain += "[mix]alimiter=limit=0.95[a]"
        tmp.unlink(missing_ok=True)
        try:
            ffmpeg(*args, "-filter_complex", chain, "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
                   "-crf", str(enc["crf"]), "-preset", enc["preset"], "-pix_fmt", "yuv420p", "-c:a", "aac",
                   "-b:a", "192k", "-ar", str(enc["audio_rate"]), "-movflags", "+faststart", str(tmp))
            tmp.rename(out)
        finally:
            tmp.unlink(missing_ok=True)
        manifest = {"file": out.name, "kind": kind, "made_at": now(), "sha256": sha256(out), "check": probe(out),
                    "music": music and {"file": str(music), "sha256": sha256(music), "volume_db": music_db},
                    "left_out": [s["id"] for s in every if s not in shots],
                    "skipped": [s["id"] for s in pending],
                    "shots": [{"id": s["id"], "version": s["approved_version"], "sha256": sha256(c)} for s, c in clips]}
        write_json(ep.path("final", name + ".json"), manifest)
    event(ep.root, "assembled", episode=ep.id, file=out.name)
    return manifest
