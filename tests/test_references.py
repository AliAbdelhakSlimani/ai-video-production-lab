"""Reference image approval, clips from approved stills, and the upload rules."""
import os

import pytest

from videolab import approvals, assembly, generation, library, privacy, references, storyboard, workflow
from videolab.cli import main
from videolab.errors import ApprovalError, LabError, ProviderBlocked
from videolab.runtime import ffmpeg
from videolab.store import read_json, sha256, write_json

from test_rules import no, yes


def picture(path, size="320x180"):
    ffmpeg("-f", "lavfi", "-i", f"testsrc=s={size}", "-frames:v", "1", str(path))
    return path


@pytest.fixture
def ref(ep):
    references.add_reference(ep, "ref-mira", "character", "mira")
    return "ref-mira"


def meta(ep, item, v=1):
    return read_json(ep.version_dir(item, v) / "metadata.json")


# Task 3: reference approval ----------------------------------------------------
def test_reference_goes_through_the_same_statuses(ep, ref):
    generation.generate(ep, ref)
    r = ep.item(ref)
    assert [h["status"] for h in r["history"]] == ["DRAFT", "GENERATED", "REVIEW_REQUIRED"]
    assert r["approved_version"] is None and meta(ep, ref)["file"] == "raw.png"
    assert workflow.next_step(ep)["who"] == "USER" and workflow.next_step(ep)["file"].endswith("raw.png")
    with pytest.raises(ApprovalError, match="ref-mira"):  # one decision at a time, references included
        generation.generate(ep, "s1")
    yes(ep, ref)
    assert ep.item(ref)["status"] == "APPROVED"


def test_unapproved_reference_is_never_used(ep, ref):
    with pytest.raises(ApprovalError, match="DRAFT"):
        generation.generate(ep, "s1")
    generation.generate(ep, ref)
    no(ep, ref)
    with pytest.raises(ApprovalError, match="REJECTED"):
        generation.generate(ep, "s1")
    assert ep.shot("s1")["versions"] == []
    references.edit_reference(ep, ref, view="Side view")
    generation.generate(ep, ref)
    yes(ep, ref, 2)
    generation.generate(ep, "s1")
    used = meta(ep, "s1")["reference_images"]
    assert [u["path"] for u in used] == ["episodes/ep1/generated/ref-mira/v002/raw.png"]
    assert used[0]["sha256"] == meta(ep, ref, 2)["sha256"] and "Side view" in meta(ep, ref, 2)["prompt"]


def test_rejecting_a_reference_later_stops_its_use(ep, ref):
    generation.generate(ep, ref)
    yes(ep, ref)
    no(ep, ref)
    with pytest.raises(ApprovalError):
        generation.generate(ep, "s1")
    references.edit_reference(ep, ref, active=False)
    generation.generate(ep, "s1")
    assert meta(ep, "s1")["reference_images"] == []


def test_changed_reference_file_or_status_is_refused(ep, ref):
    generation.generate(ep, ref)
    r = ep.item(ref)
    r.update(status="APPROVED", approved_version=1)
    ep.save_item(r)
    with pytest.raises(ApprovalError, match="no matching approval record"):
        generation.generate(ep, "s1")
    r.update(status="REVIEW_REQUIRED", approved_version=None)
    ep.save_item(r)
    yes(ep, ref)
    f = ep.version_dir(ref, 1) / "raw.png"
    os.chmod(f, 0o644)
    f.write_bytes(f.read_bytes() + b"x")
    with pytest.raises(ApprovalError, match="not the one that was approved"):
        generation.generate(ep, "s1")


def test_unapproved_picture_cannot_pose_as_the_users_own(root, ep, ref):
    generation.generate(ep, ref)
    copy = root / "assets" / "mira.png"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes((ep.version_dir(ref, 1) / "raw.png").read_bytes())
    data = {"id": "zed", "name": "Zed", "description": "x", "reference_images": ["assets/mira.png"]}
    with pytest.raises(ApprovalError, match="not approved"):
        library.add(root, "character", data, ep)
    yes(ep, ref)
    library.add(root, "character", data, ep)


def test_reference_input_rules(ep, ref):
    for args in (("mira2", "character", "mira"), ("ref-x", "prop", "mira"), ("ref-x", "character", "nobody"), (ref, "character", "mira")):
        with pytest.raises(LabError):
            references.add_reference(ep, *args)
    with pytest.raises(LabError, match="reference images"):
        storyboard.add_shot(ep, "ref-s1", 9, "x", 1)


