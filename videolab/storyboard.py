"""Module E: storyboard, shot planning and prompts."""
from . import library, references, story
from .errors import ApprovalError, LabError
from .store import check_slug, now, read_json, write_json

EDITABLE = {"action", "camera", "duration_s", "characters", "environment", "dialogue",
            "negative_prompt", "seed", "provider", "order", "scene", "start_image_from", "in_final"}


def draft_storyboard(ep, default_duration=5):
    """One panel per script beat. Edit storyboard/storyboard.json before planning shots."""
    script = story.latest(ep, "script")
    if not script:
        raise LabError("Save a script first")
    path = ep.path("storyboard", "storyboard.json")
    if path.exists():
        raise LabError("This episode already has a storyboard. Edit it instead.")
    panels = []
    for scene in script["scenes"]:
        for beat in scene["beats"]:
            panels.append({
                "shot_id": f"s{len(panels) + 1:03d}", "scene": scene["id"],
                "action": beat["action"], "camera": beat.get("camera", ""),
                "duration_s": beat.get("duration_s", default_duration),
                "environment": beat.get("environment", scene.get("environment")),
                "characters": beat.get("characters", scene.get("characters", [])),
                "dialogue": beat.get("dialogue", []),
            })
    write_json(path, {"script_version": script["version"], "panels": panels})
    return panels


def plan_shots(ep):
    """Create a DRAFT shot for each new panel. Existing shots are left alone."""
    board = read_json(ep.path("storyboard", "storyboard.json"))
    made = []
    for n, panel in enumerate(board["panels"], 1):
        fields = dict(panel)
        shot_id = check_slug(fields.pop("shot_id", None), "shot id")
        if ep.path("shot_list", shot_id + ".json").exists():
            continue
        made.append(add_shot(ep, shot_id, order=n, **fields))
    return made


def add_shot(ep, shot_id, order, action, duration_s, **fields):
    unknown = set(fields) - EDITABLE
    if unknown:
        raise LabError(f"Unknown shot fields: {', '.join(sorted(unknown))}")
    if shot_id.startswith("ref-"):
        raise LabError("Ids that start with ref- are for reference images")
    if ep.path("shot_list", check_slug(shot_id, "shot id") + ".json").exists():
        raise LabError(f"Shot {shot_id} already exists")
    shot = {"schema_version": 1, "id": shot_id, "order": order, "status": "DRAFT",
            "action": action, "duration_s": duration_s, **fields,
            "current_version": None, "approved_version": None, "versions": [],
            "history": [{"at": now(), "event": "created", "status": "DRAFT"}]}
    _check_links(ep, shot)
    ep.save_shot(shot)
    return shot


def edit_shot(ep, shot_id, **changes):
    shot = ep.shot(shot_id)
    # in_final only says if an approved shot is placed in the video, so it can change at any time.
    if shot["status"] not in ("DRAFT", "REJECTED") and set(changes) != {"in_final"}:
        raise ApprovalError(f"{shot_id} is {shot['status']}. Only DRAFT or REJECTED shots can be edited.")
    unknown = set(changes) - EDITABLE
    if unknown:
        raise LabError(f"Cannot edit: {', '.join(sorted(unknown))}")
    shot["history"].append({"at": now(), "event": "edited",
                            "before": {k: shot.get(k) for k in changes}})
    shot.update(changes)
    _check_links(ep, shot)
    ep.save_shot(shot)
    return shot


def _check_links(ep, shot):
    for c in shot.get("characters", []):
        library.load(ep, "character", c)
    for d in shot.get("dialogue", []):
        library.load(ep, "character", d["character"])
    if shot.get("environment"):
        library.load(ep, "environment", shot["environment"])
    if shot.get("start_image_from"):
        if shot["start_image_from"] == shot["id"]:
            raise LabError("A shot cannot start from itself")
        ep.shot(shot["start_image_from"])


def build_prompt(ep, shot):
    """Same descriptions in the same order every time, which helps consistency."""
    parts, refs = [shot["action"]], []
    for c in shot.get("characters", []):
        data = library.load(ep, "character", c)
        parts.append(f"{data['name']}: {data['description']}")
        refs += data.get("reference_images", []) + references.approved_for(ep, "character", c)
    if shot.get("environment"):
        env = library.load(ep, "environment", shot["environment"])
        parts.append(f"Setting: {env['description']}")
        if env.get("lighting"):
            parts.append(f"Lighting: {env['lighting']}")
        refs += env.get("reference_images", []) + references.approved_for(ep, "environment", shot["environment"])
    if shot.get("camera"):
        parts.append(f"Camera: {shot['camera']}")
    if ep.data.get("style"):
        parts.append(f"Style: {ep.data['style']}")
    return {"prompt": ". ".join(p.strip().rstrip(".") for p in parts) + ".",
            "negative_prompt": shot.get("negative_prompt", ""), "reference_images": refs}
