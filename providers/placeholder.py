"""A labelled moving test card, made by FFmpeg. For testing the system, not AI video."""
from videolab.runtime import ffmpeg

from .base import Provider, Result


class PlaceholderVideo(Provider):
    kind = "video"
    cost_class = "free"
    makes = ("video", "image")
    takes_start_image = True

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
        size_of = f"{request.width}x{request.height}"
        if request.start_image:
            source = ["-loop", "1", "-framerate", str(request.fps), "-t", str(request.duration_s), "-i", request.start_image]
        else:
            source = ["-f", "lavfi", "-i", f"testsrc2=s={size_of}:r={request.fps}:d={request.duration_s or 1}"]
        image = request.want == "image"
        name = "raw.png" if image else "raw.mp4"
        ffmpeg(
            *source,
            "-vf", f"scale={request.width}:{request.height},hue=h={hue}:s=0.5,eq=brightness=-0.25,"
                   f"drawtext=textfile=label.txt:expansion=none:font=Sans:fontsize={size}:"
                   "fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=12:x=40:y=40",
            *(["-frames:v", "1"] if image else ["-c:v", "libx264", "-pix_fmt", "yuv420p"]), name, cwd=out_dir)
        return Result(out_dir / name, {"model": "ffmpeg testsrc2", "seed": request.seed})
