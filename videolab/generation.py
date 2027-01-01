"""Module F: runs one provider for one shot and always stops at REVIEW_REQUIRED."""
import os
import random
import shutil
import stat
import uuid

from providers import registry
from providers.base import VideoRequest

from . import approvals, audio, storyboard
from .errors import ApprovalError, LabError
from .project import project_config
from .runtime import event, ffmpeg, log, probe, retry
from .store import lock, now, read_json, sha256, write_json

STILLS = {".png", ".jpg", ".jpeg", ".webp"}


def generate(ep, shot_id, provider_name=None, source=None, source_note=None, keep_video_from=None):
    """Create the next version of a shot. Older versions are never touched."""
    config = project_config(ep.root)
    with lock(ep.dir):
        shot = ep.shot(shot_id)
        _check_turn(ep, shot)
        name = provider_name or shot.get("provider") or ep.data.get("providers", {}).get("video") \
            or registry.load_config(ep.root)["defaults"]["video"]
        provider = None if keep_video_from else registry.get(ep.root, name, "video")
        if keep_video_from and keep_video_from not in shot["versions"]:
            raise LabError(f"{shot_id} has no version {keep_video_from}")

        shot_media = ep.path("generated", shot_id)
        shot_media.mkdir(exist_ok=True)
        on_disk = [int(p.name[1:]) for p in shot_media.glob("v[0-9][0-9][0-9]")]
        version = max([0, *shot["versions"], *on_disk]) + 1
        built = storyboard.build_prompt(ep, shot)
        seed = shot.get("seed") if shot.get("seed") is not None else random.randrange(2**31)
        f = ep.data["format"]
        request = VideoRequest(
            shot_id=shot_id, version=version, prompt=built["prompt"],
            negative_prompt=built["negative_prompt"], duration_s=shot["duration_s"],
            width=f["width"], height=f["height"], fps=f["fps"], seed=seed,
            reference_images=[str(ep.root / r) for r in built["reference_images"]],
            source=source, source_note=source_note)
        staging = shot_media / f".staging-{uuid.uuid4().hex[:8]}"
        staging.mkdir()
        started = now()
        try:
            if keep_video_from:
                raw, details, attempts = _reuse(ep, shot_id, keep_video_from, staging)
                name = details.pop("provider")
            else:
                result, attempts = retry(lambda: provider.generate(request, staging), **config["retry"])
                raw, details = result.path, result.metadata
                if not raw.is_file() or raw.parent != staging:
                    raise LabError(f"{name} did not leave a file where it should")
            voice_dir = staging / "voice"
            voice_dir.mkdir()
            wav, lines = audio.make_dialogue(ep, shot, voice_dir, config["retry"])
            clip = staging / "clip.mp4"
            _finish(raw, wav, clip, request, config["encode"])
            check = approvals.technical_check(clip, shot["duration_s"], config["qc"])
            ffmpeg("-i", str(clip), "-vf",
                   f"fps=6/{max(check['duration_s'], 0.1):.3f},scale=480:-2,tile=3x2",
                   "-frames:v", "1", str(staging / "contact.jpg"))
            meta = {"shot": shot_id, "version": version, "file": "clip.mp4", "sha256": sha256(clip),
                    "raw_file": raw.name, "provider": name, "provider_details": details, "attempts": attempts,
                    "started_at": started, "finished_at": now(), "seed": seed,
                    "prompt": request.prompt, "negative_prompt": request.negative_prompt,
                    "reference_images": [{"path": r, "sha256": sha256(ep.root / r)} for r in built["reference_images"]],
                    "duration_s": shot["duration_s"], "format": f, "dialogue": lines, "check": check}
            write_json(staging / "metadata.json", meta)
            final_dir = ep.version_dir(shot_id, version)
            os.rename(staging, final_dir)  # fails if it exists, so nothing is overwritten
        except Exception as e:
            shutil.rmtree(staging, ignore_errors=True)  # our own unfinished files only
            shot["history"].append({"at": now(), "event": "generation_failed", "provider": name, "error": str(e)[:500]})
            ep.save_shot(shot)
            event(ep.root, "generation_failed", episode=ep.id, shot=shot_id, provider=name, error=str(e)[:500])
            raise
        for p in final_dir.iterdir():
            if p.is_file():
                p.chmod(stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
        write_json(ep.path("prompts", f"{shot_id}_v{version:03d}.json"),
                   {"shot": shot_id, "version": version, **built, "seed": seed})
        shot["versions"].append(version)
        shot["current_version"] = version
        _move(ep, shot, "GENERATED")
        _move(ep, shot, "REVIEW_REQUIRED")
    event(ep.root, "generated", episode=ep.id, shot=shot_id, version=version, provider=name)
    return meta


def _move(ep, shot, status):
    shot["status"] = status
    shot["history"].append({"at": now(), "event": status.lower(), "status": status, "version": shot["current_version"]})
    ep.save_shot(shot)


def _check_turn(ep, shot):
    if shot["status"] == "GENERATED":  # a crash landed between two saves
        _move(ep, shot, "REVIEW_REQUIRED")
    if shot["status"] == "APPROVED":
        raise ApprovalError(f"{shot['id']} is APPROVED. The user must reject it before it can be regenerated.")
    if shot["status"] == "REVIEW_REQUIRED":
        raise ApprovalError(f"{shot['id']} v{shot['current_version']} is waiting for the user's decision")
    others = [s["id"] for s in approvals.waiting(ep) if s["id"] != shot["id"]]
    if others:
        raise ApprovalError(f"Waiting for the user's decision on {', '.join(others)} before another shot")


def _reuse(ep, shot_id, version, staging):
    """Same picture, new voice: avoids paying the generation time again."""
    folder = ep.version_dir(shot_id, version)
    meta = read_json(folder / "metadata.json")
    src = folder / meta["raw_file"]
    if not src.is_file():
        raise LabError(f"The original video of v{version} is missing")
    dst = staging / src.name
    shutil.copyfile(src, dst)
    return dst, {**meta["provider_details"], "provider": meta["provider"], "video_from_version": version}, 1


def _finish(raw, wav, clip, r, enc):
    """Bring any result to the episode's size and frame rate, and add the dialogue."""
    size = f"{r.width}:{r.height}"
    fit = f"scale={size}:force_original_aspect_ratio=decrease,pad={size}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    still = raw.suffix.lower() in STILLS
    info = {"has_video": True, "has_audio": False, "duration_s": r.duration_s} if still else probe(raw)
    if not info["has_video"]:
        raise LabError("The provider returned a file with no video in it")
    length = info["duration_s"] or r.duration_s
    speech_s = probe(wav)["duration_s"] if wav else 0
    if speech_s > length + 0.05:
        raise LabError(f"The dialogue lasts {speech_s:.1f}s but the shot is {length:.1f}s. Shorten it or lengthen the shot.")
    if still:  # slow push-in, so a still can serve as a shot
        frames = round(length * r.fps)
        args = ["-i", str(raw)]
        vf = (f"{fit},scale={r.width * 2}:-2,zoompan=z='1+0.08*on/{frames}':x='iw/2-iw/zoom/2':"
              f"y='ih/2-ih/zoom/2':d={frames}:s={r.width}x{r.height}:fps={r.fps}")
    else:
        args, vf = ["-i", str(raw)], f"{fit},fps={r.fps}"
    args += ["-f", "lavfi", "-i", f"anullsrc=r={enc['audio_rate']}:cl=stereo"]
    tracks = ["[1:a]"]
    if info["has_audio"]:
        tracks.append("[0:a:0]")
    if wav:
        args += ["-i", str(wav)]
        tracks.append("[2:a]")
    mix = "".join(tracks) + f"amix=inputs={len(tracks)}:duration=first:normalize=0,alimiter=limit=0.95[a]"
    ffmpeg(*args, "-filter_complex", f"[0:v]{vf},format=yuv420p[v];{mix}", "-map", "[v]", "-map", "[a]",
           "-t", f"{length:.3f}", "-c:v", "libx264", "-crf", str(enc["crf"]), "-preset", enc["preset"],
           "-c:a", "aac", "-b:a", "192k", "-ar", str(enc["audio_rate"]), "-movflags", "+faststart", str(clip))
    log.debug("finished %s", clip)
