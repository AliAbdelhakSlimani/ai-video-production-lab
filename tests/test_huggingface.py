"""Hugging Face adapter and daily quota, against a stand-in server. No real Space is called."""
import datetime as dt
import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

import pytest

from providers import registry
from providers.huggingface import KleinImage, WanClip
from videolab import generation, references, storyboard
from videolab.errors import ApprovalError, LabError, ProviderBlocked, ProviderError, QuotaExceeded
from videolab.quota import Ledger
from videolab.runtime import ffmpeg
from videolab.store import CODE_ROOT, read_json, write_json

from test_references import meta
from test_rules import yes
from test_system import set_provider

QUOTA = "You have exceeded your free ZeroGPU quota (95s requested vs. 12s left). Try again in 5:30:00. Subscribe"


class Space:
    """What the stand-in does, and what it received."""
    def __init__(self, tmp):
        self.still, self.clip = tmp / "out.webp", tmp / "out.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x256", "-frames:v", "1", str(self.still))
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=832x480:r=16:d=1.0625", "-pix_fmt", "yuv420p", str(self.clip))
        self.who = (200, {"type": "user", "name": "someone", "isPro": False, "orgs": []})
        self.stage, self.sha, self.hardware, self.models = "RUNNING", "abc123", "zero-a10g", ["m"]
        self.params, self.join, self.events, self.result = None, 200, None, None
        self.upload_fail = self.download_fail = 0
        self.joined, self.uploads, self.headers = [], [], []

    def messages(self):
        if self.events is not None:
            return self.events
        path = "/tmp/gradio/out" + (self.result or self.still).suffix
        return [{"msg": "estimation", "rank": 2}, {"msg": "heartbeat"}, {"msg": "process_starts"},
                {"msg": "process_completed", "success": True, "output": {
                    "data": [{"path": path, "url": "https://evil.example/x"}, 7], "duration": 12.5}}]


def failed(text, title="Error"):
    return [{"msg": "process_completed", "success": False, "output": {"error": text, "title": title}}]


@pytest.fixture
def space(tmp_path):
    state = Space(tmp_path)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, body, code=200):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            state.headers.append(dict(self.headers))
            path = unquote(urlparse(self.path).path)
            if path == "/api/whoami-v2":
                return self.send(state.who[1], state.who[0])
            if path.startswith("/api/spaces/"):
                return self.send({"sha": state.sha, "models": state.models, "runtime": {
                    "stage": state.stage, "sha": state.sha, "hardware": {"current": state.hardware}}})
            if path == "/gradio_api/info":
                ps = {"/infer": KleinImage.params, "/generate_video": WanClip.params}
                return self.send({"named_endpoints": {k: {"parameters": [
                    {"parameter_name": n, "parameter_default": "live default" if n == "negative_prompt" else None}
                    for n in (state.params or v)]} for k, v in ps.items()}})
            if path == "/config":
                return self.send({"dependencies": [{"id": 6, "api_name": "infer"}, {"id": 0, "api_name": "generate_video"}]})
            if path == "/gradio_api/queue/data":
                return self.send("".join(f"data: {json.dumps({'event_id': 'job1', **m})}\n\n" for m in state.messages()).encode())
            if path.startswith("/gradio_api/file="):
                if state.download_fail:
                    state.download_fail -= 1
                    return self.send(b"", 502)
                return self.send((state.result or state.still).read_bytes())
            return self.send(b"", 404)

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            state.headers.append(dict(self.headers))
            if self.path == "/gradio_api/upload":
                if state.upload_fail:
                    state.upload_fail -= 1
                    return self.send(b"", 503)
                state.uploads.append(body)
                return self.send([f"/tmp/gradio/up{len(state.uploads)}.png"])
            state.joined.append(json.loads(body))
            if state.join == "drop":
                return self.connection.close()
            return self.send({"event_id": "job1"}, state.join)
    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    state.url = f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown()
    server.server_close()


@pytest.fixture
def hf(root, ep, space):
    """Both providers approved in a throwaway project and pointed at the stand-in."""
    for name, endpoint in (("huggingface_image", "/infer"), ("huggingface_video", "/generate_video")):
        set_provider(root, name, enabled=True, user_approval="test only", options={
            "space": "o/s", "host": space.url, "hub": space.url, "endpoint": endpoint, "model": "m",
            "reviewed_sha": "abc123", "download_wait_s": 0, "read_timeout_s": 5})
    ep.data["format"].update(width=320, height=256, fps=16)
    write_json(ep.dir / "episode.json", ep.data)
    return Ledger(root, "huggingface")


def states(ledger):
    return [r["state"] for r in read_json(ledger.path)["runs"]] if ledger.path.exists() else []


