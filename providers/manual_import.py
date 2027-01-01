"""Copies in a clip or still that the user made elsewhere."""
import shutil
from pathlib import Path

from videolab.errors import ProviderError
from videolab.store import STILLS, sha256

from .base import Provider, Result

ALLOWED = {".mp4", ".mov", ".webm", ".mkv"} | STILLS


class ManualImport(Provider):
    kind = "video"
    cost_class = "free"
    makes = ("video", "image")
    takes_start_image = True

    def generate(self, request, out_dir):
        if not request.source:
            raise ProviderError("manual_import needs --source FILE")
        src = Path(request.source).expanduser()
        if not src.is_file():
            raise ProviderError(f"No such file: {src}")
        if src.suffix.lower() not in ALLOWED:
            raise ProviderError(f"Unsupported file type {src.suffix}")
        if request.want == "image" and src.suffix.lower() not in STILLS:
            raise ProviderError("A reference image must be a picture, not a video")
        dst = out_dir / ("raw" + src.suffix.lower())
        shutil.copyfile(src, dst)
        return Result(dst, {"source_name": src.name, "source_sha256": sha256(src),
                            "source_note": request.source_note or "not stated"})
