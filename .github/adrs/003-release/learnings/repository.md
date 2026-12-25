# Learnings: the repository a stranger sees

- 2026-12-25: make reads `GNUmakefile` before `Makefile`. So what only this repository has stands there, and the public Makefile has no trace of it.
- 2026-12-25: `cargo install --git` looks at every Cargo.toml of a repository. `check/gpu` is a program too, so the command has to name `e3d`. By the documentation, not tried.
- 2026-12-25: The four `objc2` crates ship no licence text. A list of notices that only copies files would leave them out in silence.
- 2026-12-25: The library of Rust is in the binary too, and each toolchain has its notices in `share/doc/rust/COPYRIGHT-library.html`.
- 2026-12-25: The checks named our records in 14 places. A list of words that may not go out finds them, and finds the next one as well.
