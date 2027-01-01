"""The approval rules, one test for each rule in the brief."""
import os

import pytest

from videolab import approvals, assembly, generation, storyboard, workflow
from videolab.errors import ApprovalError, LabError
from videolab.store import read_json, sha256


def yes(ep, shot, v=1):
    return approvals.decide(ep, shot, v, "APPROVED", "tester", "yes, approved")


def no(ep, shot, v=1):
    return approvals.decide(ep, shot, v, "REJECTED", "tester", "no", "too dark")


def test_generation_stops_at_review_required(ep):
    assert ep.shot("s1")["status"] == "DRAFT"
    generation.generate(ep, "s1")
    shot = ep.shot("s1")
    assert shot["status"] == "REVIEW_REQUIRED" and shot["approved_version"] is None
    assert [h["status"] for h in shot["history"]] == ["DRAFT", "GENERATED", "REVIEW_REQUIRED"]


def test_next_shot_waits_for_the_user(ep):
    generation.generate(ep, "s1")
    with pytest.raises(ApprovalError, match="s1"):
        generation.generate(ep, "s2")
    assert workflow.next_step(ep)["who"] == "USER"
    yes(ep, "s1")
    generation.generate(ep, "s2")


def test_decision_needs_user_and_words(ep):
    generation.generate(ep, "s1")
    for user, words in (("", "yes"), ("tester", "  ")):
        with pytest.raises(ApprovalError):
            approvals.decide(ep, "s1", 1, "APPROVED", user, words)
    assert ep.shot("s1")["status"] == "REVIEW_REQUIRED"


def test_cannot_approve_draft_or_rejected_or_wrong_version(ep):
    with pytest.raises(ApprovalError):
        yes(ep, "s1")
    generation.generate(ep, "s1")
    with pytest.raises(ApprovalError, match="not the version"):
        yes(ep, "s1", 2)
    no(ep, "s1")
    with pytest.raises(ApprovalError):
        yes(ep, "s1")


def test_rejected_shot_regenerates_alone_and_keeps_history(ep):
    generation.generate(ep, "s1")
    yes(ep, "s1")
    generation.generate(ep, "s2")
    first = ep.version_dir("s2", 1) / "clip.mp4"
    before, other = sha256(first), ep.shot("s1")
    no(ep, "s2")
    storyboard.edit_shot(ep, "s2", camera="close-up")
    generation.generate(ep, "s2")
    assert ep.shot("s2")["versions"] == [1, 2]
    assert sha256(first) == before and ep.shot("s1") == other
    assert "close-up" in read_json(ep.version_dir("s2", 2) / "metadata.json")["prompt"]
    assert "close-up" not in read_json(ep.version_dir("s2", 1) / "metadata.json")["prompt"]


def test_approved_shot_cannot_be_regenerated_or_edited(ep):
    generation.generate(ep, "s1")
    yes(ep, "s1")
    with pytest.raises(ApprovalError):
        generation.generate(ep, "s1")
    with pytest.raises(ApprovalError):
        storyboard.edit_shot(ep, "s1", camera="x")
    no(ep, "s1")  # the user changes their mind
    generation.generate(ep, "s1")
    assert (ep.version_dir("s1", 1) / "clip.mp4").is_file()


def test_assembly_refuses_every_unapproved_status(ep):
    with pytest.raises(ApprovalError, match="DRAFT"):
        assembly.assemble(ep)
    generation.generate(ep, "s1")
    with pytest.raises(ApprovalError, match="REVIEW_REQUIRED"):
        assembly.assemble(ep)
    with pytest.raises(ApprovalError):
        assembly.assemble(ep, approved_only=True)
    no(ep, "s1")
    with pytest.raises(ApprovalError, match="REJECTED"):
        assembly.assemble(ep)
    assert not list(ep.path("final").glob("*.mp4"))


def test_assembly_refuses_a_swapped_file(ep):
    generation.generate(ep, "s1")
    yes(ep, "s1")
    clip = ep.version_dir("s1", 1) / "clip.mp4"
    os.chmod(clip, 0o644)
    clip.write_bytes(clip.read_bytes() + b"x")
    with pytest.raises(ApprovalError, match="not the one that was approved"):
        assembly.assemble(ep, approved_only=True)


def test_assembly_refuses_a_hand_edited_status(ep):
    generation.generate(ep, "s1")
    shot = ep.shot("s1")
    shot.update(status="APPROVED", approved_version=1)
    ep.save_shot(shot)
    with pytest.raises(ApprovalError, match="no matching approval record"):
        assembly.assemble(ep, approved_only=True)


def test_preview_skips_unapproved_shots(ep):
    generation.generate(ep, "s1")
    yes(ep, "s1")
    m = assembly.assemble(ep, approved_only=True)
    assert m["kind"] == "preview" and m["skipped"] == ["s2"]


def test_failed_generation_changes_no_status(ep):
    with pytest.raises(LabError):
        generation.generate(ep, "s1", "manual_import", source="/does/not/exist.mp4")
    shot = ep.shot("s1")
    assert shot["status"] == "DRAFT" and shot["versions"] == []
    assert shot["history"][-1]["event"] == "generation_failed"
    assert not list(ep.path("generated", "s1").iterdir())
    assert not ep.path(".episode.lock").exists()