# Task 4: clip from an approved still ---------------------------------------------
@pytest.fixture
def still_shot(ep, tmp_path):
    """s1 is a still, s2 a clip that starts from it."""
    storyboard.edit_shot(ep, "s2", start_image_from="s1")
    generation.generate(ep, "s1", "manual_import", source=str(picture(tmp_path / "still.png")))
    return ep.version_dir("s1", 1) / "raw.png"


def test_clip_needs_an_approved_still_and_leaves_it_unchanged(ep, still_shot):
    with pytest.raises(ApprovalError):
        generation.generate(ep, "s2")
    yes(ep, "s1")
    before, listing = sha256(still_shot), sorted(p.name for p in still_shot.parent.iterdir())
    for v in (1, 2):
        m = generation.generate(ep, "s2")
        assert m["version"] == v and m["start_image"] == {"shot": "s1", "version": 1, "sha256": before}
        no(ep, "s2", v)
    assert sha256(still_shot) == before and sorted(p.name for p in still_shot.parent.iterdir()) == listing
    assert ep.shot("s1")["status"] == "APPROVED" and ep.shot("s2")["versions"] == [1, 2]
    assert (ep.version_dir("s2", 1) / "clip.mp4").is_file() and (ep.version_dir("s2", 2) / "clip.mp4").is_file()


def test_still_is_refused_if_unapproved_swapped_or_a_video(ep, still_shot):
    no(ep, "s1")
    with pytest.raises(ApprovalError, match="REJECTED"):
        generation.generate(ep, "s2")
    generation.generate(ep, "s1")  # v2 is a video
    yes(ep, "s1", 2)
    with pytest.raises(ApprovalError, match="not a still"):
        generation.generate(ep, "s2")


def test_swapped_original_still_is_refused(ep, still_shot):
    yes(ep, "s1")
    os.chmod(still_shot, 0o644)
    picture(still_shot.with_name("other.png"), "100x100").replace(still_shot)
    with pytest.raises(ApprovalError, match="not the one that was approved"):
        generation.generate(ep, "s2")


def test_still_can_stay_out_of_the_final_video(ep, still_shot):
    yes(ep, "s1")
    storyboard.edit_shot(ep, "s1", in_final=False)
    with pytest.raises(ApprovalError):  # only that field is open after approval
        storyboard.edit_shot(ep, "s1", in_final=False, camera="x")
    with pytest.raises(ApprovalError, match="s2"):
        assembly.assemble(ep)
    generation.generate(ep, "s2")
    yes(ep, "s2")
    m = assembly.assemble(ep)
    assert [s["id"] for s in m["shots"]] == ["s2"] and m["left_out"] == ["s1"]


# Task 5: what may be uploaded -----------------------------------------------------
def test_user_files_and_what_is_made_from_them_are_not_sent(root, ep, still_shot):
    yes(ep, "s1")
    with pytest.raises(ProviderBlocked, match="came from the user"):
        privacy.clear_for_upload(root, [still_shot], "x")
    assert meta(ep, "s1")["contains_user_media"] is True
    assert generation.generate(ep, "s2")["contains_user_media"] is True  # passed on to the clip
    privacy.allow_upload(root, still_shot, "tester", "yes, you may send this one")
    assert privacy.clear_for_upload(root, [still_shot], "x") == [sha256(still_shot)]


def test_generated_reference_can_be_sent_only_after_approval(root, ep, ref):
    generation.generate(ep, ref)
    f = ep.version_dir(ref, 1) / "raw.png"
    with pytest.raises(ApprovalError, match="not approved"):
        privacy.clear_for_upload(root, [f], "x")
    yes(ep, ref)
    assert privacy.clear_for_upload(root, [f], "x") == [sha256(f)]


def test_references_from_the_command_line(root, ep, capsys):
    def cli(*a, code=0):
        assert main(["--root", str(root), *map(str, a)]) == code, capsys.readouterr()
    cli("reference", "ep1", "ref-pier", "--environment", "pier", "--view", "Wide view")
    cli("reference", "ep1", "ref-x", code=2)
    cli("edit", "ep1", "ref-pier", '{"seed": 5}')
    cli("generate", "ep1", "ref-pier")
    cli("approve", "ep1", "ref-pier", "--version", 1, "--user", "tester", "--words", "yes")
    cli("status", "ep1")
    cli("history", "ep1", "ref-pier")
    assert "ref-pier" in capsys.readouterr().out and ep.item("ref-pier")["status"] == "APPROVED"
    assert approvals.records(ep, "ref-pier")[0]["words"] == "yes"
