"""Command line. Run `python -m videolab --help`."""
import argparse
import json
import os
import sys
from pathlib import Path

from providers import registry

from . import approvals, assembly, generation, library, media, project, story, storyboard, workflow
from .errors import LabError
from .runtime import log, setup_logging
from .store import CODE_ROOT, read_json


def load_env(path):
    """Read KEY=VALUE lines from .env. Real environment variables win."""
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def show(x):
    print(json.dumps(x, indent=2, ensure_ascii=False, default=str))


def parser():
    p = argparse.ArgumentParser(prog="videolab", description="Video production with per-shot approval")
    p.add_argument("--root", type=Path, default=CODE_ROOT, help=argparse.SUPPRESS)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name, text, *args):
        c = sub.add_parser(name, help=text, description=text)
        for a in args:
            c.add_argument(a)
        return c

    cmd("providers", "List generation tools with cost, limits and status")
    cmd("episodes", "List episodes")
    c = cmd("new", "Create an episode", "episode")
    c.add_argument("--title", required=True)
    c.add_argument("--style")
    for o in ("--width", "--height", "--fps"):
        c.add_argument(o, type=int)
    cmd("concept", "Save a concept from a JSON file", "episode", "file")
    cmd("script", "Save a script from a JSON file", "episode", "file")
    for kind in ("character", "environment"):
        c = cmd(kind, f"Add or reuse a {kind}", "episode", "file_or_id")
        c.add_argument("--from-library", action="store_true", help="copy the library entry with this id")
        c.add_argument("--to-library", action="store_true", help="save the file to the shared library instead")
        c.add_argument("--replace", action="store_true")
    cmd("storyboard", "Draft a storyboard from the latest script", "episode")
    cmd("plan", "Create DRAFT shots from the storyboard", "episode")
    c = cmd("edit", "Change a DRAFT or REJECTED shot", "episode", "shot")
    c.add_argument("changes", help='JSON, for example \'{"camera": "low angle"}\'')
    c = cmd("generate", "Make the next version of one shot", "episode", "shot")
    c.add_argument("--provider")
    c.add_argument("--source", help="file for manual_import")
    c.add_argument("--source-note", help="which tool made the file, and its licence")
    c.add_argument("--keep-video-from", type=int, metavar="VERSION", help="keep that picture and redo the voice")
    for name in ("approve", "reject"):
        c = cmd(name, f"Record that the user said to {name} one version of one shot", "episode", "shot")
        c.add_argument("--version", type=int, required=True)
        c.add_argument("--user", required=True, help="who decided")
        c.add_argument("--words", required=True, help="the user's exact words")
        c.add_argument("--reason", default="")
    cmd("status", "Show every shot's status", "episode")
    cmd("next", "Show the next step", "episode")
    cmd("history", "Show a shot's versions and decisions", "episode", "shot")
    c = cmd("assemble", "Build the final video from approved shots", "episode")
    c.add_argument("--approved-only", action="store_true", help="make a preview without the unapproved shots")
    c.add_argument("--music", type=Path)
    c.add_argument("--music-db", type=float, default=-20.0)
    cmd("backup", "Copy media to a folder outside Git", "folder")
    cmd("restore", "Copy media back from a backup folder", "folder")
    return p


def dispatch(a):
    root = a.root.resolve()
    if a.cmd == "providers":
        return show(registry.report(root))
    if a.cmd == "episodes":
        return show(project.list_episodes(root))
    if a.cmd == "new":
        ep = project.create_episode(root, a.episode, a.title, a.style, a.width, a.height, a.fps)
        return print(f"Created {ep.dir}")
    if a.cmd in ("backup", "restore"):
        pair = (root, a.folder) if a.cmd == "backup" else (a.folder, root)
        result = media.copy_media(*pair)
        show(result)
        if result["conflicts"]:
            raise LabError("Some files differ from the ones already there. They were not overwritten.")
        return None
    ep = project.Episode(root, a.episode)
    if a.cmd == "concept":
        print(f"Saved concept v{story.save_concept(ep, read_json(a.file))}")
    elif a.cmd == "script":
        print(f"Saved script v{story.save_script(ep, read_json(a.file))}")
    elif a.cmd in ("character", "environment"):
        if a.from_library:
            item = library.use(ep, a.cmd, a.file_or_id)
        else:
            item = library.add(root, a.cmd, read_json(a.file_or_id), None if a.to_library else ep, a.replace)
        print(f"Saved {a.cmd} {item['id']}")
    elif a.cmd == "storyboard":
        print(f"Drafted {len(storyboard.draft_storyboard(ep))} panels")
    elif a.cmd == "plan":
        print(f"Created {len(storyboard.plan_shots(ep))} DRAFT shots")
    elif a.cmd == "edit":
        try:
            changes = json.loads(a.changes)
        except json.JSONDecodeError as e:
            raise LabError(f"Changes are not valid JSON: {e}") from None
        storyboard.edit_shot(ep, a.shot, **changes)
        print(f"Edited {a.shot}")
    elif a.cmd == "generate":
        m = generation.generate(ep, a.shot, a.provider, a.source, a.source_note, a.keep_video_from)
        print(f"{a.shot} v{m['version']} is REVIEW_REQUIRED: {ep.version_dir(a.shot, m['version']) / m['file']}")
        for w in m["check"]["warnings"]:
            print("Warning:", w)
        print("STOP. Ask the user to approve or reject this shot.")
    elif a.cmd in ("approve", "reject"):
        s = approvals.decide(ep, a.shot, a.version, a.cmd.upper() + ("D" if a.cmd == "approve" else "ED"), a.user, a.words, a.reason)
        print(f"{a.shot} v{a.version} is {s['status']}")
    elif a.cmd == "status":
        for s in ep.shots():
            print(f"{s['order']:>3}  {s['id']:<12} {s['status']:<16} v{s['current_version'] or '-'}  {s['action'][:60]}")
    elif a.cmd == "next":
        show(workflow.next_step(ep))
    elif a.cmd == "history":
        s = ep.shot(a.shot)
        show({"status": s["status"], "history": s["history"], "decisions": approvals.records(ep, a.shot)})
    elif a.cmd == "assemble":
        m = assembly.assemble(ep, a.music, a.music_db, a.approved_only)
        print(f"Built {ep.path('final', m['file'])} ({m['check']['duration_s']:.2f}s, {len(m['shots'])} shots)")
    return None


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        load_env(a.root / ".env")
        setup_logging(a.root.resolve(), a.verbose)
        dispatch(a)
        return 0
    except LabError as e:
        log.error("%s: %s", type(e).__name__, e)
        print(f"Error: {e}", file=sys.stderr)
        return 2
    except Exception:
        log.exception("unexpected error")
        print("Unexpected error. Details are in logs/lab.log", file=sys.stderr)
        return 1
