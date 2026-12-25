# Learnings: phase 6, show

- 2026-12-24: FLIP written from the paper's formulas agrees with NVIDIA's program within 1e-3 on all 20 pairs at the first run. Its value for black and white can be worked out by hand, 0.96738, which proves the reference before it is used.
- 2026-12-24: A film whose frames are within 3 in 255 of the right picture can still show one frame twice, since two frames beside each other are often nearer than that. Each frame also has to be nearer to its own time than to the one beside it.
- 2026-12-24: The picture that settles after a key is the same as that of `draw` to the last byte, in a real ph pane. For that the camera is worked out from whole numbers of steps, never added up from what was there before.
- 2026-12-24: ph answers the kitty question only with `U=1` in it. Without that it says that it shows only pictures placed by characters.
- 2026-12-24: ph does not answer `CSI 16 t`, so in a pane a program cannot know how large a cell is. e3d takes 10 by 20, and the picture has thin borders where the letters have another shape.
- 2026-12-24: On macOS a program that ends in a pseudo-terminal does not go away before somebody has read what it said, and a check that waits for it without reading waits for ever. When the first program of a terminal ends, its settings can no longer be asked for, so the check puts a shell around `view`.
- 2026-12-24: On macOS a terminal that goes back from single keys to whole lines keeps one more bit set (lflag 0x20000000) until somebody reads from it. `view` could end before its own thread had done so, once in about five runs of the check.
- 2026-12-24: Under load a `ph` command can start a second daemon on a socket that is not ready yet. Three were left by the planted fault runs, so the check ends all on its own socket.
- 2026-12-24: Reading the variable of the planted fault at every pixel made a film with a fault take minutes. It is read once now.
- 2026-12-24: A program without unsafe code cannot be told that the size of the terminal has changed. `view` asks stty twice a second, which costs less than 2% of a processor at rest.
- 2026-12-25: A script cannot go back in time. So when space stops time, `view` goes on to the next hundredth of a second and not back to the last one, and the picture can be drawn again from the time in the line.
- 2026-12-25: A clock that runs in a scene where nothing moves makes a new picture each time, all the same. The check of the rest noticed it at once.
- 2026-12-25: A pane of one row is still a terminal. The checks had squeezed the width down to 8 columns and the height never below 12 rows, so nobody noticed that `view` ended there.
- 2026-12-25: The older check "in other terminals" already notices `view_alternate`: its case "q leaves the terminal as it was" fails. The fault needed no new check.
- 2026-12-25: A view check that stops with an error can leave its private ph daemon behind. The end of the window is read first, a picture file may be gone by then, and the error skips the line that stops the daemon. The new low pane check stops it in any case, `in_ph` still has the gap.
- 2026-12-25: In a window of fewer than 5 rows ph keeps the last size it told the pane. A program there draws for rows that nobody sees. A check has to ask the pane for its size before it believes that it is low.
- 2026-12-24: `view` puts the terminal back after `q`, ctrl-c and an error, but not when it is killed from outside, since that needs a signal handler.
