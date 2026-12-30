# Contributing

## Build

```sh
make build
make lint
make
```

The first one writes `target/release/e3d`. The second looks at formatting, at clippy, and that no forbidden crate is there. `make` alone lists all targets.

It needs Rust 1.90 or newer with `clippy` and `rustfmt`. The checks also need [uv](https://docs.astral.sh/uv/), which gets Python and the packages for them.

## Checks without a download

```sh
make test TOPIC="command examples speed"
```

A topic is a file in `check/`. These three only need what is in the repository, and `command` wants a git clone and not an unpacked archive. `command` makes films, so it needs ffmpeg, and it packs the program for Linux, so it needs `rustup target add x86_64-unknown-linux-musl`. `make test TOPIC=tree` needs no download either, but Godot.

## All checks

```sh
make setup
make test
```

`make setup` is needed once and puts about 2 GB into `tmp/assets`. It fetches the Khronos sample models, the files and reports of the Khronos validator, and the files of the glTF asset generator, each pinned to a commit, and the validator itself from npm. They have many licences of their own, so they stay in `tmp/` and are never committed.

The checks run on a Mac, with these programs:

| Program | For | Where it has to be |
|---|---|---|
| Blender 5.2 | `shapes`, `motion`, `light`, `live`, `wide`, `make pictures` | `/Applications/Blender.app` |
| Godot 4.3 | `tree`, `living` | `/Applications/Godot.app` |
| ffmpeg and ffprobe | `film`, `command`, `gpu_speed` | on the `PATH` |
| Node | `live`, `wide` | on the `PATH` |
| npm | `make setup` | on the `PATH` |
| tmux | `view` | on the `PATH` |
| screen and hdiutil | `view` | `/usr/bin`, where macOS has them |
| ph | two groups of `view` | `~/.local/bin/ph` |

A check whose program is missing fails, it isn't left out. The one exception is ph, which not everybody can get: without it `make test` says that the two groups are left out, and runs the rest of `view`. Say in the pull request which topics you ran.

`make holdout` runs a second set of checks, in `holdout/`. They are written from what the program should do, and not from its code. Don't read or edit that folder while you build the feature that it checks.

`make test-all` runs both sets, and the holdouts once more with the GPU. It counts them and is red if anything is missing. Run it with `make lint` before a merge.

`make faults` plants one fault at a time in a test build and shows that some check notices each. It takes over an hour. `make faults TOPIC=light` takes only those of one topic.

## Where things are

`src/load` reads files, `src/scene` holds the tree, `src/draw` and `src/gpu` are the two renderers, and `src/show` has pictures, films and the terminal. [adrs/README.md](adrs/README.md) says how they fit together. [COMMANDS.md](COMMANDS.md) is the contract, and [LOOK.md](LOOK.md) says how everything on a screen looks.

## Rules

- **A change of what the program does comes with a check** that fails before it and passes after. A check starts the real program and looks at what comes out. It says where its answer comes from: a program run live, recorded data, a published specification, or only our own rule. Take one of the first three where you can.
- **Don't change a check or a limit to make it pass.** If you think a check is wrong, say so in the pull request.
- **Unsafe code only in the files that `make lint` names.** Everything else is refused.
- **No crate from [FORBIDDEN.md](FORBIDDEN.md),** and a reason there for every new one.
- **Start with COMMANDS.md** if a command, an option or an answer changes.
- Keep it simple, and keep a pull request to one thing.
