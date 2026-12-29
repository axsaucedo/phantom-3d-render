# Working in phantom-3d-render

A renderer for glTF scenes that shows them in a terminal. The repository and the package on crates.io are `phantom-3d-render`, and the program is `e3d`.

## Architecture

- `adrs/` is the current architecture and the single source of truth. Read `adrs/README.md` first.
- A change that alters a decision updates its file in `adrs/` in the same change, and the commit or pull request names the file and decision.
- If `adrs/` disagrees with the code, the code wins: fix the file in the same change.
- `COMMANDS.md` is the contract for every command, option and answer, and `LOOK.md` for everything drawn on a screen. A change of what the program does starts there.
- `.github/adrs/` is the design record: research, spikes and the plans of the stages in which it was built. It is not kept current.

## Commands

Run everything through `make`, which lists the targets. Run `make lint` and the topics you touched, `make test TOPIC="command examples"`, before a commit. `make setup` fetches about 2 GB of test models into `tmp/assets` once, and `make test` then runs every check. `CONTRIBUTING.md` says which programs the checks need. The checks about speed need a quiet machine: run one again alone before you call it a failure.

## Rules

- **Keep it simple.** The simplest thing that works: no frameworks, no abstractions for a future nobody asked for. Fewer files and fewer lines win.
- **Checks come before features.** A feature arrives with checks that fail before it and pass after. A check drives the real program from outside and looks at what it does. No tests of one function alone unless something must be pinned, and then the reason is in a comment.
- **Say where each expected answer comes from:** a program run live, recorded data, a published specification, or only our own rule. Prefer the first three, and prove a reference program right in the cases you use.
- **Never weaken, skip or delete a check to make it pass,** and never move a limit in `check/limits.json` for that. If you think one is wrong, leave it red and say so in the commit or the pull request.
- **Do not read or edit `holdout/`** while you build the feature it checks.
- **Dependencies.** `FORBIDDEN.md` lists what may not be used, and wants a reason for every new crate. `make lint` fails if a forbidden one appears.
- **Unsafe code** only in `src/gpu/metal.rs` and `src/show/map.rs`.
- **Pipes stay plain.** Output that is not a terminal, and every output with `--json`, has not one escape character. Nothing but `src/show/look.rs` names a colour.
- **Share the machine.** Builds and checks use at most two parallel jobs, and one core for each `e3d` that a check starts. Temporary files go into `tmp/`, which git ignores.
- **Commits.** Small, one logical change each, with a conventional subject (`feat:`, `fix:`, `test:`, `refactor:`, `docs:`, `build:`, `chore:`) and a body that says why and how it was verified.
- **Writing.** Short plain sentences, present tense, straight quotes, no em-dashes, no emojis, no hard-wrapped Markdown. Code comments say why, not what.

## Agent instruction files

`.github/copilot-instructions.md` is the one real file. `CLAUDE.md` and `AGENTS.md` at the root are symlinks to it. Only ever edit the real file.
