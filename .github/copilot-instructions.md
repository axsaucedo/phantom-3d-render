# Working in renderer-3d

This repository is built by an autonomous run. The owner is not at the keyboard. Nobody will answer a question, so nothing here waits for one.

- **Keep it simple.** The simplest thing that works: no frameworks, no abstractions for a future nobody asked for. Fewer files and fewer lines win.
- **Read first.** The repository is `renderer-3d` (it was `engine-3d` until 2026-12-25) and the program is `e3d`. The stage that runs now is the third: `RUN-3.md` is its brief, which makes the renderer a product that can be published. `RUN.md` and `RUN-2.md` are the briefs of the finished stages. The design record is in `.github/adrs/`: `001-engine-3d`, `002-gpu-renderer` and `003-release`. `DECISIONS.md` lists every choice made in the owner's place. `STATUS.md` is where the run reports.
- **Run id.** This stage is `2026-12-25-renderer-3d-release`. Every commit body ends with the line `Run: 2026-12-25-renderer-3d-release`. Every worker brief states it. Older commits carry the ids of stage 1 and 2.
- **Commit eagerly, in very small steps.** One logical change per commit, as soon as it works and its checks pass. Conventional subject (`feat:`, `fix:`, `test:`, `refactor:`, `docs:`, `chore:`, `build:`) and a body that says why and how it was verified. Never batch a session's work into one commit.
- **Branches.** Workers build in git worktrees under `.github/worktrees/<slug>` (gitignored), one branch each. The orchestrator merges into main with `git merge --no-ff` after the checks pass on the merged result, removes the worktree in the same step, and pushes main to origin.
- **Checks come before features.** A feature arrives with checks that fail before it and pass after. A check drives the real program from outside and looks at what it does across several steps. No tests of one function in isolation unless something must be pinned, and then the reason is in a comment.
- **Say where each expected answer comes from.** Every check names its source of truth: a real program run live, recorded real data, a published specification, or only our own rule. Prefer the first three. `make test` reports the count of each.
- **Prove the reference first.** Before relying on a reference program, show it is right in the cases you use, and record where it is wrong.
- **Never weaken, skip or delete a check to make it pass.** If you think one is wrong, say so in `DECISIONS.md` and leave it.
- **Holdouts.** `holdout/` holds checks written by a separate worker from the intents, not by the worker that builds the feature. A builder never reads or edits that folder. They are written before the builder of a phase starts, and what the writer finds unclear goes back into the design first.
- **Forbidden dependencies.** `FORBIDDEN.md` lists what may not be borrowed, so the run cannot import the hard part. `make lint` fails if one appears.
- **Count three things, not one.** Changes to the product, to its checks, and to records. `make count` prints them.
- **Decisions.** Where you would ask the owner, take the default the research page gives, or the simplest reversible choice, and add a line to `DECISIONS.md`: the question, what you chose, why, and how to undo it. If something truly cannot go on without him, write it under "Waiting on the owner" and carry on with everything else.
- **Learnings.** Append what surprised you, broke, or would change a decision to the current phase's file under `.github/adrs/003-release/learnings/`, one dated line each.
- **phactory.** You run in a pane of ph, the owner's terminal multiplexer for agents. Run `ph skill` once and use ph to run long commands beside you and to start and wait for helpers where that fits. Whenever ph gets in your way, lacks something or surprises you, add a dated line to `PH-FEEDBACK.md`. That file is one of the things this run is for.
- **Machine safety.** Temp files go in `./tmp` (gitignored). Never touch the owner's ph daemon or `~/.ph`, his tmux, terminal, shell rc, editor config, agent settings, other repositories, or any real account or live service. No sudo. Do not install system packages; a missing tool is recorded under "Waiting on the owner". Stop every process you start.
- **The machine is overloaded.** Eleven runs share it. At most two workers run at once. Every build, test, spike, fuzz or generated-case run uses at most two parallel jobs (`cargo build -j 2`, `make -j 2`, a pool of 2) and never starts hundreds of short processes at once. Keep a reference program running and reuse it instead of starting it per case. A timeout in a check under this load is suspect: run it again before calling it a failure.
- **Never print or list secrets.** No environment variables, tokens, keychains or credential files are printed or listed. No `env`, `printenv`, `set` or `export -p`, and no dumping of variables by prefix. If you must know about one, test only whether it is set, and never show its value.
- **Check a name before you start it.** Never start a program by a bare name before checking with `type NAME` that it is not the owner's alias or function for a real account or profile. One run opened his real notes profile that way.
- **Never change directory** in a script or a command that others share. Use full paths, `git -C`, `make -C` and `cargo --manifest-path`. In another run a `cd` carried a builder's shell into the holdout folder.
- **Put the real event in the first checks,** not only generated cases: a real file from a real program, a real key in a real pane, a real film played back. In another run 10,000 random cases passed while one real case showed a silent wrong answer.
- **The look.** Everything drawn on a screen follows the owner's purple neon look for phactory, written down in `LOOK.md`: its exact colours, the two neon colours only inside ph, 200 ms motion, marks and spacing. This covers every screen, table, report, status line, picture and film. Pipes and `--json` stay plain, without one escape character. It should look advanced and finished, never like a default terminal program. `make look` shows it.
- **Writing.** Short plain sentences, present tense, no em-dashes, straight quotes, no hard-wrapped Markdown. Code comments say why, not what.

## Commands

Run everything through `make`; `make` alone lists the targets. The run adds `setup`, `build`, `run`, `test`, `lint` and `count` as it builds them.

## Agent instruction files

`.github/copilot-instructions.md` is the one real file. `CLAUDE.md` and `AGENTS.md` at the root are symlinks to it. Only ever edit the real file.
