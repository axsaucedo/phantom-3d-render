# What does `e3d view` cost?

**The suspicion is right.** As it is now, `view` writes every picture to the disk: 17 MB a second at 640x400 and 185 MB a second at 1920x1080, as long as the scene moves. An hour of the large one is 660 GB. **Through a memory map of the same files it is 0.00 MB a second**, also over 75 seconds, and the terminal still gets whole pictures. With time stopped nothing is written in either case.

Measured on 2026-12-25 with `scenes/street.scene`, one thread, at a load of 36 to 66 on 10 cores. The script plays the terminal and reads every picture, as Ghostty does.

```sh
E3D_PROGRAM=PROGRAM ENGINE_ASSETS=ASSETS uv run --offline .github/adrs/003-release/research/spikes/cost.py 10 small -- --size 640x400
E3D_PROGRAM=PROGRAM ENGINE_ASSETS=ASSETS uv run --offline .github/adrs/003-release/research/spikes/cost.py 10 big -- --gpu --size 1920x1080
```

| Way | Picture | Pictures a second | Written, by the kernel | Core | Memory | The whole disk meanwhile |
|---|---|---|---|---|---|---|
| files, as now | 640x371, processor | 23.3 | 16.6 MB/s | 94% | 62 MB | 773 MB/s, with builds running, says nothing |
| files, as now | 1920x1069, `--gpu` | 30.0 | 184.7 MB/s | 23 to 26% | 150 MB | 214 MB/s, twice |
| memory map | 640x371, processor | 25.7 | 0.00 MB/s | 100% | 94 MB | 32 MB/s |
| memory map | 1920x1069, `--gpu` | 30.0 | 0.00 MB/s | 22% | 197 MB | 36 MB/s |
| memory map, 75 s | 1920x1069, `--gpu` | 29.2 | 0.00 MB/s | 23% | 142 MB | 43 MB/s |
| either, time stopped | both | 0 | 0.00 MB/s | 0.1% | as above | 14 to 54 MB/s |

- **Written** is `ri_diskio_byteswritten` of `proc_pid_rusage`. `ri_logical_writes` says the same to 2%. The script first writes 64 MB itself and sees 64 counted, so the counter counts.
- **The counter alone would not be proof for a map**, since the kernel could write its pages later in its own name. `iostat` is the second witness: with files the disk goes from about 35 to 214 MB/s, with a map it stays between 32 and 43, which is what the other programs on this Mac write (9 to 209 MB/s just before and after). A slow trickle of a few MB a second would hide in that noise.
- **Memory** of a map counts the 8 files, 6 MB each at the large size. That is the 47 MB more.
- **The processor is the other cost.** The small picture without `--gpu` takes a whole core for as long as the scene moves.

## Does the terminal get whole pictures?

Yes, as far as before. `spikes/late.py` reads each picture at once and again later.

| Read again after | files, as now | memory map |
|---|---|---|
| 50 and 100 ms | all whole | all whole |
| 200 ms | 233 whole, 1 another | 233 whole |
| 240 ms | 229 whole, 4 another | 227 whole, 5 another |
| 300 ms | all another | 3 whole, 227 another |

So the 8 files in turn give a terminal about 200 ms at 30 pictures a second, whichever way they are written. "Another" is a newer picture or a mix of two; the test does not tell them apart. The real Ghostty shows the pictures of the patched program through a ph of our own (two pictures of the window, 2 seconds of the scene apart, both clean to the eye).

## When the size changes

The pane went through 100x30, 30x12, 100x30, 60x40, 90x8 and 100x30. After each change the picture is that of `draw`, bit for bit, and no file is ever shorter than its picture.

**The rule: a file may grow, and never gets shorter.** Whoever has a page of a file mapped that is then cut off gets a bus error, and that is us as well as a terminal that maps. A reader that is halfway through a file that is cut gets half a picture. So a smaller picture goes into the front of the larger file, and the command says how many bytes count with `S=`. Ghostty 1.4.0 takes a longer file with `S=` and answers `EINVAL: invalid data` without it. ph passes `S=` on.
