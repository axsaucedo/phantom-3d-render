# Learnings: the repository a stranger sees

- 2026-12-25: make reads `GNUmakefile` before `Makefile`. So what only this repository has stands there, and the public Makefile has no trace of it.
- 2026-12-25: `cargo install --git` looks at every Cargo.toml of a repository. `check/gpu` is a program too, so the command has to name `e3d`. Tried: without the name it stops with "multiple packages with binaries found: e3d, judge".
- 2026-12-25: The four `objc2` crates ship no licence text. A list of notices that only copies files would leave them out in silence.
- 2026-12-25: The library of Rust is in the binary too, and each toolchain has its notices in `share/doc/rust/COPYRIGHT-library.html`.
- 2026-12-25: The checks named our records in 14 places. A list of words that may not go out finds them, and finds the next one as well.
- 2026-12-26: A new Ghostty with settings of its own still shows the name of the machine and of its owner, since /etc gives a login shell its prompt. Only a look at the first take showed it. The recorder now looks for both names before it starts.
- 2026-12-26: `#` is no comment in an interactive zsh as it comes. Commands with a comment behind them break when they are pasted.
- 2026-12-26: `cargo install --offline --git` refuses a repository that it has not seen, also a local one, and without --offline it asks crates.io for its index although every crate is there. Once it has the repository, --offline works.
- 2026-12-26: Cargo writes .cargo_vcs_info.json only in a git repository, so the check of the package is red in a tree without one.
- 2026-12-26: A script that pastes lines has to know which prompt is the new one. Ours took an old one, typed the next line into view, and waited for 10 minutes.
- 2026-12-26: A test that parses the whole screen 120 times while view runs does not read its terminal meanwhile. It then looks as if q hangs, and the terminal looks as if it was left broken. Parse once.
- 2026-12-26: tmux started without the terminfo of Ghostty ends at once for TERM=xterm-ghostty. In a ph pane of our own this did not happen.
