import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

import pytest

from providers import registry
from providers.comfyui import ComfyUI
from providers.placeholder import PlaceholderVideo
from videolab import assembly, generation, library, media, project, story, storyboard
from videolab.cli import main
from videolab.errors import LabError, ProviderBlocked, TransientProviderError
from videolab.runtime import ffmpeg, probe, retry
from videolab.store import lock, read_json, write_json

from test_rules import no, yes


def set_provider(root, name, **fields):
    path = root / "config" / "providers.json"
    cfg = read_json(path)
    cfg["providers"].setdefault(name, {}).update(fields)
    write_json(path, cfg)


# Free-only rule ---------------------------------------------------------------
def test_paid_and_unapproved_providers_are_blocked(root):
    set_provider(root, "higgsfield", enabled=True, user_approval="yes", adapter="providers.placeholder:PlaceholderVideo")
    with pytest.raises(ProviderBlocked, match="costs money"):
        registry.get(root, "higgsfield", "video")
    set_provider(root, "kaggle", enabled=True)
    with pytest.raises(ProviderBlocked, match="approval"):
        registry.get(root, "kaggle", "video")
    set_provider(root, "mystery", enabled=True, adapter="providers.placeholder:PlaceholderVideo")
    with pytest.raises(ProviderBlocked, match="costs money"):
        registry.get(root, "mystery", "video")


def test_config_cannot_relabel_a_paid_adapter_as_free(root, monkeypatch):
    monkeypatch.setattr(PlaceholderVideo, "cost_class", "paid")
    with pytest.raises(ProviderBlocked, match="costs money"):
        registry.get(root, "placeholder", "video")


def test_shipped_config_enables_only_free_tools(root):
    cfg = registry.load_config(root)
    assert cfg["policy"]["free_only"] is True
    assert {e["cost_class"] for e in cfg["providers"].values() if e["enabled"]} == {"free"}


# Errors and retries -----------------------------------------------------------
def test_retry_only_repeats_transient_failures():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise TransientProviderError("busy")
        return "ok"
    assert retry(flaky, sleep=lambda s: None) == ("ok", 3)

    def broken():
        calls.append(1)
        raise LabError("bad")
    calls.clear()
    with pytest.raises(LabError):
        retry(broken, sleep=lambda s: None)
    assert len(calls) == 1


def test_lock_blocks_a_second_writer(ep):
    with lock(ep.dir), pytest.raises(LabError, match="in use"):
        generation.generate(ep, "s1")


def test_bad_ids_and_manifests_are_refused(root, ep):
    with pytest.raises(LabError):
        project.create_episode(root, "../evil", "x")
    with pytest.raises(LabError, match="inside the project"):
        library.add(root, "character", {"id": "x", "name": "x", "description": "x", "reference_images": ["../../etc/passwd"]}, ep)
    with pytest.raises(LabError, match="not in episode"):
        storyboard.add_shot(ep, "s9", 9, "x", 1, characters=["nobody"])


# Media ------------------------------------------------------------------------
def test_import_clip_still_and_dialogue(ep, tmp_path):
    clip, still = tmp_path / "in.mp4", tmp_path / "in.png"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=200x200:r=30:d=3", "-f", "lavfi", "-i", "sine=d=3", "-shortest", str(clip))
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=200x300", "-frames:v", "1", str(still))
    m = generation.generate(ep, "s1", "manual_import", source=str(clip), source_note="made by a test")
    assert (m["check"]["width"], m["check"]["height"], m["check"]["has_audio"]) == (320, 180, True)
    assert any("Length" in w for w in m["check"]["warnings"])  # 3 s clip, 1 s planned
    no(ep, "s1")
    storyboard.edit_shot(ep, "s1", duration_s=3, dialogue=[{"character": "mira", "line": "Hello there."}])
    m = generation.generate(ep, "s1", "manual_import", source=str(still))
    assert m["dialogue"][0]["provider"] == "flite" and abs(m["check"]["duration_s"] - 3) < 0.2
    assert not m["check"]["warnings"]
    no(ep, "s1", 2)
    m = generation.generate(ep, "s1", keep_video_from=2)
    assert m["provider_details"]["video_from_version"] == 2


def test_dialogue_longer_than_shot_is_refused(ep):
    storyboard.edit_shot(ep, "s1", dialogue=[{"character": "mira", "line": "This sentence is far too long to fit in one second."}])
    with pytest.raises(LabError, match="dialogue lasts"):
        generation.generate(ep, "s1")


