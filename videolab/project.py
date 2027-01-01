"""Module A: projects and episodes. Also the shared view of an episode used by other modules."""
from pathlib import Path

from .errors import LabError
from .store import check_slug, now, read_json, validate, write_json

FOLDERS = ("concept", "script", "characters", "environments", "storyboard", "shot_list",
           "prompts", "generated", "approvals", "audio", "final")


class Episode:
    def __init__(self, root, episode_id):
        self.root = Path(root)
        self.id = check_slug(episode_id, "episode id")
        self.dir = self.root / "episodes" / self.id
        if not (self.dir / "episode.json").is_file():
            raise LabError(f"No episode named {self.id}")
        self.data = validate("episode", read_json(self.dir / "episode.json"))

    def path(self, *parts):
        return self.dir.joinpath(*parts)

    # Shots -----------------------------------------------------------------
    def shot(self, shot_id):
        p = self.path("shot_list", check_slug(shot_id, "shot id") + ".json")
        if not p.is_file():
            raise LabError(f"No shot named {shot_id} in {self.id}")
        return validate("shot", read_json(p))

    def save_shot(self, shot):
        validate("shot", shot)
        write_json(self.path("shot_list", shot["id"] + ".json"), shot)

    def shots(self):
        items = [validate("shot", read_json(p)) for p in self.path("shot_list").glob("*.json")]
        return sorted(items, key=lambda s: (s["order"], s["id"]))

    def version_dir(self, shot_id, version):
        return self.path("generated", shot_id, f"v{version:03d}")


def project_config(root):
    return read_json(Path(root) / "config" / "project.json")


def create_episode(root, episode_id, title, style=None, width=None, height=None, fps=None):
    root, check = Path(root), check_slug(episode_id, "episode id")
    folder = root / "episodes" / check
    if folder.exists():
        raise LabError(f"Episode {check} already exists")
    d = project_config(root)["defaults"]
    data = validate("episode", {
        "schema_version": 1, "id": check, "title": title, "created_at": now(),
        "style": style if style is not None else d["style"],
        "format": {"width": width or d["width"], "height": height or d["height"], "fps": fps or d["fps"]},
        "providers": {},
    })
    for name in FOLDERS:
        (folder / name).mkdir(parents=True)
        (folder / name / ".gitkeep").touch()
    write_json(folder / "episode.json", data)
    return Episode(root, check)


def list_episodes(root):
    return sorted(p.parent.name for p in (Path(root) / "episodes").glob("*/episode.json"))
