# Architecture

Python code works on JSON files. Generation tools sit behind one small interface, and one module guards approvals.

```
concept → script → storyboard → shots (DRAFT)
                                   │ generate one shot
                                   ▼
        provider adapter → GENERATED → REVIEW_REQUIRED → you decide
                                   ▲                      │      │
                                   └───── REJECTED ◄──────┘      ▼
                                                             APPROVED → assembly → final video
```

## Modules

| Part | File | Job |
|---|---|---|
| A. Projects and episodes | `videolab/project.py` | Creates episodes and reads their files |
| B. Concept and script | `videolab/story.py` | Saves each draft as a new version |
| C. Characters and voices | `videolab/library.py` | Descriptions, reference images and voices |
| D. Environments | `videolab/library.py` | Places, lighting and reference images |
| E. Storyboard and shots | `videolab/storyboard.py` | Panels, shot plans and prompts |
| F. Generation | `videolab/generation.py`, `providers/` | Runs one tool for one shot |
| Reference images | `videolab/references.py` | Generated character and place pictures, reviewed like shots |
| Free quota | `videolab/quota.py` | Reserves each run against the daily limits |
| Uploads | `videolab/privacy.py` | Decides which pictures may leave the project |
| G. Audio and dialogue | `videolab/audio.py` | Speech for each line |
| H. Assembly and export | `videolab/assembly.py` | Joins approved clips with FFmpeg |
| I. Approval and quality | `videolab/approvals.py` | Decisions, file checks and technical warnings |

`workflow.py` names the next step, `media.py` backs up media, and `store.py` and `runtime.py` handle files, locks, logs and retries.

## Approval rules and where they are enforced

| Rule | How |
|---|---|
| Every generated shot stops for review | `generation.py` ends at REVIEW_REQUIRED and has no way to approve |
| One shot at a time | `generate` refuses while any shot in the episode waits for you |
| Only you decide | `approve` needs a version, a name and your exact words. There is no "approve all" |
| Only approved shots are assembled | Assembly gets clips only from `approved_clip()`, which needs the APPROVED status, a matching decision record and an unchanged file |
| Approved shots are not overwritten | An approved shot cannot be regenerated. You must reject it first. Each version has its own read-only folder |
| History is kept | Each version stores its prompt, seed, tool, settings, references, attempts and file hash |

**Limit:** software cannot prove who typed a command. The code demands your words, and `CLAUDE.md` tells Claude to run the command only after you answer. Check `approvals/` if you want to verify this.

Dialogue is mixed into the shot before review, so you approve picture and voice together. `--keep-video-from` redoes a voice without regenerating the picture. Music is added at assembly and is not part of a shot approval, so listen to the final file.

## Free-only rule

`providers/registry.py` checks every tool before use:

- `free`: runs if enabled.
- `free_tier`: also needs your approval recorded in the configuration.
- `paid` or unknown: refused while `free_only` is true.

Both the configuration and the adapter state a cost. The stricter one wins.

## Episode folder

```
episodes/<id>/
  episode.json    title, size, frame rate, style
  concept/        v001.json, v002.json …
  script/         v001.json …
  characters/     one file each, copied from assets/ if reused
  environments/   one file each
  storyboard/     storyboard.json
  shot_list/      one file per shot, with its status
  prompts/        prompt used for each version
  generated/      <shot>/v001/ clip, original, voice, contact sheet, metadata
  approvals/      your decisions for each shot
  audio/          music and other sound you add
  final/          final_v001.mp4 and the list of shots used
```

Git keeps the JSON files. It ignores media, model files, logs and `.env`.

## Failures

- Busy servers and lost connections are retried with growing waits. Other errors stop at once.
- A failed generation leaves the status and older versions as they were, and is noted in the shot's history.
- JSON files are replaced in one step, so a crash cannot leave half a file.
- A lock stops two programs from changing one episode together.
- Details go to `logs/lab.log` and `logs/events.jsonl`.