def image(ep, item="s1"):
    return generation.generate(ep, item, "huggingface_image")


# Safety of what ships --------------------------------------------------------------
def test_shipped_providers_are_off_and_hold_no_token(root, ep):
    for name in ("huggingface_image", "huggingface_video"):
        entry = registry.load_config(CODE_ROOT)["providers"][name]
        assert entry["enabled"] is False and entry["user_approval"] is None
        with pytest.raises(ProviderBlocked, match="disabled"):
            generation.generate(ep, "s1", name)
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=CODE_ROOT, capture_output=True, text=True).stdout.split("\n")
    marker = "hf" + "_"
    for f in filter(None, files):
        text = (CODE_ROOT / f).read_text(encoding="utf-8", errors="ignore") if (CODE_ROOT / f).is_file() else ""
        assert not re.search(marker + r"[A-Za-z0-9]{20,}", text), f


@pytest.mark.parametrize("host", ["https://example.com", "http://black-forest.hf.space", "https://hf.space.example.com"])
def test_only_hugging_face_addresses_are_accepted(host):
    with pytest.raises(ProviderBlocked):
        KleinImage({"space": "a", "host": host, "endpoint": "/i", "model": "m", "reviewed_sha": "x"})


# A good run ------------------------------------------------------------------------
def test_image_run_stops_at_review_and_is_recorded(ep, space, hf):
    m = image(ep)
    data = dict(zip(KleinImage.params, space.joined[0]["data"]))
    assert space.joined[0]["fn_index"] == 6 and len(space.joined) == 1
    assert data["prompt_upsampling"] is False and data["randomize_seed"] is False and data["seed"] == m["seed"]
    assert (data["width"], data["height"], data["input_images"]) == (320, 256, [])
    d = m["provider_details"]
    assert (d["job"], d["queue_position_max"], d["service_duration_s"], d["gpu_seconds_counted"]) == ("job1", 3, 12.5, 95)
    assert d["gpu_seconds_reported"] is None and d["space_sha"] == "abc123" and m["raw_file"] == "raw.webp"
    assert ep.shot("s1")["status"] == "REVIEW_REQUIRED" and not m["check"]["warnings"]
    r = hf.report()
    assert states(hf) == ["DONE"] and r["official_gpu_seconds"]["used"] == 95 and r["unverified_runs"]["used"] == 1
    assert not any("authorization" in k.lower() for h in space.headers for k in h)  # the proxy adds it, not this code


def test_reference_then_still_then_clip(ep, space, hf):
    references.add_reference(ep, "ref-mira", "character", "mira")
    image(ep, "ref-mira")
    with pytest.raises(ApprovalError):
        image(ep)
    yes(ep, "ref-mira")
    m = image(ep)
    sent = dict(zip(KleinImage.params, space.joined[1]["data"]))["input_images"]
    assert len(sent) == 1 and sent[0]["image"]["path"] == "/tmp/gradio/up1.png"
    assert m["provider_details"]["sent_to_service"][0]["source_sha256"] == meta(ep, "ref-mira")["sha256"]
    assert b'filename="image.png"' in space.uploads[0] and b"ref-mira" not in space.uploads[0]
    yes(ep, "s1")
    storyboard.edit_shot(ep, "s2", start_image_from="s1")
    space.result = space.clip
    m = generation.generate(ep, "s2", "huggingface_video")
    data = dict(zip(WanClip.params, space.joined[2]["data"]))
    assert data["input_image"]["path"] == "/tmp/gradio/up2.png" and data["duration_seconds"] == 1
    assert data["negative_prompt"] == "live default" and m["raw_file"] == "raw.mp4" and not m["contains_user_media"]
    assert len(space.uploads) == 2 and ep.shot("s2")["status"] == "REVIEW_REQUIRED"


# Input validation: nothing may be sent ------------------------------------------------
def test_bad_input_is_refused_before_anything_is_sent(ep, space, hf, tmp_path):
    with pytest.raises(ProviderError, match="first frame"):
        generation.generate(ep, "s1", "huggingface_video")
    references.add_reference(ep, "ref-mira", "character", "mira")
    with pytest.raises(LabError, match="cannot make reference"):
        generation.generate(ep, "ref-mira", "huggingface_video")
    references.edit_reference(ep, "ref-mira", active=False)
    generation.generate(ep, "s1", "manual_import", source=str(space.still))
    yes(ep, "s1")
    storyboard.edit_shot(ep, "s2", start_image_from="s1")
    with pytest.raises(ProviderBlocked, match="came from the user"):
        generation.generate(ep, "s2", "huggingface_video")
    with pytest.raises(LabError, match="cannot start from a still"):
        image(ep, "s2")
    assert not space.headers and not hf.path.exists()


