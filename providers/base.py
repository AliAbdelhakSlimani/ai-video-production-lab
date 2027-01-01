"""The contract every generation tool implements. The core never imports a tool directly."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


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

    def __init__(self, options=None):
        self.options = options or {}

    def check(self):
        """Return (ready, message) without generating or spending anything."""
        return True, "ready"

    @abstractmethod
    def generate(self, request, out_dir: Path) -> Result:
        """Write into out_dir only. Raise TransientProviderError if a retry could help."""
