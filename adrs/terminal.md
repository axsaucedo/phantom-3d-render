# Terminal and commands

Scope: `src/command.rs`, `src/help.rs`, `src/show/`, `COMMANDS.md`, `LOOK.md`

This area is what a person or a program meets: the commands, their answers and errors, pictures and films as files, and the moving picture in a terminal. It has to work in the terminal that somebody already has, also inside a multiplexer and over ssh.

## COMMANDS.md is the contract

Every command, option, answer, error and limit is written in `COMMANDS.md`, and a change of what the program does starts there. The program and the checks are both written from it. `src/help.rs` holds what each command takes, and the help, the help of a command and the errors about words all come from it.

Why: most faults are in a description that two readers understand differently, so there is one description.

## Plain for a program, drawn for a person

Output that is not a terminal is JSON without one escape character. So is every output with `--json`, with `NO_COLOR` set, or with `TERM=dumb`. In a terminal `check`, `tree`, `at` and `compare` draw the same facts as a report. `run` always answers in JSON. A command that fails prints one line on stderr that says what is wrong and what to do, and exits with 1.

Why: a script must never have to strip colours, and a person should not have to read JSON.

## One look, and its numbers are in one file

Everything drawn on a screen follows `LOOK.md`: its colours, marks, spacing and 200 ms of motion. The numbers live in `src/show/look.rs`, and nothing else in the program names a colour. Two neon colours are sent only where `PH_PANE` is set, for ph, a terminal multiplexer whose shader lights them.

Why: a look that is spread over the code drifts.

## A file that a command writes appears whole or not at all

`draw`, `film`, `raw`, `compare -o` and `save` write only where they are told (`src/show/files.rs`). If writing fails, the file that was there before is still there. A command never writes over a file that it has read, except `save` onto the scene that was opened, and a picture is a PNG and a film an mp4 whatever the name says, so a name that says otherwise is refused. ffmpeg, a separate program, packs the films.

Why: a model or a scene must not be lost to a slip in a name.

## view asks the terminal what it can do, and takes the cheapest way that works

`view` (`src/show/pane.rs`, `src/show/view.rs`) first asks the terminal for its name and for the size of a cell, then whether it takes a picture from a file, from a file that doesn't exist, and as data. Some terminals say yes to everything, and the missing file finds them out. After that it uses the first way that works:

1. **A file.** The picture is put into memory that the terminal reads under the name of a file (`src/show/map.rs`). It costs the least, and works only on the same machine. `view` writes no picture to the disk.
2. **The stream.** The picture goes as PNG through the terminal's own stream, also over ssh. The terminal is asked to hold the screen meanwhile, or the old picture would go before the new one is there.
3. **Cells.** Each cell shows two colours with a half-block character.

`--pictures file`, `stream` or `cells` chooses by hand.

Why: pictures go where people already work, and no terminal is left with nothing.

## Pictures are laid over ordinary characters

The picture is laid over the Unicode placeholders of the kitty graphics protocol. A multiplexer moves them like any other text, and the picture moves along. Inside tmux every picture command is wrapped so that tmux hands it on, which needs `allow-passthrough on`.

Why: the program does not have to know where a multiplexer has put its pane.

## A slow terminal gets fewer pictures and never old ones

Every picture asks for an answer, and while a few are unanswered no more are sent. A key changes the state at once and the picture follows. Time stops after ten minutes without a key, and `--rest` changes that. `q` and ctrl-c end it at once, also in the middle of a slow picture, and the terminal is put back as it was.

Why: a queue of pictures would show the past.
