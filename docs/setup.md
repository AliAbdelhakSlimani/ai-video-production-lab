# Setup and use

## Install

**Cloud (Claude Code) or Linux:** FFmpeg and Python are already in the cloud image.

```bash
sudo apt install ffmpeg        # only if missing
pip install -r requirements.txt
cp .env.example .env
python -m pytest
```

**Windows:** not tested yet.

```powershell
winget install Gyan.FFmpeg
py -m pip install -r requirements.txt
copy .env.example .env
py -m pytest
py scripts\audit_environment.py
```

Python 3.10 or newer is required. Some FFmpeg builds lack the `flite` voice. `python -m videolab providers` tells you.

## Configure

| File | Contents |
|---|---|
| `config/project.json` | Default size, frame rate, retries, quality limits, encoding |
| `config/providers.json` | Tools, their cost, and which are enabled |
| `config/schemas/` | Rules for the JSON files |
| `.env` | Keys and local addresses. Never committed |

## Make an episode

```bash
L="python -m videolab"
$L new pilot --title "Pilot" --style "your choice, or leave out"
$L concept pilot concept.json
$L character pilot hero.json          # add --to-library to reuse it later
$L environment pilot street.json
$L script pilot script.json
$L storyboard pilot                   # then edit storyboard/storyboard.json
$L plan pilot
$L generate pilot s001                # stops for your review
$L approve pilot s001 --version 1 --user NAME --words "approve"
$L reject  pilot s001 --version 1 --user NAME --words "no" --reason "too dark"
$L status pilot
$L assemble pilot                     # refused until every shot is approved
```

Smallest useful files:

```json
{"logline": "One sentence about the story"}
```
```json
{"id": "hero", "name": "Hero", "description": "fixed visual description",
 "voice": {"voice_id": "slt", "language": "en"}}
```
```json
{"id": "street", "name": "Street", "description": "narrow street", "lighting": "evening"}
```
```json
{"scenes": [{"id": "sc1", "environment": "street", "characters": ["hero"],
  "beats": [{"action": "Hero opens a door", "duration_s": 5, "camera": "wide shot",
             "dialogue": [{"character": "hero", "line": "Hello."}]}]}]}
```

To use a clip or still made in another tool:

```bash
$L generate pilot s001 --provider manual_import --source clip.mp4 --source-note "tool and licence"
```

## Reference images and clips from stills

```bash
$L reference pilot ref-hero --character hero --view "Full body, plain background"
$L generate  pilot ref-hero           # reviewed with approve and reject, like a shot
$L edit pilot s002 '{"start_image_from": "s001"}'   # s002 starts from the approved still of s001
$L edit pilot s001 '{"in_final": false}'            # s001 stays out of the final video
```

A shot waits until every active reference of its characters and place is approved. `{"active": false}` retires a draft or rejected one.
Once approved, a reference is used in every later shot with that character or place.

## Keep media safe

Git does not store media, and cloud disks are temporary.

```bash
$L backup  /path/to/backup
$L restore /path/to/backup
```

Neither command overwrites or deletes files. Differing files are reported.
