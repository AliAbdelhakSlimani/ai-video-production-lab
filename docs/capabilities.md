# Capability report

Measured on 2027-01-01 in the Claude Code cloud container. Run `python scripts/audit_environment.py --network` to repeat the machine checks anywhere.

## The cloud machine

| Item | Result |
|---|---|
| System | Ubuntu 24.04.5, x86-64 virtual machine |
| CPU | 4 cores, Intel Xeon 2.1 GHz |
| Memory | 15.7 GB, no swap |
| Disk | About 60 GB free. Temporary: files that are not pushed or backed up are eventually lost |
| GPU | **None.** No NVIDIA device, driver or `/dev/dri` |
| FFmpeg | 6.1.1 with H.264, H.265, AV1, subtitles, text and a basic English voice |
| FFmpeg speed | 10 s of 1080p test video encoded in 3.9 s |
| Python, Git, Node | 3.13.18, 2.43.0, 22.24.0 |
| Docker | Command installed, service not running |
| Browser automation | **Works.** Headless Chromium opened a page and took a screenshot. 3D graphics run on the CPU |
| Remote MCP connectors | **Work.** One connector answered a live request |

FFmpeg lists NVIDIA encoders, but they cannot run without an NVIDIA GPU.

### Network

Only approved sites are reachable.

| Result | Sites tested |
|---|---|
| Reachable | github.com, api.github.com, pypi.org, registry.npmjs.org, Ubuntu packages, storage.googleapis.com, generativelanguage.googleapis.com |
| Blocked | huggingface.co, kaggle.com, colab.research.google.com, modelscope.cn, civitai.com, download.pytorch.org, download.blender.org, pollinations.ai, aihorde.net, higgsfield.ai, replicate.com, fal.run, elevenlabs.io, pexels.com, freesound.org |

Blocked sites can be allowed in the environment's settings. `localhost` here means the cloud machine, so a program on your computer, such as ComfyUI, is not reachable from it.

### Your computer

Not measured yet. Run the audit script above on it to see its GPU, memory and disk.

## Where each task can run

| Task | Cloud | Your computer | External service |
|---|---|---|---|
| Concept, script, storyboard, prompts | Yes | Yes | Not needed |
| Episode data, approvals, history | Yes | Yes | Not needed |
| Joining clips, music, export | Yes | Yes | Not needed |
| Animating still images (slow zoom) | Yes | Yes | Not needed |
| Draft English voice (flite) | Yes | Yes, if its FFmpeg includes it | Not needed |
| Natural voice (Kokoro) | Should run on CPU, not tested. Download source is blocked | Should run, not tested | Optional |
| AI image generation | Not practical without a GPU | Depends on the GPU | Yes |
| AI video generation | **Not practical without a GPU** | Depends on the GPU | Yes |
| Blender rendering | CPU only, slow. Not installed | Yes, if you want it | Not needed |

## Missing tools and free ways to add them

| Tool | Free option | Size or catch |
|---|---|---|
| ComfyUI | Install on your PC | Free software. Needs a suitable GPU |
| Wan 2.2 5B video model | Apache 2.0, runs in ComfyUI | The [ComfyUI guide](https://docs.comfy.org/tutorials/video/wan/wan2_2) says it should fit in 8 GB of GPU memory with offloading. [Compressed versions](https://huggingface.co/QuantStack/Wan2.2-TI2V-5B-GGUF) are 1.9 to 5.4 GB, plus a text encoder and VAE of several GB. **Ask first** |
| LTX-2.5 video model | Free under $10M yearly revenue ([licence](https://huggingface.co/Lightricks/LTX-2.5)) | Makes sound too. Files are named "22b", so expect it to need much more memory. Sizes not published on its page |
| Kokoro voice | Apache 2.0 ([model](https://huggingface.co/hexgrad/Kokoro-82M)) | About [330 MB](https://localaimaster.com/blog/kokoro-tts-local-setup). French and English, **no Arabic** |
| eSpeak NG voice | `apt install espeak-ng` | Small, robotic, many languages |
| Blender | `apt install blender` gives 4.0.2 | Optional |

## Services that need an account

None of these is connected to the system.

| Service | Cost | Limits | Sign-in |
|---|---|---|---|
| [Kaggle notebooks](https://www.kaggle.com/docs/efficient-gpu-usage.md) | Free | About 30 GPU hours a week. [Reported](https://aicreditmart.com/ai-credits-providers/kaggle-free-gpu-tpu-30-hours-week-access-guide-2026/): 16 GB P100 or two T4s, 9 h sessions | Account and phone check |
| [Hugging Face ZeroGPU](https://huggingface.co/docs/hub/spaces-zerogpu) | Free | 5 GPU minutes a day on a free account | Account |
| [Google Colab](https://research.google.com/colaboratory/faq.html) | Free | GPU not guaranteed. Free use through a web interface such as ComfyUI can be cut off | Google account |
| [Pollinations](https://agentdeals.dev/vendor/pollinations-ai) | One free image model | 768×768 with a logo, one request per 45 s, per a third-party report | None for that model |
| [Gemini speech](https://aistudio.google.com/docs/pricing) | Free tier | Rate limits | API key |

## Services that cost money

Blocked by the free-only rule.

| Service | Finding |
|---|---|
| Higgsfield | Every generation spends credits, the [free plan](https://higgsfield.ai/creator-hub/help-center/plans/what-does-the-free-plan-include) does not refill and can add a watermark. The connector here can only read, so it cannot generate |
| Gemini image models | [No free tier](https://aistudio.google.com/docs/pricing) |
| Gemini music (Lyria) | [No free tier](https://aistudio.google.com/docs/pricing) |
| Google Veo | Treated as paid. Its current price was not confirmed |
| Replicate, fal, ElevenLabs | Not researched. Unknown cost counts as paid |

## What cannot be automated now

- Making real AI video, until a GPU or an approved service is available.
- Controlling a program on your PC from the cloud container directly.
- Creating accounts, phone checks, passwords and accepting terms. You do these.
- Approving shots. This is deliberate.
- Judging whether a shot looks good. The automatic check covers only length, size and black frames.
- Keeping a character identical between shots. Repeated descriptions and reference images help, but no tool guarantees it.
