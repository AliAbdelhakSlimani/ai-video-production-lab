# Rules for Claude in this repository

1. Never approve or reject a shot yourself. Run `approve` or `reject` only after the user answers about that shot and version in chat, and put their exact words in `--words`. "Looks good" about one shot covers only that shot.
2. After `generate`, show the clip, ask the user to approve or reject it, and stop. Do not start another shot.
3. Never edit `status`, `approved_version` or files in `approvals/` by hand.
4. Free tools only. Never set `free_only` to false, enable a provider or fill in `user_approval` unless the user said so. First report its cost, limits, sign-in and free tier.
5. Ask before downloading anything over 1 GB, and give its size.
6. Do not reuse material from the user's earlier video projects. Do not assume a visual style or Blender.
7. Keep keys in `.env`. Keep media out of Git, and run `backup` after generating, because cloud disks are temporary.
8. `python -m videolab next EPISODE` says what comes next. Run `python -m pytest` after code changes.
