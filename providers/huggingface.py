"""Hugging Face ZeroGPU Spaces: FLUX.2 klein 4B for stills, Wan 2.2 14B for clips.

Uses the Gradio queue API, the one that the official gradio_client uses. The simpler
/call API hides the reason of a failure, so a used-up quota could not be recognised.

No token is read or sent here. The cloud environment's proxy adds it to requests
to these hosts, so this code never sees it. See docs/huggingface.md.

Order of a run: check account, Space and parameters; reserve quota; upload; submit;
follow the job; download; check the file. Only steps before "submit" may be retried.
"""
import datetime as dt
import json
import math
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from videolab.errors import LabError, ProviderBlocked, ProviderError, QuotaExceeded, TransientProviderError
from videolab.quota import Ledger
from videolab.runtime import ffmpeg, log, probe
from videolab.store import sha256

from .base import Provider, Result

LOOPBACK = {"127.0.0.1", "localhost"}
QUOTA_WORDS = re.compile(r"exceeded your .*(quota|runs limit)|quota exceeded|pending credits", re.I | re.S)
NO_TOKEN_WORDS = re.compile(r"Space app has reached its GPU limit|Authenticate with a Hugging Face token", re.I)
NO_GPU_WORDS = re.compile(r"queue timeout|no GPU (is|was|were)|illegal duration|larger than the maximum allowed", re.I)
TRY_AGAIN = re.compile(r"Try again in (?:(\d+) days?, )?(\d+):(\d\d):(\d\d)", re.I)


class NotAccepted(ProviderError):
    """The Space refused the job before it entered the queue."""


