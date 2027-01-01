# Generation tools

`python -m videolab providers` lists every known tool with its cost, limits, sign-in and status.

| Tool | Makes | State |
|---|---|---|
| `placeholder` | Labelled test clips | On. Tested |
| `manual_import` | Uses a clip or still you supply | On. Tested |
| `flite` | Basic English speech | On. Tested |
| `huggingface_image`, `huggingface_video` | AI stills, references and clips | Off. Tested against a stand-in server, and live without the GPU. See [huggingface.md](huggingface.md) |
| `comfyui` | Images or video from a local ComfyUI | Off. Tested only against a stand-in server |

## Connect ComfyUI on your computer

1. Install ComfyUI and a model. Check the download size first.
2. Build a workflow that works, then export it in API format to `workflows/comfyui/workflow_api.json`.
3. Replace its values with tokens: `{{PROMPT}}`, `{{NEGATIVE}}`, `{{SEED}}`, `{{WIDTH}}`, `{{HEIGHT}}`, `{{FPS}}`, `{{FRAMES}}`, `{{REFERENCE_IMAGE}}`, `{{START_IMAGE}}`.
4. Set `enabled` to true for `comfyui` in `config/providers.json`.
5. Run this repository **on the same computer or network**. The adapter refuses public addresses, because a rented server could cost money.

`{{FRAMES}}` is rounded to 4n+1, which Wan models expect.

## Commands

`python -m videolab probe NAME` tests a connection and never generates. `python -m videolab quota huggingface` shows what is left today.

## Add another tool

1. Create a class in `providers/` based on `Provider` in `providers/base.py`. Set `kind` and an honest `cost_class`, and write `generate()`.
2. Raise `TransientProviderError` only when a retry is safe. If a retry could spend credits twice, raise `ProviderError`.
3. Add it to `config/providers.json`, disabled, with cost, limits and sign-in.
4. Get the user's approval before enabling it.

Nothing else changes. Keys come from environment variables and never go into `metadata`.