def test_too_long_clip_and_too_many_references(ep, space, hf, root, monkeypatch):
    image(ep)
    yes(ep, "s1")
    storyboard.edit_shot(ep, "s2", start_image_from="s1", duration_s=6)
    with pytest.raises(ProviderError, match="0.5 to 5"):
        generation.generate(ep, "s2", "huggingface_video")
    r = registry.get(root, "huggingface_image", "video")
    req = type("R", (), {"start_image": None, "prompt": "x", "reference_images": ["a"] * 5, "width": 320, "height": 256})
    with pytest.raises(ProviderError, match="4 reference"):
        r.validate(req)
    assert len(space.joined) == 1


def test_dialogue_is_checked_before_quota_is_spent(ep, space, hf):
    storyboard.edit_shot(ep, "s1", dialogue=[{"character": "mira", "line": "This sentence is far too long to fit in one second."}])
    with pytest.raises(LabError, match="longer than the shot"):
        image(ep)
    assert not space.joined and not hf.path.exists()


# The Space must be the one that was reviewed --------------------------------------------
@pytest.mark.parametrize("change, message", [
    ({"sha": "new"}, "changed since"), ({"stage": "PAUSED"}, "PAUSED"), ({"hardware": "a10g-small"}, "not ZeroGPU"),
    ({"models": ["other"]}, "no longer lists"), ({"params": ("prompt",)}, "other parameters"),
    ({"who": (401, {})}, "valid token"), ({"who": (200, {"type": "user", "isPro": True})}, "spend money"),
    ({"who": (200, {"type": "user", "isPro": False, "orgs": [{"plan": "team"}]})}, "spend money"),
])
def test_unexpected_space_or_account_stops_before_reserving(ep, space, hf, change, message):
    vars(space).update(change)
    with pytest.raises(LabError, match=message):
        image(ep)
    assert not space.joined and not hf.path.exists()


# Failures -------------------------------------------------------------------------------
def test_failure_before_submitting_is_retried_and_not_counted(ep, space, hf):
    image(ep)
    yes(ep, "s1")  # s1 becomes the start frame, so the clip needs an upload
    storyboard.edit_shot(ep, "s2", start_image_from="s1")
    space.upload_fail, space.result = 1, space.clip
    m = generation.generate(ep, "s2", "huggingface_video")
    assert m["attempts"] == 2 and states(hf) == ["DONE", "RELEASED", "DONE"] and len(space.joined) == 2
    assert hf.report()["unverified_runs"]["used"] == 2


def test_quota_refusal_is_not_retried_and_blocks_later_runs(ep, space, hf):
    space.events = failed(QUOTA, "ZeroGPU quota exceeded")
    with pytest.raises(QuotaExceeded, match="Not retried"):
        image(ep)
    assert len(space.joined) == 1 and states(hf) == ["REFUSED"]
    run = read_json(hf.path)["runs"][0]
    assert run["counted_s"] == 0 and run["service_says_left_s"] == 12
    space.events = None
    with pytest.raises(QuotaExceeded, match="Not before"):
        image(ep)
    assert len(space.joined) == 1 and ep.shot("s1")["status"] == "DRAFT"
    hf.clock = lambda: dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=6)
    hf.check(95)


@pytest.mark.parametrize("error, counted, state", [
    ("You have exceeded your ZeroGPU runs limit. Subscribe", 0, "REFUSED"),
    ("No GPU was available after 60s. Subscribe to Hugging Face PRO", 0, "FAILED"),
    ("Space app has reached its GPU limit.", 0, "REFUSED"),
    ("This request was blocked by our content filter.", 95, "FAILED"),
    (None, 95, "FAILED"),
])
def test_failed_jobs_are_counted_and_never_repeated(ep, space, hf, error, counted, state):
    space.events = failed(error)
    with pytest.raises(ProviderError):
        image(ep)
    run = read_json(hf.path)["runs"][0]
    assert (run["counted_s"], run["state"], len(space.joined)) == (counted, state, 1)
    assert ep.shot("s1")["history"][-1]["event"] == "generation_failed"


def test_unclear_or_refused_submission(ep, space, hf):
    space.join = 503
    with pytest.raises(ProviderError, match="did not take"):
        image(ep)
    space.join = 500
    with pytest.raises(ProviderError, match="may still run"):
        image(ep)
    space.join = "drop"
    with pytest.raises(ProviderError, match="may still run"):
        image(ep)
    assert states(hf) == ["RELEASED", "UNKNOWN", "UNKNOWN"] and len(space.joined) == 3
    assert hf.report()["official_gpu_seconds"]["used"] == 190


