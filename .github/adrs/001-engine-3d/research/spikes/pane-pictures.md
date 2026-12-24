# How many pictures a second does a ph pane take?

Enough for moving pictures, if they are sent as files. ph passes on 30 of 30 pictures a second at 640x400 and at 1280x800 by file, on a laptop at a load of over 200. By data it is 2 to 13 a second, and that limit is the pseudo-terminal and not ph. The gate of 5 a second is passed by file at every size. **Feature 10 can stay moving, by file.** One thing is not measured: whether the owner's Ghostty draws them that fast.

Run on 2026-12-24 with `~/.local/bin/ph` as installed at 17:41 that day.

```sh
uv run --no-project --python 3.12 python .github/adrs/001-engine-3d/research/spikes/pane-pictures/measure.py 2 3000
```

## How it is measured

`measure.py` starts a ph daemon of its own, with its own socket and `HOME` in `./tmp/ph`, and the real `ph attach` in a pseudo-terminal of 200 by 60 cells. The script plays the terminal: it answers as Ghostty would, reads all that ph prints and counts the pictures. So the count is what leaves ph towards the terminal. `pane.py` is the program in the pane. Every picture has its number in its first pixels, so only different ones count.

What this does not show: the script reads and throws away. It does not decode or draw. The owner's Ghostty was not used, since a tab must be in front to be drawn and that would take his focus.

The load was 165 to 264 on 10 cores. The rates are the best of the runs, and on a quiet machine they should be higher.

## As fast as they go

Raw RGB, one pane in front, best of 3 runs of 2 seconds.

| Picture | How | Written by the program | Left ph | From written to there | Load |
|---|---|---|---|---|---|
| 320x200 | data | 81/s | 13/s | 89 ms | 185 |
| 640x400 | data | 42/s | 6.4/s | 267 ms | 174 |
| 1280x800 | data | 11/s | 2.0/s | 715 ms | 165 |
| 320x200 | file | 4170/s | 111/s | 1 ms | 179 |
| 640x400 | file | 2154/s | 94/s | 2 ms | 200 |
| 1280x800 | file | 904/s | 72/s | 3 ms | 210 |
| 198x112 | half blocks | 37/s | 7.5/s | not measured | 218 |

- **What the program writes says nothing.** ph reads all of it, keeps the newest picture and drops the rest. It draws at most 125 times a second.
- **By data the pseudo-terminal is the limit.** It gives 1024 bytes a read, and 4 to 10 MB a second came through. The same program with no ph in between is no faster: 10/s, 6.5/s and 2.2/s at a load of 190 to 230. The reader here is Python, so a real terminal may do better.
- **By file only a name goes through**, about 100 bytes. The terminal reads the pixels from the disk.

## At a pace

| Picture | How | Asked | Left ph | Load |
|---|---|---|---|---|
| 640x400 | data | 10/s | 5.9/s | 211 |
| 640x400 | data | 30/s | 6.0/s | 213 |
| 640x400 | file | 10/s | 10.0/s | 215 |
| 640x400 | file | 30/s | 30.0/s | 217 |
| 1280x800 | file | 10/s | 10.0/s | 229 |
| 1280x800 | file | 30/s | 30.0/s | 243 |
| 640x400 | file | 60/s | 60.0/s | 264 |

## Who is looking

- **A tab that is not in front is not drawn.** 0 pictures leave ph. The program is not told and its writes go on as before.
- **A window with ph's shader that he is not in gets at most 4 frames a second.** 3.5/s left ph when 60/s were asked. The source says 250 ms between frames (`BEHIND` in `src/core/render.rs`). `ph setup --check` says that the owner's Ghostty has the shader set up, so our film slows down when he clicks into another program. That is ph's choice and not a fault of ours.

## Memory

3000 pictures of 640x400 each, the daemon and the client looked at every quarter of a second. Resident memory in MB.

| How | Written | Left ph | Daemon before, most, after | Client before, most, after | Load |
|---|---|---|---|---|---|
| data | 3000 at 33/s | 493 | 16, 33, 30 | 3, 4, 3 | 199 |
| file | 3000 at 2087/s | 144 | 30, 31, 30 | 3, 3, 3 | 200 |

Nothing grows with the number of pictures. **Old pictures are freed**: with the same number for each new picture, ph drops the old one and sends the terminal a delete for it. In the file run 144 left and 144 were deleted. What Ghostty does with its own memory is not measured.

## In the owner's ph

One tab at a time, opened with `ph new`, never in front, and closed again. 41 pictures of 640x400 by data at 10/s and 121 of 1280x800 by file at 30/s. ph took both at their pace. The daemon went from 11 to 15 MB, and the focus stayed where it was. As the tab was not in front, no pictures were drawn, so this only shows that ph takes them and stays small. A whole tab has 147 by 47 cells there.

## Two traps

- **A picture by data can leave a gap.** If ph draws while a picture is still coming in, the old one is taken away before the new one is whole. Seen when the program writes without a pause: 34 taken away for 30 that came, and 676 for 493 in the memory run. With the pane held while a picture is sent (`ESC [ ? 2026 h` before, `l` after) it was 36 for 37. By file there is no such gap, since the command is one piece.
- **A file can be newer than its command.** With 8 names in turn and no pause, the terminal sometimes found a later picture under the name. At 30/s it did not happen. Use a few names in turn and never write into the one that was just sent.

## What the viewer should do

1. Send by file: `a=T,U=1,q=2,i=N,f=24,t=f`, always the same `i`, 8 names in turn in a folder of its own that it removes at the end.
2. Write the placeholder characters once. A new picture under the same number needs no new characters.
3. Ask first with `a=q`. ph answers `ENOTSUP` if no window shows pictures. Then use half blocks.
4. Half blocks in 24-bit colour are the fallback: 198 by 112 points, 7.5 a second at this load. Without ph it was 3.2/s at a load of about 220, so here too the pseudo-terminal is the limit. A smaller area is faster, as each cell costs about 40 bytes.

## Waiting on the owner

Run `pane.py` in a tab in front in Ghostty and look: does 640x400 at 30/s move smoothly?

```sh
python3 .github/adrs/001-engine-3d/research/spikes/pane-pictures/pane.py file 640 400 30 300 10 "$PWD/tmp/look.json"
```
