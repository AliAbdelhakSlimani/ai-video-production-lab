# Hugging Face ZeroGPU

Status on 1 January 2027: built and tested without generating anything. Both providers are off.

| Provider | Model | Makes | Counted per run |
|---|---|---|---|
| `huggingface_image` | FLUX.2 klein 4B, 4 steps | Stills and reference images | 95 GPU seconds |
| `huggingface_video` | Wan 2.2 14B, 6 steps | Clips up to 5 s from an approved still, 16 fps | 46 s for a 3.5 s clip at 832x480 |

Addresses, models and reviewed versions are options in `config/providers.json`.

## What happens in a run

1. Check the input, and that every picture may be sent.
2. Check the local quota, the account, and that the Space runs on ZeroGPU with the reviewed code, model and parameters.
3. Reserve the quota in `quota/huggingface.json`.
4. Upload pictures, submit the job, follow the queue.
5. Download the result, then check its real file type and decode all of it.
6. Stop at REVIEW_REQUIRED.

Steps 2 to the upload may be retried. After a job is submitted nothing is submitted again, even if the connection drops.
If a Space's code changes, runs stop until someone reads the new code and updates `reviewed_sha`.

## Daily limits

| Limit | Value | Source |
|---|---|---|
| GPU time, free account | 300 s a day | **Official**: [ZeroGPU docs](https://huggingface.co/docs/hub/spaces-zerogpu) |
| Reset | 24 h after the first GPU use | **Official**, same page |
| Buying more on a free account | Not possible | **Official**, same page |
| Runs | 3 a day | **Unverified**: a [staff forum reply](https://discuss.huggingface.co/t/175180) from April 2026. Hugging Face's code has a runs limit, without a number |
| What is charged | Full reserved time | **Assumption**. The docs do not say |

Both limits stop a run before it is submitted. A failed job counts in full unless the service says that no GPU was used.
If Hugging Face refuses for quota, runs are blocked until the time it gives. These Spaces do not report GPU seconds used,
so that field is empty and the counted seconds are shown instead. Runs made on the website are not in this ledger.
Accounts that could be charged, such as PRO or a paid organization, are refused.

Commit `quota/huggingface.json` after each run, because cloud disks are temporary.

## Create and save the token

Do this yourself. Never put the token in chat, a file or GitHub.

1. Open the [new token form](https://huggingface.co/settings/tokens/new?tokenType=fineGrained&displayName=video-lab-zerogpu). Keep the type **Fine-grained**.
2. Tick no permissions. The token only needs to say who you are. Create it and copy it.
3. In Claude, open the project's settings, then **Cloud environment**, then the gear beside the environment, then **Network secrets**.
4. Add three entries. The value is the word `Bearer`, a space, then the token.

| Host | Header |
|---|---|
| `huggingface.co` | `Authorization` |
| `black-forest-labs-flux-2-klein-4b.hf.space` | `X-HF-Authorization` |
| `zerogpu-aoti-wan2-2-fp8da-aoti-faster.hf.space` | `X-HF-Authorization` |

5. Delete the copied token from your clipboard or notes. After the prototype, delete it on the [tokens page](https://huggingface.co/settings/tokens).

The cloud proxy adds the header, so the code and Claude never see the token. `X-HF-Authorization` is the header that the official
Gradio client uses. The docs do not say if a token without permissions is enough for the quota. `probe` shows if the account is
recognised, but only the first GPU run shows if the Space recognises it. If not, use a token of type **Read**.

Test it without using quota:

```bash
python -m videolab probe huggingface_image
python scripts/check_huggingface.py
```

## What is sent, and to whom

| Data | Goes to |
|---|---|
| Prompt, settings, seed | The Space |
| Approved reference images, or the approved still | The Space, as a new PNG named `image.png` without camera data |
| For FLUX: prompt, sent images and the result | Also Black Forest Labs, at `api.bfl.ai`, for its content filter |
| The token | Hugging Face's servers. Whether a Space could read it is not documented, so the token has no permissions |

- Dialogue, scripts, names of files and other project files are not sent. Character names and descriptions are part of the prompt, so keep private facts out of them.
- The FLUX Space prints prompts to its log only if prompt rewriting is on. It is always off here, because it sends the prompt and images to another model.
- How long the Spaces or Black Forest Labs keep files is **not known**. Treat everything sent as no longer private.
- Pictures from the user, and anything made from them, are refused unless the user allows that exact file with `allow-upload`. Never allow private photos of people.

## Licences and terms

| Item | Licence or rule |
|---|---|
| FLUX.2 klein 4B | Apache 2.0. Commercial use allowed |
| Wan 2.2 14B | Apache 2.0. Its authors claim no rights to results |
| Wan speed-up (lightx2v) | Original is Apache 2.0. The copy the Space loads states no licence |
| Converted Wan weights and both Spaces' code | No licence stated. We call them and do not copy them |
| [Hugging Face terms](https://huggingface.co/terms-of-service) | You are responsible for your content, and it grants Hugging Face a licence to content you make available there |
| Content filter | The FLUX Space blocks some prompts and images. A blocked job still uses quota |

Spaces are demos. They can change, pause or disappear without notice. This is not legal advice.
