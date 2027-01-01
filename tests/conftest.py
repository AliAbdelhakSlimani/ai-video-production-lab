import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from videolab import library, project, storyboard  # noqa: E402


@pytest.fixture
def root(tmp_path):
    """A throwaway project, so tests never touch real episodes."""
    shutil.copytree(ROOT / "config", tmp_path / "config")
    cfg = project.project_config(tmp_path)
    cfg["retry"] = {"attempts": 3, "base_delay_s": 0, "max_delay_s": 0}
    cfg["encode"]["preset"] = "ultrafast"
    from videolab.store import write_json
    write_json(tmp_path / "config" / "project.json", cfg)
    return tmp_path


@pytest.fixture
def ep(root):
    e = project.create_episode(root, "ep1", "Test", width=320, height=180, fps=12)
    library.add(root, "character", {"id": "mira", "name": "Mira", "description": "tall, red coat",
                                    "voice": {"voice_id": "slt", "language": "en"}}, e)
    library.add(root, "environment", {"id": "pier", "name": "Pier", "description": "foggy pier"}, e)
    for n in (1, 2):
        storyboard.add_shot(e, f"s{n}", n, f"Action {n}", 1, characters=["mira"], environment="pier")
    return e
