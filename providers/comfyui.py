"""Runs an exported ComfyUI workflow on a server you control.

Export with "Save (API Format)". Put these tokens where the values belong:
{{PROMPT}} {{NEGATIVE}} {{SEED}} {{WIDTH}} {{HEIGHT}} {{FPS}} {{FRAMES}} {{REFERENCE_IMAGE}} {{START_IMAGE}}
"""
import ipaddress
import json
import mimetypes
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from videolab.errors import ProviderBlocked, ProviderError, TransientProviderError
from videolab.store import CODE_ROOT

from .base import Provider, Result


def fill(node, values):
    if isinstance(node, dict):
        return {k: fill(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [fill(v, values) for v in node]
    if isinstance(node, str):
        if node in values:  # the whole value is a token: keep the number type
            return values[node]
        for token, v in values.items():
            node = node.replace(token, str(v))
    return node


class ComfyUI(Provider):
    kind = "video"
    cost_class = "free"
    takes_start_image = True

    def __init__(self, options=None):
        super().__init__(options)
        self.url = os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188").rstrip("/")
        host = urllib.parse.urlparse(self.url).hostname or ""
        try:
            own = ipaddress.ip_address(host).is_private
        except ValueError:
            own = host == "localhost"
        if not own:  # a rented server could cost money
            raise ProviderBlocked(f"COMFYUI_URL must be a local or private address, not {host!r}")
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.poll_s = self.options.get("poll_s", 2)

    def _call(self, path, data=None, headers=None):
        req = urllib.request.Request(self.url + path, data=data, headers=headers or {})
        try:
            with self.http.open(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            kind = TransientProviderError if e.code >= 500 else ProviderError
            raise kind(f"ComfyUI answered {e.code}: {e.read(500).decode(errors='replace')}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise TransientProviderError(f"Cannot reach ComfyUI at {self.url}: {e}") from None

    def _workflow_path(self):
        p = Path(self.options.get("workflow", "workflows/comfyui/workflow_api.json"))
        return p if p.is_absolute() else CODE_ROOT / p

    def check(self):
        if not self._workflow_path().is_file():
            return False, f"no workflow at {self._workflow_path()}"
        try:
            self._call("/system_stats")
        except ProviderError as e:
            return False, str(e)
        return True, "ready"

    def _upload(self, path):
        mark, path = uuid.uuid4().hex, Path(path)
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = (f'--{mark}\r\nContent-Disposition: form-data; name="image"; '
                f'filename="{uuid.uuid4().hex}{path.suffix}"\r\nContent-Type: {mime}\r\n\r\n'
                ).encode() + path.read_bytes() + f"\r\n--{mark}--\r\n".encode()
        reply = self._call("/upload/image", body,
                           {"Content-Type": f"multipart/form-data; boundary={mark}"})
        return json.loads(reply)["name"]

    def generate(self, request, out_dir):
        path = self._workflow_path()
        try:
            workflow = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ProviderError(f"Cannot read the ComfyUI workflow: {e}") from None
        frames = round(request.duration_s * request.fps)
        values = {"{{PROMPT}}": request.prompt, "{{NEGATIVE}}": request.negative_prompt,
                  "{{SEED}}": request.seed, "{{WIDTH}}": request.width, "{{HEIGHT}}": request.height,
                  "{{FPS}}": request.fps, "{{FRAMES}}": frames // 4 * 4 + 1}
        if "{{REFERENCE_IMAGE}}" in json.dumps(workflow):
            if not request.reference_images:
                raise ProviderError("This workflow needs a reference image and the shot has none")
            values["{{REFERENCE_IMAGE}}"] = self._upload(request.reference_images[0])
        if request.start_image:
            if "{{START_IMAGE}}" not in json.dumps(workflow):
                raise ProviderError("This shot starts from a still, but the workflow has no {{START_IMAGE}}")
            values["{{START_IMAGE}}"] = self._upload(request.start_image)
        body = json.dumps({"prompt": fill(workflow, values)}).encode()
        job = json.loads(self._call("/prompt", body, {"Content-Type": "application/json"}))["prompt_id"]
        item = self._wait(job)
        query = urllib.parse.urlencode({k: item.get(k, "") for k in ("filename", "subfolder", "type")})
        out = out_dir / ("raw" + Path(item["filename"]).suffix.lower())
        out.write_bytes(self._call("/view?" + query))
        return Result(out, {"model": path.name, "seed": request.seed, "job": job})

    def _wait(self, job):
        end = time.monotonic() + self.options.get("timeout_s", 3600)
        while time.monotonic() < end:
            entry = json.loads(self._call(f"/history/{job}")).get(job)
            if entry:
                if entry.get("status", {}).get("status_str") == "error":
                    raise ProviderError("ComfyUI reported an error. See its console.")
                found = [i for node in entry.get("outputs", {}).values()
                         for key in ("videos", "gifs", "images") for i in node.get(key, [])
                         if i.get("type") != "temp"]
                if not found:
                    raise ProviderError("The workflow finished without saving an output")
                return found[0]
            time.sleep(self.poll_s)
        raise ProviderError("ComfyUI did not finish in time. The job may still be running there.")
