# ai-video-production-lab

A reusable system for making AI videos shot by shot. Any generation tool can be swapped, and no shot reaches the final video until you approve it.

**Status:** the system works and is tested with placeholder clips. The Hugging Face connection is built but off, and has not generated anything yet.

```bash
pip install -r requirements.txt
python -m pytest                      # check the install
python -m videolab providers          # tools, cost and status
python -m videolab new pilot --title "Pilot"
python -m videolab next pilot         # what to do next
```

| Read | For |
|---|---|
| [docs/capabilities.md](docs/capabilities.md) | What works here, what does not, and what it costs |
| [docs/architecture.md](docs/architecture.md) | How the modules fit together |
| [docs/setup.md](docs/setup.md) | Installing, configuring and making an episode |
| [docs/providers.md](docs/providers.md) | Adding or replacing a generation tool |
| [docs/gpu-strategy.md](docs/gpu-strategy.md) | Free GPU options and the prototype plan |
| [docs/huggingface.md](docs/huggingface.md) | The Hugging Face connection: limits, token, privacy and licences |
| [docs/test-plan.md](docs/test-plan.md) | What is tested and what is not |
| [docs/pending-approvals.md](docs/pending-approvals.md) | Decisions that are yours |

No visual style is assumed, and Blender is optional.