def test_lost_connection_and_timeout_are_counted(ep, space, hf, root):
    space.events = [{"msg": "process_starts"}]
    with pytest.raises(ProviderError, match="closed without a result"):
        image(ep)
    cfg = registry.load_config(root)["providers"]["huggingface_image"]["options"]
    set_provider(root, "huggingface_image", options={**cfg, "timeout_s": 0})
    with pytest.raises(ProviderError, match="no result within"):
        image(ep)
    assert states(hf) == ["FAILED", "FAILED"] and len(space.joined) == 2


# The returned file must be real ------------------------------------------------------------
def test_returned_file_is_checked(ep, space, hf, tmp_path):
    bad = tmp_path / "bad.webp"
    bad.write_bytes(b"<html>busy</html>")
    space.result = bad
    with pytest.raises(ProviderError, match="not a known image"):
        image(ep)
    bad.write_bytes(space.still.read_bytes()[:300])
    with pytest.raises(ProviderError, match="damaged"):
        image(ep)
    kept = list(ep.path("generated", "s1").glob("failed-*/raw.webp"))
    assert len(kept) == 1 and ep.shot("s1")["versions"] == []  # quota was spent, so the file is kept
    space.result = space.clip
    with pytest.raises(ProviderError, match="video instead"):
        image(ep)
    assert len(space.joined) == 3


def test_download_is_repeated_without_a_new_job(ep, space, hf):
    space.download_fail = 2
    image(ep)
    assert len(space.joined) == 1 and states(hf) == ["DONE"]


def test_wrong_size_is_a_warning(ep, space, hf):
    ep.data["format"].update(width=640, height=360)
    assert any("not 640x360" in w for w in image(ep)["check"]["warnings"])


# Daily limits ---------------------------------------------------------------------------
@pytest.fixture
def ledger(root):
    now = [dt.datetime(2027, 1, 1, 12, tzinfo=dt.timezone.utc)]
    led = Ledger(root, "huggingface", clock=lambda: now[0])
    led.move = lambda **k: now.__setitem__(0, now[0] + dt.timedelta(**k))
    return led


def test_official_limit_stops_a_run_that_does_not_fit(ledger):
    for _ in range(2):
        ledger.settle(ledger.reserve(130), "DONE")
    with pytest.raises(QuotaExceeded, match="official 300"):
        ledger.reserve(41)
    ledger.reserve(40)
    assert ledger.report()["official_gpu_seconds"]["left"] == 0


def test_unverified_limit_is_named_as_such(ledger):
    for _ in range(3):
        ledger.settle(ledger.reserve(1), "DONE")
    with pytest.raises(QuotaExceeded, match="unverified"):
        ledger.reserve(1)


def test_window_opens_24_hours_after_the_first_run(ledger):
    ledger.settle(ledger.reserve(200), "DONE")
    ledger.move(hours=20)
    ledger.settle(ledger.reserve(100), "DONE")
    ledger.move(hours=3, minutes=59)
    with pytest.raises(QuotaExceeded):
        ledger.reserve(10)
    ledger.move(minutes=2)
    assert ledger.report()["official_gpu_seconds"]["used"] == 0
    ledger.reserve(300)


def test_crash_leaves_the_run_counted_and_release_does_not(ledger):
    ledger.reserve(95)  # as if the program stopped here
    assert ledger.report()["official_gpu_seconds"]["used"] == 95
    ledger.settle(ledger.reserve(95), "RELEASED")
    assert ledger.report()["official_gpu_seconds"]["used"] == 95 and ledger.report()["unverified_runs"]["used"] == 1


def test_used_up_budget_sends_nothing(ep, space, hf):
    hf.settle(hf.reserve(250), "DONE")
    with pytest.raises(QuotaExceeded, match="Not submitted"):
        image(ep)
    assert not space.headers


def test_two_reservations_at_once_cannot_pass_the_limit(ledger):
    results = []

    def go():
        try:
            results.append(ledger.reserve(200))
        except LabError:
            pass
    threads = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 1 and ledger.report()["official_gpu_seconds"]["used"] == 200


# Reserved seconds must match the formula in the Space's own code ------------------------------
@pytest.mark.parametrize("size, seconds, steps, expected", [("832x480", 3.5, 6, 46), ("1024x592", 3.5, 6, 46), ("832x480", 5, 4, 51)])
def test_wan_reservation(tmp_path, size, seconds, steps, expected):
    still = tmp_path / "s.png"
    ffmpeg("-f", "lavfi", "-i", f"testsrc=s={size}", "-frames:v", "1", str(still))
    options = {**registry.load_config(CODE_ROOT)["providers"]["huggingface_video"]["options"], "steps": steps}
    req = type("R", (), {"start_image": str(still), "duration_s": seconds})
    assert WanClip(options).reserve_seconds(req) == expected
