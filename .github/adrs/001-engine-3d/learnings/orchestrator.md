# Learnings of the orchestrator

- 2026-12-24: My first fix for the end of an animation read times in 32 bits. It broke three cases with keys that lie close together, and I had committed it with a message that claimed a pass before reading the result. The builder's cases caught it. Read the result first, then write the message.
- 2026-12-24: Two builders side by side cost about 20 minutes of merging: six files in conflict, one changed signature. Worth it here, since each phase took 15 to 40 minutes.
- 2026-12-24: A holdout for light found a hole in a ball, which no check for shapes saw. All balls in those were seen from the side and never straight along the seam.
- 2026-12-24: `make setup` without ENGINE_ASSETS in a worktree fetches two gigabytes again. Set the variable in every command.
