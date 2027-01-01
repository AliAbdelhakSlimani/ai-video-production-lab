"""The contract every generation tool implements. The core never imports a tool directly."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from videolab.store import CODE_ROOT


@dataclass
class VideoRequest:
    shot_id: str
    version: int
    prompt: str
    negative_prompt: str
    duration_s: float
    width: int
    height: int
    fps: int
    seed: int
    reference_images: list = field(default_factory=list)  # absolute paths
    source: str | None = None  # file for manual import
    source_note: str | None = None
    start_image: str | None = None  # absolute path of an approved still that the clip starts from
    want: str = "any"  # "image" when only a still will do
    cleared: list = field(default_factory=list)  # SHA-256 of the files that may leave this project


@dataclass
class SpeechRequest:
    text: str
    voice_id: str | None
    language: str | None = None


@dataclass
class Result:
    path: Path  # a file inside out_dir: video or still for video providers, audio for speech
    metadata: dict = field(default_factory=dict)  # model, seed and settings. Never keys.


class Provider(ABC):
    kind = ""           # "video" or "speech"
    cost_class = "paid"  # "free", "free_tier" or "paid". Unstated means paid.

    makes = ("video",)   # "video", "image" or both
    takes_start_image = False

    root = CODE_ROOT     # the registry sets this to the project in use

    def files_to_send(self, request):
        """Files that would leave this computer for an outside service. They are checked first."""
        return []

    def __init__(self, options=None):
        self.options = options or {}

    def check(self):
        """Return (ready, message) without generating or spending anything."""
        return True, "ready"

    @abstractmethod
    def generate(self, request, out_dir: Path) -> Result:
        """Write into out_dir only. Raise TransientProviderError if a retry could help."""