def test_backup_and_restore(root, ep, tmp_path):
    generation.generate(ep, "s1")
    store = tmp_path / "backup"
    assert media.copy_media(root, store)["copied"]
    assert not media.copy_media(root, store)["copied"]
    copy = next(store.rglob("clip.mp4"))
    copy.write_bytes(b"different")
    assert len(media.copy_media(root, store)["conflicts"]) == 1
    assert copy.read_bytes() == b"different"


# Whole path through the command line --------------------------------------------
def test_full_episode_from_concept_to_final(root, tmp_path, capsys):
    def cli(*args, code=0):
        assert main(["--root", str(root), *map(str, args)]) == code, capsys.readouterr()

    def f(name, data):
        write_json(tmp_path / name, data)
        return tmp_path / name
    cli("new", "demo", "--title", "Demo", "--width", 320, "--height", 180, "--fps", 12)
    cli("concept", "demo", f("c.json", {"logline": "A lamp wakes up"}))
    cli("character", "demo", f("h.json", {"id": "lamp", "name": "Lamp", "description": "brass lamp"}), "--to-library")
    cli("character", "demo", "lamp", "--from-library")
    cli("script", "demo", f("s.json", {"scenes": [{"id": "sc1", "characters": ["lamp"], "beats": [
        {"action": "Lamp flickers", "duration_s": 1}, {"action": "Lamp glows", "duration_s": 1}]}]}))
    cli("storyboard", "demo")
    cli("plan", "demo")
    for shot in ("s001", "s002"):
        cli("generate", "demo", shot)
        cli("assemble", "demo", code=2)
        cli("approve", "demo", shot, "--version", 1, "--user", "tester", "--words", f"approve {shot}")
    tone = tmp_path / "tone.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=d=1", str(tone))
    cli("assemble", "demo", "--music", tone)
    cli("assemble", "demo")
    ep = project.Episode(root, "demo")
    info = probe(ep.path("final", "final_v001.mp4"))
    assert abs(info["duration_s"] - 2) < 0.2 and info["has_audio"]
    assert ep.path("final", "final_v002.mp4").is_file()
    assert [s["version"] for s in read_json(ep.path("final", "final_v001.json"))["shots"]] == [1, 1]
    assert (root / "logs" / "events.jsonl").read_text().count('"decision"') >= 2


# ComfyUI against a stand-in server (not the real program) -------------------------
@pytest.fixture
def fake_comfy(tmp_path, monkeypatch):
    clip = tmp_path / "comfy.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x180:r=12:d=1", str(clip))
    state = {"prompt": None, "polls": 0, "fail_first": True}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, body, code=200):
            self.send_response(code)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if state["fail_first"]:
                state["fail_first"] = False
                return self.send(b"busy", 503)
            state["prompt"] = json.loads(body)["prompt"]
            self.send(b'{"prompt_id": "j1"}')

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/view":
                return self.send(clip.read_bytes())
            state["polls"] += 1
            done = {"j1": {"outputs": {"9": {"videos": [{"filename": "a.mp4", "subfolder": "", "type": "output"}]}}}}
            self.send(json.dumps(done if state["polls"] > 1 else {}).encode())
    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("COMFYUI_URL", f"http://127.0.0.1:{server.server_port}")
    yield state
    server.shutdown()
    server.server_close()


def test_comfyui_adapter_with_stand_in_server(root, ep, tmp_path, fake_comfy):
    wf = tmp_path / "wf.json"
    write_json(wf, {"1": {"inputs": {"text": "{{PROMPT}}", "seed": "{{SEED}}", "length": "{{FRAMES}}"}}})
    set_provider(root, "comfyui", enabled=True, options={"workflow": str(wf), "poll_s": 0})
    m = generation.generate(ep, "s1", "comfyui")
    sent = fake_comfy["prompt"]["1"]["inputs"]
    assert "red coat" in sent["text"] and sent["seed"] == m["seed"] and sent["length"] == 13
    assert m["attempts"] == 2 and ep.shot("s1")["status"] == "REVIEW_REQUIRED"


def test_comfyui_refuses_a_public_server(monkeypatch):
    monkeypatch.setenv("COMFYUI_URL", "https://gpu.example.com")
    with pytest.raises(ProviderBlocked):
        ComfyUI()
