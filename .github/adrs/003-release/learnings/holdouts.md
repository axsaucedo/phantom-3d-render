# Learnings: holdouts of the release

- 2026-12-25: `view` writes 421 MB to the disk in 12 s for 140 pictures of 3.0 MB, by the kernel's own count for the process, so each picture reaches the disk whole.
- 2026-12-25: tmux 3.4 with `allow-passthrough on` hands the answer of the terminal around it back to the pane, as `ESC _Gi=31;OK ESC \`. It comes after the answer to `ESC [c`, which tmux gives itself at once. So "the answer to c came first" does not mean "no pictures" in tmux.
- 2026-12-25: tmux takes a picture command that is not wrapped for passthrough as the title of the pane, and shows it in its status line.
- 2026-12-25: A shell without a prompt does not notice that its job has stopped, also with `set -m`. `zsh -f -i -c` does, and `less` stops and goes on in it as it should.
- 2026-12-25: On a full disk `draw`, `raw`, `compare` and `save` empty the old file before they fail.
