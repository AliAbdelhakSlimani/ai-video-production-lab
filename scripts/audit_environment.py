"""Report what this machine can do. Standard library only, sends nothing anywhere.

Run it in the cloud and on your own computer:  python scripts/audit_environment.py
Add --network to also test whether the sites in HOSTS answer.
"""
import argparse
import ctypes
import json
import os
import platform
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

TOOLS = ["python3", "git", "git-lfs", "gh", "ffmpeg", "ffprobe", "node", "docker", "blender",
         "espeak-ng", "piper", "sox", "ollama", "google-chrome", "nvidia-smi"]
HOSTS = ["github.com", "pypi.org", "huggingface.co", "www.kaggle.com", "image.pollinations.ai"]


def out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ram_gb():
    if hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
        return round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30, 1)
    if platform.system() == "Windows":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "free", "tp", "fp", "tv", "fv", "ex")]
        s = Status(length=ctypes.sizeof(Status))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
        return round(s.total / 2**30, 1)
    return None


def reach(host):
    try:
        urllib.request.urlopen(urllib.request.Request(f"https://{host}", method="HEAD"), timeout=10)
        return "reachable"
    except urllib.error.HTTPError as e:
        return f"reachable (HTTP {e.code})"
    except Exception as e:
        return f"blocked or down: {e}"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--network", action="store_true")
    a = p.parse_args()
    filters = out(["ffmpeg", "-hide_banner", "-filters"])
    encoders = out(["ffmpeg", "-hide_banner", "-encoders"])
    report = {
        "os": platform.platform(), "python": platform.python_version(), "cpu_cores": os.cpu_count(),
        "ram_gb": ram_gb(), "disk_free_gb": round(shutil.disk_usage(Path.cwd()).free / 2**30, 1),
        "nvidia_gpu": out(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"]) or None,
        "tools": {t: shutil.which(t) for t in TOOLS},
        "ffmpeg": {n: f" {n} " in filters for n in ("drawtext", "flite", "zoompan", "loudnorm", "subtitles")}
        | {"libx264": "libx264" in encoders, "h264_nvenc_compiled_in": "h264_nvenc" in encoders},
    }
    if a.network:
        report["network"] = {h: reach(h) for h in HOSTS}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