class _SameHostOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlparse(newurl).netloc != urllib.parse.urlparse(req.full_url).netloc:
            raise ProviderError("The server redirected to another host. Not followed.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _host(url, suffix):
    p = urllib.parse.urlparse(url.rstrip("/"))
    local = p.scheme == "http" and p.hostname in LOOPBACK  # only for tests
    if not local and not (p.scheme == "https" and (p.hostname or "").endswith(suffix)):
        raise ProviderBlocked(f"{url} is not an https address on {suffix}")
    return url.rstrip("/"), local


class ZeroGPUSpace(Provider):
    kind = "video"
    cost_class = "free_tier"
    params = ()  # names in the order that the endpoint takes them

    def __init__(self, options=None):
        super().__init__(options)
        o = self.options
        for k in ("space", "host", "endpoint", "model", "reviewed_sha"):
            if not o.get(k):
                raise LabError(f"The Hugging Face provider needs the option {k!r} in config/providers.json")
        self.host, local = _host(o["host"], ".hf.space")
        self.hub, _ = _host(o.get("hub", "https://huggingface.co"), "huggingface.co")
        handlers = [_SameHostOnly()] + ([urllib.request.ProxyHandler({})] if local else [])
        self.http = urllib.request.build_opener(*handlers)
        self.timeout_s, self.read_s = o.get("timeout_s", 900), o.get("read_timeout_s", 60)
        self.max_bytes = o.get("max_download_mb", 200) * 1024 * 1024

    # To be filled in per Space ----------------------------------------------------
    def validate(self, request):
        """Raise ProviderError if the Space would not accept this request."""

    def reserve_seconds(self, request):
        raise NotImplementedError

    def build(self, request, uploaded, defaults):
        """Return {parameter: value}. Keys must equal self.params."""
        raise NotImplementedError

    def check_media(self, path, request):
        """Raise ProviderError if the file is unusable. Return warnings."""
        raise NotImplementedError

    # HTTP -------------------------------------------------------------------------
    def _open(self, url, body=None, headers=None):
        req = urllib.request.Request(url, data=body, headers={"User-Agent": "videolab", **(headers or {})})
        return self.http.open(req, timeout=self.read_s)

    def _get(self, url, allow=()):
        """A harmless read. Returns parsed JSON, or the status code if it is in allow."""
        try:
            with self._open(url) as r:
                return json.loads(r.read(20_000_000))
        except urllib.error.HTTPError as e:
            if e.code in allow:
                return e.code
            kind = TransientProviderError if e.code >= 500 or e.code == 429 else ProviderError
            raise kind(f"{url} answered {e.code}") from None
        except (OSError, ValueError) as e:
            raise TransientProviderError(f"Cannot read {url}: {e}") from None

    # Checks that use no GPU ---------------------------------------------------------
    def check_account(self):
        """A valid token, on a free account. A paid account could be charged beyond its quota."""
        who = self._get(f"{self.hub}/api/whoami-v2", allow=(401, 403))
        if isinstance(who, int):
            raise ProviderBlocked("Hugging Face does not see a valid token. Save it as Network secrets: docs/huggingface.md")
        paid_org = any(o.get("plan") or o.get("isEnterprise") for o in who.get("orgs") or [])
        if who.get("type") != "user" or who.get("isPro") is not False or paid_org:
            raise ProviderBlocked("This Hugging Face account can spend money beyond its quota, or that cannot be ruled out. "
                                  "The free-only rule stops here.")

    def check_space(self):
        """The Space runs, and is still the code that was reviewed. Returns the parameters' defaults."""
        o = self.options
        info = self._get(f"{self.hub}/api/spaces/{o['space']}")
        run = info.get("runtime") or {}
        if run.get("stage") != "RUNNING":
            raise TransientProviderError(f"{o['space']} is {run.get('stage')}, not RUNNING")
        hardware = (run.get("hardware") or {}).get("current") or ""
        if not hardware.startswith("zero"):
            raise ProviderBlocked(f"{o['space']} now runs on {hardware or 'unknown hardware'}, not ZeroGPU")
        running = run.get("sha") or info.get("sha")
        if running != o["reviewed_sha"]:
            raise ProviderBlocked(f"{o['space']} changed since it was reviewed ({str(running)[:8]}, not {o['reviewed_sha'][:8]}). "
                                  "Read its code again, then update reviewed_sha in config/providers.json")
        if o["model"] not in info.get("models", []):
            raise ProviderBlocked(f"{o['space']} no longer lists the model {o['model']}")
        api = self._get(f"{self.host}/gradio_api/info")
        found = api.get("named_endpoints", {}).get(o["endpoint"])
        if not found:
            raise ProviderBlocked(f"{o['space']} has no endpoint {o['endpoint']}")
        names = tuple(p["parameter_name"] for p in found["parameters"])
        if names != self.params:
            raise ProviderBlocked(f"{o['endpoint']} takes other parameters than expected: {', '.join(names)}")
        return {p["parameter_name"]: p.get("parameter_default") for p in found["parameters"]}

    def function_index(self, endpoint):
        config = self._get(f"{self.host}/config")
        found = [d["id"] for d in config.get("dependencies", []) if d.get("api_name") == endpoint.lstrip("/")]
        if len(found) != 1:
            raise ProviderBlocked(f"{endpoint} is not in the Space's configuration")
        return found[0]

    def check(self):
        try:
            self.check_space()
            self.function_index(self.options["endpoint"])
        except ProviderError as e:
            return False, str(e)
        except ProviderBlocked as e:
            return False, str(e)
        try:
            self.check_account()
            q = self.ledger().report()
        except LabError as e:
            return False, f"The Space is running and matches the reviewed version. {e}"
        return True, (f"ready. Official quota left: {q['official_gpu_seconds']['left']} s. "
                      f"Unverified run limit left: {q['unverified_runs']['left']}")

    def ledger(self):
        return Ledger(self.root, self.options.get("quota", "huggingface"))

    # One run ----------------------------------------------------------------------
    def generate(self, request, out_dir):
        self.validate(request)
        for f in self.files_to_send(request):
            if sha256(f) not in request.cleared:
                raise ProviderBlocked(f"{Path(f).name} was not cleared for upload")
        ledger, seconds = self.ledger(), self.reserve_seconds(request)
        ledger.check(seconds)
        self.check_account()
        defaults = self.check_space()
        index = self.function_index(self.options["endpoint"])
        run = ledger.reserve(seconds, space=self.options["space"], item=request.shot_id, version=request.version)
        sent = []
        try:
            uploaded = [self.upload(f, out_dir, sent) for f in self.files_to_send(request)]
            values = self.build(request, uploaded, defaults)
            if tuple(values) != self.params:
                raise ProviderError("The adapter built the wrong parameters")
            started, session = time.monotonic(), uuid.uuid4().hex[:12]
            job = self.submit(index, list(values.values()), session)
        except LabError as e:
            # submit() raises SubmitUnclear when the job may have been accepted.
            unclear = isinstance(e, SubmitUnclear)
            ledger.settle(run, "UNKNOWN" if unclear else "RELEASED", error=str(e)[:300])
            raise
        except BaseException as e:
            ledger.settle(run, "UNKNOWN", error=type(e).__name__)
            raise
        ledger.settle(run, "ACCEPTED", job=job)
        log.info("accepted by %s as job %s, %s GPU seconds reserved", self.options["space"], job, seconds)
        # From here on nothing is ever submitted again for this request.
        try:
            output, facts = self.follow(job, session)
            raw = self.download(output, out_dir)
            warnings = self.check_media(raw, request)
        except _Failed as e:
            raise self._settle_failure(ledger, run, e, time.monotonic() - started) from None
        except BaseException as e:
            ledger.settle(run, "FAILED" if isinstance(e, LabError) else "UNKNOWN", error=str(e)[:300] or type(e).__name__,
                          wall_s=round(time.monotonic() - started, 1))
            raise
        facts["wall_s"] = round(time.monotonic() - started, 1)
        ledger.settle(run, "DONE", **facts)
        shown = {k: v for k, v in values.items() if k not in ("prompt", "negative_prompt") and not isinstance(v, (dict, list))}
        return Result(raw, {
            "service": "Hugging Face ZeroGPU", "space": self.options["space"], "space_sha": self.options["reviewed_sha"],
            "model": self.options["model"], "endpoint": self.options["endpoint"], "parameters": shown, "seed": request.seed,
            "negative_prompt_sent": values.get("negative_prompt"), "job": job, "quota_run": run,
            "gpu_seconds_counted": seconds, "gpu_seconds_reported": None,  # these Spaces do not report it
            **facts, "sent_to_service": sent, "warnings": warnings})

    def _settle_failure(self, ledger, run, e, wall):
        facts = {"error": str(e)[:300], "wall_s": round(wall, 1)}
        if NO_TOKEN_WORDS.search(str(e)):
            ledger.settle(run, "REFUSED", **facts)
            return ProviderError(f"The Space did not recognise the Hugging Face account: {e}. Check the Network secret "
                                 f"for {urllib.parse.urlparse(self.host).hostname}. Not retried.")
        if QUOTA_WORDS.search(str(e)):
            m = TRY_AGAIN.search(str(e))
            wait = m and dt.timedelta(days=int(m[1] or 0), hours=int(m[2]), minutes=int(m[3]), seconds=int(m[4]))
            left = re.search(r"vs\. (\d+)s left", str(e))
            until = ledger.clock() + wait if wait else ledger.window_end() or ledger.clock() + ledger.window
            ledger.settle(run, "REFUSED", blocked_until=until, service_says_left_s=left and int(left[1]), **facts)
            return QuotaExceeded(f"Hugging Face refused the run: {e}. Not retried. Blocked here until {until:%Y-%m-%d %H:%M} UTC.")
        if NO_GPU_WORDS.search(str(e)):
            ledger.settle(run, "FAILED", counted_s=0, **facts)  # no GPU time, but it may count as a run
        else:
            ledger.settle(run, "FAILED", **facts)
        return ProviderError(f"{self.options['space']} failed: {e}. Not retried, because it may have used quota.")

    def upload(self, path, out_dir, sent):
        """Send a fresh PNG copy without camera data or the original file name."""
        tmp = out_dir / f"send-{uuid.uuid4().hex[:8]}.png"
        try:
            ffmpeg("-i", str(path), "-map_metadata", "-1", "-frames:v", "1", str(tmp))
            mark = uuid.uuid4().hex
            body = (f'--{mark}\r\nContent-Disposition: form-data; name="files"; filename="image.png"\r\n'
                    "Content-Type: image/png\r\n\r\n").encode() + tmp.read_bytes() + f"\r\n--{mark}--\r\n".encode()
            size, digest = tmp.stat().st_size, sha256(tmp)
        finally:
            tmp.unlink(missing_ok=True)
        try:
            with self._open(f"{self.host}/gradio_api/upload", body,
                            {"Content-Type": f"multipart/form-data; boundary={mark}"}) as r:
                remote = json.loads(r.read(100_000))[0]
        except urllib.error.HTTPError as e:
            raise (TransientProviderError if e.code >= 500 else ProviderError)(f"Upload answered {e.code}") from None
        except (OSError, ValueError, LookupError, TypeError) as e:
            raise TransientProviderError(f"Upload failed: {e}") from None
        sent.append({"source_sha256": sha256(path), "sent_sha256": digest, "bytes": size})
        return {"path": remote, "orig_name": "image.png", "mime_type": "image/png", "size": size,
                "meta": {"_type": "gradio.FileData"}}

    def submit(self, index, data, session):
        body = json.dumps({"data": data, "fn_index": index, "session_hash": session, "trigger_id": None}).encode()
        try:
            with self._open(f"{self.host}/gradio_api/queue/join", body, {"Content-Type": "application/json"}) as r:
                return json.loads(r.read(100_000))["event_id"]
        except urllib.error.HTTPError as e:
            if e.code < 500 or e.code == 503:  # Gradio uses these to refuse a job, for example when the queue is full
                raise NotAccepted(f"{self.options['space']} did not take the job ({e.code}). Try again later.") from None
            raise SubmitUnclear(f"{self.options['space']} answered {e.code}. The job may still run, so it is not repeated.") from None
        except (OSError, ValueError, LookupError, TypeError) as e:
            raise SubmitUnclear(f"No clear answer when submitting ({e}). The job may still run, so it is not repeated.") from None

    def follow(self, job, session):
        """Listen until the job ends. Closing the connection early makes Gradio drop the job."""
        end, facts = time.monotonic() + self.timeout_s, {"queue_position_max": None, "service_duration_s": None}
        try:
            with self._open(f"{self.host}/gradio_api/queue/data?session_hash={session}", headers={"Accept": "text/event-stream"}) as r:
                for line in r:  # a heartbeat arrives every 15 seconds, so a dead connection is noticed
                    if time.monotonic() > end:
                        raise _Failed(f"no result within {self.timeout_s} s")
                    if not line.startswith(b"data:"):
                        continue
                    m = json.loads(line[5:])
                    if m.get("event_id") not in (None, job):
                        continue
                    kind = m.get("msg")
                    if kind == "estimation" and m.get("rank") is not None:
                        facts["queue_position_max"] = max(facts["queue_position_max"] or 0, m["rank"] + 1)
                        log.info("job %s is number %d in the queue", job, m["rank"] + 1)
                    elif kind in ("process_starts", "log"):
                        log.info("job %s: %s %s", job, kind, m.get("log") or "")
                    elif kind in ("unexpected_error", "server_stopped"):
                        raise _Failed(m.get("message") or kind)
                    elif kind == "process_completed":
                        out = m.get("output") or {}
                        facts["service_duration_s"] = out.get("duration") if m.get("success") else None
                        if not m.get("success") or out.get("error"):
                            raise _Failed(": ".join(str(x) for x in (out.get("title"), out.get("error")) if x) or "no reason given")
                        if not out.get("data"):
                            raise _Failed("it finished without an output")
                        return out["data"], facts
        except (OSError, ValueError) as e:
            raise _Failed(f"lost the connection to job {job} ({e})") from None
        raise _Failed(f"the connection to job {job} closed without a result")

    def download(self, output, out_dir):
        item = output[0]
        if isinstance(item, dict) and isinstance(item.get("video"), dict):
            item = item["video"]
        if not isinstance(item, dict) or not item.get("path"):
            raise ProviderError("The Space returned no file")
        # The address is built from our own host. A URL in the answer is not trusted.
        url = f"{self.host}/gradio_api/file={urllib.parse.quote(item['path'])}"
        part = out_dir / "download.part"
        for left in (2, 1, 0):  # reading the finished file again costs no quota
            try:
                with self._open(url) as r, open(part, "wb") as f:
                    shutil.copyfileobj(_Limited(r, self.max_bytes), f)
                    if r.headers.get("Content-Length") and int(r.headers["Content-Length"]) != f.tell():
                        raise OSError("the file arrived incomplete")
                break
            except OSError as e:  # includes HTTPError
                if not left:
                    raise ProviderError(f"The result could not be downloaded: {e}") from None
                time.sleep(self.options.get("download_wait_s", 2))
        suffix = _real_type(part)
        if not suffix:
            part.unlink()
            raise ProviderError("The Space returned something that is not a known image or video")
        return part.rename(out_dir / ("raw" + suffix))


class SubmitUnclear(ProviderError):
    """We cannot tell if the job was accepted."""


class _Failed(Exception):
    """An accepted job ended without a usable result."""


class _Limited:
    def __init__(self, stream, limit):
        self.stream, self.left = stream, limit

    def read(self, n):
        block = self.stream.read(n)
        self.left -= len(block)
        if self.left < 0:
            raise ProviderError("The result is larger than max_download_mb")
        return block


def _real_type(path):
    """From the first bytes, because names and headers can be wrong."""
    with open(path, "rb") as f:
        head = f.read(16)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head[4:8] == b"ftyp":
        return ".mp4"
    return None


def _decode(path):
    try:
        ffmpeg("-xerror", "-i", str(path), "-map", "0:v:0", "-f", "null", "-")
        return probe(path)
    except LabError as e:
        raise ProviderError(f"The returned file is damaged: {e}") from None


class KleinImage(ZeroGPUSpace):
    """FLUX.2 klein 4B: text and up to four reference images to one still."""
    makes = ("image",)
    params = ("prompt", "input_images", "mode_choice", "seed", "randomize_seed", "width", "height",
              "num_inference_steps", "guidance_scale", "prompt_upsampling")
    SECONDS = 95  # fixed in the Space's code: @spaces.GPU(duration=95)

    def files_to_send(self, request):
        return list(request.reference_images)

    def validate(self, r):
        if r.start_image:
            raise ProviderError("This makes stills. Use the video provider for a clip that starts from a still.")
        if not r.prompt.strip():
            raise ProviderError("The prompt is empty")
        if len(r.reference_images) > 4:
            raise ProviderError(f"FLUX.2 klein takes 4 reference images at most, and this shot has {len(r.reference_images)}")
        self.size(r)

    def size(self, r):
        """The episode's shape, at most 1024 on the long side, in steps of 8."""
        k = min(1, 1024 / max(r.width, r.height))
        w, h = (round(x * k / 8) * 8 for x in (r.width, r.height))
        if min(w, h) < 256:
            raise ProviderError(f"{r.width}x{r.height} is too small or too narrow for FLUX.2 klein")
        return w, h

    def reserve_seconds(self, r):
        return self.SECONDS

    def build(self, r, uploaded, defaults):
        w, h = self.size(r)
        return {"prompt": r.prompt, "input_images": [{"image": u, "caption": None} for u in uploaded],
                "mode_choice": "Distilled (4 steps)", "seed": r.seed, "randomize_seed": False, "width": w, "height": h,
                "num_inference_steps": 4, "guidance_scale": 1.0,
                "prompt_upsampling": False}  # True would send the prompt and images to another company's model

    def check_media(self, path, r):
        if path.suffix == ".mp4":
            raise ProviderError("The Space returned a video instead of an image")
        info, (w, h) = _decode(path), self.size(r)
        warnings = [] if (info["width"], info["height"]) == (w, h) else [
            f"The image is {info['width']}x{info['height']}, not {w}x{h} as asked"]
        if r.negative_prompt:
            warnings.append("FLUX.2 klein has no negative prompt, so it was not used")
        return warnings


class WanClip(ZeroGPUSpace):
    """Wan 2.2 14B image-to-video: one approved still to a clip of up to 5 seconds at 16 fps."""
    makes = ("video",)
    takes_start_image = True
    params = ("input_image", "prompt", "steps", "negative_prompt", "duration_seconds", "guidance_scale",
              "guidance_scale_2", "seed", "randomize_seed")
    FPS = 16

    def files_to_send(self, request):
        return [request.start_image] if request.start_image else []

    def validate(self, r):
        if r.want == "image":
            raise ProviderError("This makes clips, not images")
        if not r.start_image:
            raise ProviderError("Wan needs a first frame. Set start_image_from to a shot with an approved still.")
        if not r.prompt.strip():
            raise ProviderError("The prompt is empty")
        if not 0.5 <= r.duration_s <= 5:
            raise ProviderError(f"Wan makes clips of 0.5 to 5 seconds, and this shot is {r.duration_s} s")
        if not 1 <= self.steps() <= 8:
            raise ProviderError("steps must be 1 to 8. The Space's speed-up is made for 4 to 8.")

    def steps(self):
        return self.options.get("steps", 6)

    @staticmethod
    def size(w, h):
        """The size the Space will use. Same rule as resize_image() in its code."""
        if w == h:
            return 640, 640
        ratio = w / h
        if ratio > 832 / 480:
            tw, th = 832, 480
        elif ratio < 480 / 832:
            tw, th = 480, 832
        elif w > h:
            tw, th = 832, round(832 / ratio)
        else:
            tw, th = round(832 * ratio), 832
        return tuple(max(480, min(832, round(x / 16) * 16)) for x in (tw, th))

    def frames(self, r):
        return 1 + min(80, max(8, round(r.duration_s * self.FPS)))

    def reserve_seconds(self, r):
        """Same formula as get_duration() in the Space's code, rounded up."""
        info = probe(r.start_image)
        w, h = self.size(info["width"], info["height"])
        factor = self.frames(r) * w * h / (81 * 832 * 624)
        return math.ceil(10 + self.steps() * 15 * factor ** 1.5)

    def build(self, r, uploaded, defaults):
        return {"input_image": uploaded[0], "prompt": r.prompt, "steps": self.steps(),
                "negative_prompt": r.negative_prompt or defaults.get("negative_prompt") or "",
                "duration_seconds": r.duration_s, "guidance_scale": 1, "guidance_scale_2": 1,
                "seed": r.seed, "randomize_seed": False}

    def check_media(self, path, r):
        if path.suffix != ".mp4":
            raise ProviderError("The Space returned an image instead of a video")
        info = _decode(path)
        if not info["has_video"] or not info["duration_s"]:
            raise ProviderError("The returned video has no picture or no length")
        expected = self.frames(r) / self.FPS
        return [] if abs(info["duration_s"] - expected) <= 0.25 else [
            f"The clip is {info['duration_s']:.2f} s, not {expected:.2f} s as asked"]
