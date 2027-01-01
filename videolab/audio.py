"""Module G: dialogue. Speech becomes part of the shot, so the user reviews picture and voice together."""
from providers import registry
from providers.base import SpeechRequest

from . import library
from .errors import LabError
from .runtime import ffmpeg, probe, retry

GAP_S = 0.3


def make_dialogue(ep, shot, out_dir, retry_config):
    """Return (wav path or None, list of line metadata)."""
    lines, used = shot.get("dialogue", []), []
    if not lines:
        return None, []
    default = ep.data.get("providers", {}).get("speech") or registry.load_config(ep.root)["defaults"]["speech"]
    files = []
    for n, d in enumerate(lines, 1):
        voice = library.load(ep, "character", d["character"]).get("voice") or {}
        name = voice.get("provider") or default
        provider = registry.get(ep.root, name, "speech")
        folder = out_dir / f"line{n:02d}"
        folder.mkdir()
        request = SpeechRequest(d["line"], voice.get("voice_id"), voice.get("language"))
        result, attempts = retry(lambda: provider.generate(request, folder), **retry_config)
        if not probe(result.path)["has_audio"]:
            raise LabError(f"{name} did not return audio for line {n}")
        files.append(result.path)
        used.append({**d, "provider": name, "attempts": attempts, **result.metadata})
    inputs = [x for f in files for x in ("-i", str(f))]
    chain = "".join(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,apad=pad_dur={GAP_S}[a{i}];"
                    for i in range(len(files)))
    chain += "".join(f"[a{i}]" for i in range(len(files))) + f"concat=n={len(files)}:v=0:a=1[out]"
    wav = out_dir / "dialogue.wav"
    ffmpeg(*inputs, "-filter_complex", chain, "-map", "[out]", str(wav))
    return wav, used
