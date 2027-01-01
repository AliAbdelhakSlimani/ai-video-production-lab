# Test plan

Run `python -m pytest`. Tests use temporary folders and never touch real episodes.

## Automated

| Area | Checks |
|---|---|
| Approval | Stops at review. Next shot waits. A decision needs a name and words. Wrong version refused |
| Regeneration | A rejected shot regenerates alone. Old versions stay identical. Approved shots are locked |
| Assembly | Refuses DRAFT, REVIEW_REQUIRED and REJECTED. Refuses a swapped file or a hand-edited status |
| Free-only | Paid, unknown and unapproved tools are blocked, even if labelled free |
| Failures | Retries only temporary errors. A failed run changes no status. Lock and bad input are refused |
| Media | Clip and still import, speech, voice redo, backup and restore |
| Whole path | Concept to final video through the command line |
| Reference images | Same statuses and approval as shots. Unapproved, changed or disguised pictures are never used |
| Clip from a still | Needs an approved, unchanged still. The still stays identical. Each clip is its own version |
| Uploads | Only approved generated pictures are sent. The user's files need permission |
| Hugging Face | Stand-in server: checks, queue, errors, damaged files, lost connections, no second submission |
| Daily quota | Reserve, settle, refuse, 24 h window, crash, two runs at once |
| ComfyUI | Request, retry and download against a stand-in server |

## Live, without using quota

`python scripts/check_huggingface.py` checks both Spaces, and sends a test pattern through the real queue, upload and download.

## Not tested yet

| Item | How to test it |
|---|---|
| A real Hugging Face generation, the token, and what quota is really charged | The first approved run |
| Real ComfyUI and a real model | One 2-second shot on your PC |
| Windows | Run the tests there |
| Long episodes | Assemble 30 or more approved shots, and record time and memory |
| Real character consistency | Generate the same character in three shots and compare |

## Before each release

1. All tests pass.
2. Generate, reject, regenerate, approve and assemble one placeholder shot by hand.
3. `git ls-files` shows no media and no `.env`.
