# Learnings of the orchestrator

- 2026-12-24: My first fix for the end of an animation read times in 32 bits. It broke three cases with keys that lie close together, and I had committed it with a message that claimed a pass before reading the result. The builder's cases caught it. Read the result first, then write the message.
- 2026-12-24: Two builders side by side cost about 20 minutes of merging: six files in conflict, one changed signature. Worth it here, since each phase took 15 to 40 minutes.
- 2026-12-24: A holdout for light found a hole in a ball, which no check for shapes saw. All balls in those were seen from the side and never straight along the seam.
- 2026-12-24: `make setup` without ENGINE_ASSETS in a worktree fetches two gigabytes again. Set the variable in every command.
- 2026-12-25: A worker finished its fix in ten minutes and then followed side questions for another 40, while the orchestrator waited for its report. The overseer had to point at it. Look at the branch every 15 minutes, gate what is committed, and tell the worker to stop.
- 2026-12-25: Two runs of the same checks in one worktree break each other, because they share `tmp/check`. The red lines looked like real failures.
- 2026-12-25: The orchestrator changed an answer in an outdated check and had to take it back. The rule is to record it and leave it.
- 2026-12-25: The orchestrator merged a new file into `check/` after running one topic only, and the runner took it for a topic and broke off. Run everything after every merge, also after a small one.
