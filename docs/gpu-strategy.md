# Free GPU generation: strategy and prototype plan

Researched on 2027-01-01. Nothing has been downloaded, no account created and no GPU job started. Times marked *estimate* are not measurements.

## Recommendation

1. **Prototype on Hugging Face ZeroGPU.** It is free, needs no card or model download, and already hosts suitable models. Its limits are small: 5 GPU minutes a day and, by the last staff statement found, 3 runs a day. That suits a prototype, not an episode.
2. **Use your own PC for production if its GPU has 8 GB or more.** It is the only free option here without a quota. The PC has not been checked yet.
3. **If the PC is not suitable, use a Google Colab notebook that you start yourself.** It is free, but Google publishes no quota and does not guarantee a GPU.
4. **Do not use Kaggle for this.** Its rules and staff statements are against it.

No free service found here supports steady, unattended episode production.

## Kaggle

It works technically, but Kaggle's rules and staff statements are against this use.

| Topic | Finding |
|---|---|
| Staff notice, December 2026 | Names "image generation services" among workloads that "may be stopped or result in account action" ([source](https://www.kaggle.com/discussions/product-feedback/766456)) |
| Acceptable use | Bars "activity unrelated to ML data science" ([policy](https://www.kaggle.com/aup)) |
| Terms | Limit use to "internal, personal, non-commercial use" ([terms](https://www.kaggle.com/terms)) |
| GPU | Two T4 cards, 16 GB each, not combined. The P100 was [retired in September 2026](https://fastero.com/blog/kaggle-gpu) |
| Quota | [About 30 GPU hours a week](https://www.kaggle.com/docs/efficient-gpu-usage.md), [12-hour sessions](https://www.kaggle.com/docs/notebooks.md) |
| Waiting | Users in the same thread report queues above 2,000 and runs waiting for days |
| Account | One per person, with [phone verification](https://fastero.com/blog/kaggle-gpu) for GPU and internet |
| ComfyUI | Runs there, [according to users](https://dev.to/furkangozukara/free-gpu-for-comfyui-on-kaggle-2026-rules-setup-speeds-3jk4) |
| Safe connection | The [official command line tool](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md) can push a private notebook, run it and fetch its output, so no tunnel would be needed |

A private test might go unnoticed, but a production pipeline would put your account at risk.

## Free GPU options compared

| Service | GPU | Free amount | Needs | Verdict |
|---|---|---|---|---|
| [Hugging Face ZeroGPU](https://huggingface.co/docs/hub/spaces-zerogpu) | 48 GB share of an RTX Pro 6000 | 5 min a day. [3 runs a day](https://discuss.huggingface.co/t/free-account-zerogpu-quota-issue/175180) per staff in April 2026 | Free account | **Prototype** |
| Your PC | Unknown | Unlimited | A suitable GPU | **Production, if it fits** |
| [Google Colab free](https://research.google.com/colaboratory/faq.html) | T4, 16 GB, when available | Not published. 12 h maximum session | Google account | **Fallback** |
| Kaggle | 2 × T4 | About 30 h a week | Account and phone | Against its rules |
| [Modal](https://modal.com/pricing.md) | T4 to A100 and above | $30 of use a month, about 50 T4 hours | [A payment card](https://www.techtipseasy.com/modal-free-gpu-hours/) | Against your rule unless you decide otherwise. Extra use is billed unless a budget is set |
| [Paperspace free](https://fastero.com/blog/free-gpu) | M4000, 8 GB | Queue, 6 h sessions | Account | GPU too old for current ComfyUI requirements |
| [Lightning AI](https://fastero.com/blog/kaggle-alternatives) | None free since December 2026 | None | | Ruled out |
| [SageMaker Studio Lab](https://fastero.com/blog/kaggle-alternatives) | | Closed to new users | | Ruled out |
| [Google Cloud trial](https://fastero.com/blog/free-gpu) | Blocked on the trial | $300 credit | Billing account | Ruled out |

**Colab rule to respect:** free runtimes may be stopped for remote shells or for working mainly through a web interface. The FAQ names content generation through a web interface as a common cause. So ComfyUI's browser page must not be used there. A notebook that you open and run avoids that. Google's [Colab command line tool](https://github.com/googlecolab/google-colab-cli) is made for agents, but its sign-in asks for broad Google Cloud permission, and its own notes say most accounts get only a CPU. It is not part of this plan.

## Models

All sizes are from the model pages.

### Images

| Model | Licence | Download | GPU memory | Speed | Use |
|---|---|---|---|---|---|
| **[FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B)** | Apache 2.0 | [4.07 GB](https://huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8/tree/main) + encoder [3.85 or 8.04 GB](https://huggingface.co/Comfy-Org/flux2-klein-4B/tree/main/split_files/text_encoders) + VAE [0.34 GB](https://huggingface.co/Comfy-Org/flux2-dev/tree/main/split_files/vae) = **8.3 to 12.5 GB** | 8.4 to 13 GB | [2.9 s](https://vramready.com/guides/flux-2-klein-rtx-5060-ti/) on an RTX 5060 Ti | **First choice.** Creates and edits, and takes [up to 4 reference images](https://graydient.ai/blog/flux-2-klein-guide) |
| [Z-Image-Turbo](https://docs.comfy.org/tutorials/image/z-image/z-image-turbo) | [Apache 2.0](https://huggingface.co/unsloth/Z-Image-Turbo-ComfyUI) | Not confirmed. Its encoder alone is about 8 GB | Up to 16 GB | Not measured | Realistic stills. No reference-image editing found |
| [Qwen-Image-Edit-2511](https://huggingface.co/Qwen/Qwen-Image-Edit-2511) | Apache 2.0 | Large: 20B parameters | Too heavy for a T4 without strong compression | Not measured | Backup if klein loses the character |

FLUX.2 klein **9B** has a non-commercial licence, so it is excluded.

### Video

| Model | Licence | Download | GPU memory | Speed | Quality |
|---|---|---|---|---|---|
| **[Wan 2.2 14B image-to-video, 4 to 6 steps](https://huggingface.co/spaces/zerogpu-aoti/wan2-2-fp8da-aoti-faster)** | Apache 2.0 ([base](https://docs.comfy.org/tutorials/video/wan/wan2_2), [speed-up](https://huggingface.co/lightx2v/Wan2.1-I2V-14B-480P-StepDistill-CfgDistill-Lightx2v)) | **None on ZeroGPU.** At home: 28.6 GB for the two model parts, plus encoder and VAE | 48 GB on ZeroGPU | 46 to 51 GPU seconds reserved per clip | Strongest here. 832×480, 16 fps, up to 5 s |
| **[Wan 2.2 5B](https://docs.comfy.org/tutorials/video/wan/wan2_2)** | Apache 2.0 | [10](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/tree/main/split_files/diffusion_models) + [6.74](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/tree/main/split_files/text_encoders) + [1.41](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/tree/main/split_files/vae) = **18.2 GB** | 8 GB with offloading | [25 to 35 min](https://aifilm.shorttalesforyou.com/wan-2-2-comfyui-kaggle-free-ai-video/) per 5 s clip on a T4, per one user | 1280×704, 24 fps. More errors in motion than 14B is likely |
| [Wan 2.2 5B Turbo, 4 steps](https://huggingface.co/hum-ma/Wan2.2-TI2V-5B-Turbo-GGUF) | Apache 2.0 on that page. The [original page](https://huggingface.co/quanhaol/Wan2.2-TI2V-5B-Turbo) states none | 3.44 to 5.4 + 6.74 + 1.41 = **11.6 to 13.6 GB** | 8 GB or less | 5 to 10 min on a T4 (*estimate*) | Faster, simpler motion likely |
| [LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5) | Free below $10M yearly revenue. Not a standard open licence | [21.5 GB](https://vdf.ai/blog/best-local-video-generation-models/) for the main file | 32 GB listed minimum | Not measured | Sound and picture together. Too large for a T4 |
| [HunyuanVideo 1.5](https://vdf.ai/blog/best-local-video-generation-models/) | Excludes the EU, UK and South Korea | 8.33 GB main file | 14 GB | 75 s on an RTX 4090 at 480p | Excluded because of its licence |

### ComfyUI

The [official project](https://github.com/Comfy-Org/ComfyUI) recommends Python 3.12 to 3.14 and a recent PyTorch. It is the right tool for your PC or a notebook script. ZeroGPU does not need it. Compressed GGUF models also need an extra ComfyUI node.

## Keeping a character consistent

Video models drift, so identity is fixed in still images first. Each approved still then becomes the first frame of its clip.

| Method | Role | In this plan |
|---|---|---|
| Fixed description | The same words in every prompt | Already built in |
| Reference image | The approved character image is given to klein for every shot | **Main method** |
| Environment image | A second reference keeps the place stable | **Main method** |
| Character sheet | Front, side and back views, made from the approved image | After the prototype |
| Approved still as first frame | The clip starts from the right face and clothes | **Main method** |
| Seed | Repeats a result with the same settings. It does not keep a character by itself | Recorded for every version |
| LoRA | A small add-on trained on one character | Later, only if references fail |

A LoRA for klein 4B needs [about 24 GB of GPU memory](https://huggingface.co/blog/black-forest-labs/flux-2-klein-lora) in the published guide, so it does not fit a T4 as described.

Short clips, few full turns and steady clothing reduce drift. No method guarantees an identical face.

## How Claude connects

### ZeroGPU

```
Claude cloud ── one request: prompt, references, seed ──► Hugging Face Space
     ▲                                                         │
     └──── result: saved, hashed, REVIEW_REQUIRED ◄────────────┘
```

- **Queue:** the existing rule of one shot at a time is the queue. A local counter refuses a request that would pass the daily limit.
- **No automatic retry after a job is accepted**, because a retry would use one of the day's runs.
- **Token:** you create a Hugging Face token without permissions and save it under Network secrets in the cloud environment. The network layer adds it, so it is never in chat, code or GitHub.
- **Network:** three sites must be allowed: `huggingface.co` and the addresses of the two Spaces.
- **Privacy:** prompts and images go to public Spaces run by others. Do not send private photos.
- **Cost:** free accounts [cannot buy extra time automatically](https://huggingface.co/docs/hub/spaces-zerogpu), so there is no billing risk.
- **Risk:** the Space owners can change or remove them. The adapter keeps each address in configuration.

### Colab, if needed later

1. Claude creates `job.zip` with the prompt, references, settings and a job number.
2. You open the notebook, upload the file and choose Run all.
3. You download `result.zip` and attach it here.
4. Claude checks the job number and file hashes, then imports it for review.

No password or token leaves your account.

### Your PC

The ComfyUI adapter is already written. It has been tested only against a stand-in server.

## Prototype

One test episode at 832×480 and 16 fps.

| Run | Makes | Model | GPU time reserved | Then |
|---|---|---|---|---|
| 1 | Character reference image | FLUX.2 klein 4B | up to 95 s | You approve |
| 2 | Environment image | FLUX.2 klein 4B | up to 95 s | You approve |
| 3 | Shot 1 still, from both references | FLUX.2 klein 4B | up to 95 s | You approve |
| 4 | Shot 2 still, same references, new angle | FLUX.2 klein 4B | up to 95 s | You approve |
| 5 | 3.5-second clip starting from shot 1 | Wan 2.2 14B | about 46 s | You approve |

- **Model downloads:** none. Results should be a few megabytes.
- **Time:** expect seconds to a few minutes per run, plus queueing (*estimate*). With 3 runs a day it takes **two days**, and each rejection uses another run.
- **Fits the limit either way:** runs 1 to 3 reserve 285 of 300 seconds, runs 4 and 5 reserve 141.
- **Success means:** you recognise the same character and place in both shots, and the clip keeps the face and clothes to the last frame.

## Changes to the system

The architecture, the five statuses and the approval rules stay as they are. Three additions are needed:

| Addition | Why |
|---|---|
| A Hugging Face adapter and a daily run counter | Connects the new tool |
| Review for generated reference images, using the same five statuses | Today references are files you supply. A generated one would skip review |
| A shot can start from another shot's approved still | Needed to turn shot 1 into a clip |

## Steps

| Stage | Work | Who |
|---|---|---|
| 1 | Approve this plan and choose the character and place | You |
| 2 | Create a Hugging Face token and save it under Network secrets: [steps](huggingface.md#create-and-save-the-token) | You |
| 3 | Approve access to the three sites | You |
| 4 | Build and test the three additions without using the GPU | Claude |
| 5 | Runs 1 to 5, stopping after each | Claude, then you |
| 6 | Check your PC's GPU, and choose the production setup | Claude, after your approval |

## Not confirmed

- Whether the 3-run limit still applies. Hugging Face's documentation mentions only minutes.
- Whether ZeroGPU counts reserved or used seconds. The plan assumes reserved.
- Both Spaces showed "Running" on 2027-01-01, but no generation was tried.
- How much GPU time Colab would give your account.
