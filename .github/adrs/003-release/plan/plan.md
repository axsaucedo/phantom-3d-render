# Plan: a product that can be published

Stage 3, run `2026-12-25-renderer-3d-release`. The brief is `RUN-3.md`. This page is the map. Nobody approves it, since the owner asked for the whole way without waiting.

## What is decided at the start

- **Name.** The proposal is `gltfpane` for repository, program and package. It says what goes in and where it comes out, and on 2026-12-25 it is free on crates.io, in Homebrew and on GitHub. Until the owner decides, `cargo install` puts both `e3d` and `gltfpane` in place, and each calls itself by the name it was started with.
- **Where it runs.** For every terminal that speaks the kitty picture protocol, not only for ph. Three ways to show a picture, tried in this order: a file that the terminal reads, the picture as data in the stream (for ssh), and cells of two colours.
- **Models.** The examples are made by our own script, so they are ours to give away. The Khronos samples stay a download for the checks.

## Phases

Each phase ends merged, pushed and with its learnings written. At most two workers at once.

2. **Contract and holdouts.** `COMMANDS.md` says what the new behaviour is. A worker who builds nothing writes holdouts R1 to R4 from it.
3. **The pane.** Pictures through a memory map, as data, in tmux, in cells. Signals, leftovers, rest, budget.
4. **The command.** Names, help, version, errors, full disk, broken textures in `run`, Linux, install, the release workflow.
5. **Break it.** A fresh worker with the README alone. What it finds is repaired or named.

## What must hold at the end

| | Intent | How it is seen |
|---|---|---|
| R1 | `view` writes no whole pictures to the disk | bytes that the kernel counts for the process, and `iostat` |
| R2 | Nothing is left behind, however it ends | temporary folder, processes and terminal modes after q, a closed pane, TERM, HUP, INT, KILL |
| R3 | It shows a scene in every terminal of the table, and says so where it cannot | runs in real programs, recorded |
| R4 | A stranger can use it from `--help` alone | a fresh worker does it |
| R6 | Everything of stages 1 and 2 still passes | `make test`, `make holdout` |

## Fail fast

A worker stops after 60 minutes and reports what it has. A command without a limit is not started. A question that one spike does not answer in 20 minutes is written down as open. If a terminal cannot be tried without touching the owner's own, it is not tried and the table says so.

## When to change the plan

- ph or Ghostty shows a torn or old picture from a memory map: go back to files that are written once, and measure again.
- Data in the stream is slower than 2 pictures a second through ssh: cells become the way for ssh.
- A new dependency turns out not to be on this Mac: leave it and write the few lines by hand.
