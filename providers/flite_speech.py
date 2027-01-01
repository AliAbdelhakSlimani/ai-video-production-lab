"""English draft speech from the flite voices built into some FFmpeg builds."""
from videolab.errors import ProviderError
from videolab.runtime import ffmpeg, run

from .base import Provider, Result

VOICES = ("slt", "rms", "awb", "kal", "kal16")


class FliteSpeech(Provider):
    kind = "speech"
    cost_class = "free"

    def check(self):
        ok = " flite " in run(["ffmpeg", "-hide_banner", "-filters"]).stdout
        return ok, "ready" if ok else "this FFmpeg was built without libflite"

    def generate(self, request, out_dir):
        voice = request.voice_id or "slt"
        if voice not in VOICES:
            raise ProviderError(f"Unknown flite voice {voice!r}. Choose from {', '.join(VOICES)}")
        if request.language and not request.language.lower().startswith("en"):
            raise ProviderError("flite speaks English only")
        (out_dir / "line.txt").write_text(request.text, encoding="utf-8")
        ffmpeg("-f", "lavfi", "-i", f"flite=textfile=line.txt:voice={voice}",
               "-ar", "48000", "-ac", "2", "speech.wav", cwd=out_dir)
        return Result(out_dir / "speech.wav", {"model": "flite", "voice": voice})
