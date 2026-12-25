# Proposed plan: the GPU renderer

Status: proposed, 2026-12-25.

Each phase has one builder with one brief. Order in each: holdouts are written, open points go back into `COMMANDS.md`, the builder starts with checks that fail, the orchestrator gates on the merged result (`make test`, `make lint`, holdouts), and then a worker with no part in the build tries to break it for 30 minutes. What that one finds is fixed before the next phase.

| Phase | What | Intents | Limit |
|---|---|---|---|
| 1. Reach | `--gpu` for `raw` (depth, position, face, node) and `at`, solid and cut-out, tiles, errors, no GPU | 1, 3, 6 | 90 min |
| 2. Light | every term of `raw`, and `draw` | 1, 2, 6 | 90 min |
| 3. Layers | see-through surfaces, broken pictures, the largest sizes | 1, 2, 3 | 60 min |
| 4. Motion | `film` and `view`, buffers kept between pictures, speed | 4, 5 | 90 min |
| 5. Close | all holdouts, all faults, ten models beside Blender, the table of difference and speed, `REPORT-GPU.md` | all | 60 min |

A command that a phase has not built yet refuses the flag with a plain sentence. No check pins that sentence, since it goes away.

## How it is checked

One new topic, `gpu`, in `make test`: the comparing program of ADR-002 over the 100 models, the scenes of version 1 and the made ones, each read from the real command. A second, `gpu_live`, drives films, the pane, errors and the missing GPU. The sandbox of macOS takes the GPU away for one process, which is how the refusal is checked. The checks of version 1 are not touched.

## When to stop and think again

- A model needs more than 1% excused samples: look at them one by one before anything else.
- A term is over its limit and the cause is not found in 30 minutes: write it down, ask the reviewer.
- A piece of GPU work takes longer than 50 ms: cut it smaller before going on.
- The machine's load is above 60: wait with timings.
