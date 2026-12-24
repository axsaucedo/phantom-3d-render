# Proposed plan

Status: approved 2026-12-24, after a separate review and the first gate. Work lands on main by `git merge --no-ff`, one branch for each phase. At most two workers at once.

Each phase starts with its checks, seen to fail, and ends when the orchestrator has run them on the merged result.

| Phase | What works at the end | Judged by | Intents |
|---|---|---|---|
| 1. Load | `e3d check` says what is wrong with any glTF file. Also the build, `make lint`, `make count` and the count of sources in `make test` | 287 validator files. 145 sample models load, and 12 are refused with the extension named; the list of 12 is committed | 1 |
| 2. Shapes | `draw`, `raw`, `at` and `tree` for a still file, any camera, no window | Blender's rays on 100 models, Godot's transforms | 2, 3, 4, 12 |
| 3. Light | Textures, materials, sun, lamp, spot, see-through surfaces | Cycles term by term, formulas from the specification | 5, 6 |
| 4. Motion | Animations, bones, changing shapes | Blender at keys and between them | 7 |
| 5. Tree | Scene files, `run`, scripts | Godot on random trees and changes | 2, 8, 9 |
| 6. Show | Pane, film, comparing, speed, and `make look` with every screen of the program | ph with a scripted terminal, ffprobe, FLIP, the clock | 10, 11, 13, 14 |
| 7. Close | Holdouts pass, faults are noticed, ten pictures, `REPORT.md` | All of it | all |

The opening of a file and the build are merged first, by one builder, while the holdouts for phases 1 and 2 are written by a worker that builds nothing. Then checking and shapes are built side by side. The rest of the holdouts are written before phase 3. After that phases 3 and 4 run side by side, then 5 and 6. Never more than two workers, holdout writer included.

## Steer triggers

- Fewer than 95 of 100 models agree with Blender at the end of phase 2: stop, find the cause before light.
- The error codes take more than twice the time of phase 2: keep the structure, accessor and container groups, report the share that passes, go on.
- The speed scene of ADR-002 takes more than twice its ceiling at the end of phase 3: speed comes before the pane.
- A planted fault that nothing notices: the check comes before the next phase.
