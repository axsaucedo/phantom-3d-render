# Learnings of the orchestrator, stage 2

- 2026-12-25: The research took about an hour for five spikes and two reviews, with two workers at a time. Sending each worker on to the next spike with its context warm made spikes 2 and 4 take about 25 minutes each.
- 2026-12-25: Both reviews found real holes in the rules for comparing, and few in the way of drawing. The rules are the harder design.
- 2026-12-25: A spike takes the name of an unknown fault in silence, and a check with a mistyped fault passes. The judge has to refuse unknown words.
- 2026-12-25: The orchestrator's shell sat in a worktree that was then removed, and its next command failed. It now stands in the main checkout.
- 2026-12-25: 121 scenes, eight planted faults and the holdouts all passed, and a worker who only tried to break phase 1 found holes in a plain square within five minutes. Equal numbers (alpha at the cutoff) are ordinary in real files and rare in made ones. Every phase needs a scene for equality.
- 2026-12-25: I ran three holdout runs at once, and they broke each other, since they share one folder. The same mistake as in stage 1 with checks. One at a time.
- 2026-12-25: The walkthrough found that the known fault of a broken texture in `run` is narrower than `STATUS.md` says. Every later picture fails only while the broken model is in the tree, also out of sight. After `remove` the next picture works.
- 2026-12-25: The pages of a walkthrough are worth running by a script that takes every block out of the Markdown. It found nothing wrong in the commands, but a pseudo-terminal without a size makes `view` end at once, and that looks like a fault of the program.
- 2026-12-25: The first reader of the walkthrough got stuck at its first command. A comment behind a command, as in `make setup    # 5 minutes`, is an argument in an interactive zsh. The writer's script ran the blocks with `zsh -c`, where it is a comment. A page has to be tried by typing into an interactive shell.
- 2026-12-25: Everything else in the walkthrough worked as written. All nine pictures that its commands write are the same to the last byte as those on the page. Of the twelve screens only the two of `view` and the one with a time differ from run to run.
- 2026-12-25: What looks like a fault to a new reader needs a word even where it is right: a lamp shade that is plain white, or a truck that stands at another angle than in the picture.
- 2026-12-25: The ten models beside Blender Cycles, drawn by the GPU: the mean FLIP differs from that of the software renderer by 0.000002 at most. Between the two renderers it is 0.00009 at most, for Sponza.
- 2026-12-25: The orchestrator broke its own rule with a `cd` into `check/`, and its shell stayed there. Nothing else ran in it. A script that needs a module from a folder gets it by `sys.path`, as this one already did.
- 2026-12-25: Three rounds of trying to break the renderer took about 40 minutes of a worker, and found one serious fault in each of the first two that 120 checks and the holdouts had not. The third found only faults that both renderers share, which no comparison of the two can see.
- 2026-12-25: The orchestrator waited 29 minutes in one step for a pass that was not needed to go on, and the overseer had to say so. A wait without a limit is a decision to wait for ever.
- 2026-12-25: Timing the whole command, and not only the picture, came last and found the largest remaining loss at once: textures were decoded one after the other.
- 2026-12-25: The owner could not easily use a walkthrough whose commands were relative to the root of a clone and shared a variable from its set up. A page for a person needs full paths, and blocks that stand alone.
