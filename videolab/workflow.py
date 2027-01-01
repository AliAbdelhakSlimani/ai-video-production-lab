"""Says what the next step is. It never performs the step."""
from . import approvals, story


def next_step(ep):
    waiting = approvals.waiting(ep)
    if waiting:
        s = waiting[0]
        return {"step": "review", "who": "USER", "shot": s["id"], "version": s["current_version"],
                "file": str(ep.version_dir(s["id"], s["current_version"]) / "clip.mp4"),
                "do": f"Show {s['id']} v{s['current_version']} to the user, ask them to approve or reject it, and stop"}
    if not story.latest(ep, "concept"):
        return {"step": "concept", "who": "agent", "do": "Write a concept and save it"}
    if not story.latest(ep, "script"):
        return {"step": "script", "who": "agent", "do": "Write a script and save it"}
    if not ep.path("storyboard", "storyboard.json").exists():
        return {"step": "storyboard", "who": "agent", "do": "Add characters and environments, then draft the storyboard"}
    shots = ep.shots()
    if not shots:
        return {"step": "plan", "who": "agent", "do": "Plan shots from the storyboard"}
    for s in shots:
        if s["status"] in ("REJECTED", "DRAFT"):
            return {"step": "generate", "who": "agent", "shot": s["id"], "do": f"Generate {s['id']} ({s['status']})"}
    return {"step": "assemble", "who": "agent", "do": "All shots are approved. Assemble the final video"}
