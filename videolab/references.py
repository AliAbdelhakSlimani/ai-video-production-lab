"""Generated reference images. They use the same statuses, versions and approval as shots."""
from . import library
from .errors import ApprovalError, LabError
from .store import check_slug, now

EDITABLE = {"view", "negative_prompt", "seed", "provider", "active"}
VIEWS = {"character": "Full-body view of one character, facing the camera, plain background",
         "environment": "Wide view of the empty place, with no people"}


def add_reference(ep, ref_id, kind, of, view=None, **fields):
    if not check_slug(ref_id, "reference id").startswith("ref-"):
        raise LabError("A reference id must start with ref-")
    if kind not in VIEWS:
        raise LabError("A reference shows a character or an environment")
    if set(fields) - EDITABLE:
        raise LabError(f"Unknown reference fields: {', '.join(sorted(set(fields) - EDITABLE))}")
    if ep.item_path(ref_id).exists():
        raise LabError(f"Reference {ref_id} already exists")
    library.load(ep, kind, of)
    ref = {"schema_version": 1, "id": ref_id, "kind": kind, "of": of, "view": view or VIEWS[kind], "active": True,
           "status": "DRAFT", **fields, "current_version": None, "approved_version": None, "versions": [],
           "history": [{"at": now(), "event": "created", "status": "DRAFT"}]}
    ep.save_item(ref)
    return ref


def edit_reference(ep, ref_id, **changes):
    ref = ep.item(ref_id)
    if ref["status"] not in ("DRAFT", "REJECTED"):
        raise ApprovalError(f"{ref_id} is {ref['status']}. Only DRAFT or REJECTED references can be edited.")
    if set(changes) - EDITABLE:
        raise LabError(f"Cannot edit: {', '.join(sorted(set(changes) - EDITABLE))}")
    ref["history"].append({"at": now(), "event": "edited", "before": {k: ref.get(k) for k in changes}})
    ref.update(changes)
    ep.save_item(ref)
    return ref


def active(ep, kind=None, of=None):
    return [r for r in ep.references() if r.get("active", True) and kind in (None, r["kind"]) and of in (None, r["of"])]


def approved_for(ep, kind, of):
    """Files of the approved references, checked against the approval. Raises if one still waits."""
    from . import approvals
    files = []
    for r in active(ep, kind, of):
        if r["status"] != "APPROVED":
            raise ApprovalError(f"{r['id']} is {r['status']}. It must be APPROVED before {of} is used, "
                                "or set its active field to false.")
        files.append(str(approvals.approved_clip(ep, r).relative_to(ep.root)))
    return files


def build_prompt(ep, ref):
    data = library.load(ep, ref["kind"], ref["of"])
    parts = [ref["view"], f"{data['name']}: {data['description']}"]
    if data.get("lighting"):
        parts.append(f"Lighting: {data['lighting']}")
    if ep.data.get("style"):
        parts.append(f"Style: {ep.data['style']}")
    return {"prompt": ". ".join(p.strip().rstrip(".") for p in parts) + ".",
            "negative_prompt": ref.get("negative_prompt", ""), "reference_images": []}
