"""A labelled moving test card, made by FFmpeg. For testing the system, not AI video."""
from videolab.runtime import ffmpeg

from .base import Provider, Result


class PlaceholderVideo(Provider):
    kind = "video"
    cost_class = "free"

    def generate(self, request, out_dir):
        label = f"PLACEHOLDER (not AI)\n{request.shot_id}  v{request.version}\n\n"
        words, line = request.prompt.split(), ""
        for w in words[:60]:
            if len(line) + len(w) > 52:
                label, line = label + line + "\n", ""
            line += w + " "
        (out_dir / "label.txt").write_text(label + line, encoding="utf-8")
        hue = (request.seed * 47) % 360
        size = max(12, request.height // 24)
        ffmpeg(
            "-f", "lavfi", "-i",
            f"testsrc2=s={request.width}x{request.height}:r={request.fps}:d={request.duration_s}",
            "-vf", f"hue=h={hue}:s=0.5,eq=brightness=-0.25,"
                   f"drawtext=textfile=label.txt:expansion=none:font=Sans:fontsize={size}:"
                   "fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=12:x=40:y=40",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "raw.mp4", cwd=out_dir)
        return Result(out_dir / "raw.mp4", {"model": "ffmpeg testsrc2", "seed": request.seed})
