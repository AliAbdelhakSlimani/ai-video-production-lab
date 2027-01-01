"""Live test of the Hugging Face connection that uses no GPU quota.

Calls two helper functions of the FLUX.2 klein Space that run on its CPU. They go
through the same upload, queue, follow and download code as a real run. The only
file sent is a test pattern made here. It never calls the generation endpoints.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from providers import registry  # noqa: E402
from providers.huggingface import KleinImage, WanClip, _Failed  # noqa: E402
from videolab.runtime import ffmpeg  # noqa: E402
from videolab.store import CODE_ROOT, sha256  # noqa: E402

CPU_ONLY = {"/update_steps_from_mode", "/update_dimensions_from_image"}


def call(space, endpoint, data, session):
    assert endpoint in CPU_ONLY
    job = space.submit(space.function_index(endpoint), data, session)
    return space.follow(job, session)


def main():
    options = {n: e.get("options") for n, e in registry.load_config(CODE_ROOT)["providers"].items()}
    klein, wan = KleinImage(options["huggingface_image"]), WanClip(options["huggingface_video"])
    for s in (klein, wan):
        s.check_space()
        print("OK  running, reviewed version, parameters match:", s.options["space"])
    data, facts = call(klein, "/update_steps_from_mode", ["Distilled (4 steps)"], "videolabt1")
    print("OK  queue and result:", data, facts)
    try:
        call(klein, "/update_steps_from_mode", ["no such mode"], "videolabt2")
        print("FAILED  an error was reported as a success")
        return 1
    except _Failed as e:
        print("OK  a failed job is reported as failed:", e)
    with tempfile.TemporaryDirectory() as d:
        d, sent = Path(d), []
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=640x360", "-frames:v", "1", str(d / "pattern.png"))
        up = klein.upload(d / "pattern.png", d, sent)
        size, _ = call(klein, "/update_dimensions_from_image", [[{"image": up, "caption": None}]], "videolabt3")
        print("OK  upload in the format of reference images, size read back:", size)
        back = klein.download([up], d)
        print("OK  download, identical:", sha256(back) == sent[0]["sent_sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
