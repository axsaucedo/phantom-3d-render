# Which terminals show it?

**Pictures come in Ghostty, in ph, in tmux with `allow-passthrough on`, in tmux inside ph, and through ssh in each of them.** Half blocks come in a terminal that shows no pictures, and should come in tmux without passthrough, where nothing is answered (`view` itself was only run with passthrough on). In the `screen` of macOS half blocks come too, but in false colours. As it is today, `view` shows pictures only in Ghostty and ph; in tmux it always falls back to half blocks, since its question is not wrapped.

Tried on 2026-12-25 with Ghostty 1.4.0, tmux 3.4, screen 4.00.03, OpenSSH 10.6 and the installed ph, at a load of 21 to 122 on 10 cores. All of them were instances of our own: a Ghostty with its own config, a tmux server `e3d-try`, a ph daemon with its own socket, an sshd on 127.0.0.1 with keys made for this and deleted after.

`spikes/probe.py` runs in the terminal, asks, and sends four pictures of `street.scene` in turn, 640x400. Each picture asks for an answer, and the next goes out when it came. `spikes/gaps.swift` looks at our window about 45 times a second and counts the looks in which the picture is not there. So "shows" means seen in the window and not only sent.

| Where | How | What is on the screen | Pictures a second: at most, and held | What goes wrong |
|---|---|---|---|---|
| Ghostty | file | whole pictures, 186 of 186 looks | 1365 to 1956 | nothing |
| Ghostty | PNG as data | **no picture in 49 of 195 looks**, at 30 a second in 20 of 230 | 396 to 499, 30 of 30 | the old picture goes when the new one begins |
| Ghostty | PNG, screen held | whole, 213 of 213 | 446 | nothing |
| ph in Ghostty | file | whole, 234 of 234 | 1532 answered, 30 of 30 | ph says OK to a file that does not exist |
| ph in Ghostty | PNG as data | **no picture in 140 of 224 looks** at 30 a second | 273 answered, 30 of 30 | as in Ghostty, but worse |
| ph in Ghostty | PNG, screen held | whole, 231 of 231 | 30 of 30 | nothing |
| tmux, passthrough on | file, wrapped | whole, 239 of 239 | 1715, 30 of 30 | see "tmux" |
| tmux, passthrough on | PNG, wrapped | **no picture in 130 of 194 looks**, at 30 a second in 4 of 226 | 180 to 249, 30 of 30 | as in Ghostty |
| tmux, passthrough on | PNG, wrapped, held | whole, 211 of 211 | 205 | nothing |
| tmux, passthrough off | wrapped | nothing | 0 | no answer at all, only silence |
| tmux, passthrough on | `view` as it is | half blocks in true colour | not counted | the question becomes the title of the pane |
| tmux in ph | file, and PNG held | whole, 233 of 233 and 229 of 229 | 30 of 30 | nothing |
| ssh in Ghostty | PNG, held | whole, 232 of 232 | 44, 30 of 30 | an answer takes 25 ms here |
| ssh in ph | PNG, held | whole, 229 of 229 | 30 of 30 | a file would be a blank, see below |
| tmux on the far side of ssh | PNG, wrapped, held | whole, 230 of 230, with a UTF-8 locale | 30 of 30 | without `LANG` tmux draws `_` for each cell; without Ghostty's terminfo tmux does not start |
| screen of macOS | wrapped PNG or file | 20 rows of question marks | 0 | it passes the question on, so the answer is **OK** and wrong |
| screen of macOS | `view` as it is | half blocks in false colours, stripes | not counted | it does not know true colour, and the question becomes the title |
| A terminal that answers nothing | `view` as it is | half blocks after 1.07 s | 0 pictures | played by our script |
| Answers, but shows no pictures | `view` as it is | half blocks after 0.05 s | 0 pictures | played by our script |
| `TERM=dumb`, a pipe | `view` as it is | one line, exit 1 | | right |
| `NO_COLOR` | `view` as it is | the picture or the half blocks keep their colours, the line loses its own | | right for a picture, but nobody has decided it |

"At most" is what the terminal answered and not what it drew: no screen shows 1956 a second. The PNGs were ready made, 47 to 60 KB each. **What it costs e3d to make them is not measured.** ssh went to this Mac itself, so no network slowed it: 30 of these pictures a second are about 2.2 MB/s, and a slow line gives fewer.

## Not tried

iTerm2, Terminal.app, VS Code and Zed: a second instance shares the settings of the first. kitty and WezTerm: not looked for. To try one, paste this into it, and end it with `q`:

```sh
target/release/e3d view scenes/street.scene
```

## What each finding means for the viewer

- **Hold the screen while a picture goes as data**: `ESC [ ? 2026 h` before and `l` after, in tmux wrapped like the rest. Two numbers in turn also leave no gap, but then the looks find 5 and 9 different pictures where only 4 were sent, so some are half old and half new. A file is one short command and needs neither.
- **An OK is not always true.** ph answers by itself and does not open the file. screen passes the question on but cannot show the cells. So ask also for a file that does not exist: who says OK to that has not looked. Ghostty says `EINVAL: invalid data`.
- **In tmux, never send an unwrapped picture command.** tmux takes it for the title of the pane, and the owner reads `Ga=q,U=1,...` in the status line. Today's `view` does that.
- **In tmux the number of the picture must be under 256** and its cells must have a colour of the palette (`38;5;N`). A larger number needs true colour. With `TERM=xterm-ghostty` outside that worked, with `xterm-256color` tmux rounds the colour, every picture is answered with OK, and the screen stays empty.
- **Another tmux window in front:** the characters come back with the window, and so does the picture. While it is away, tmux drops the pictures and nothing is answered (8 of 181). A scene that is stopped should send its picture again now and then, or after a key, since it cannot know that one was dropped.
- **Delete the picture at the end**, wrapped in tmux too. A picture that was left in Ghostty showed up in the next program that used the same number, and for a moment made tmux without passthrough look as if it worked.
- **In screen use the 256 colours**, or say that it is not supported. True colour codes are read as something else there. 256 colours in screen are not tried.
- Ghostty also takes wrapped commands when there is no tmux. So an answer to a wrapped question does not prove tmux; its name does.

## The order of questions

Each answer it relies on was seen above. The order as a whole is not built yet.

1. No terminal on stdin or stdout, or `TERM` empty or `dumb`: one line, exit 1.
2. Ask for name, cell and, last, what every terminal answers: `CSI > q`, `CSI 16 t`, `CSI c`. Wait for the last, 1 s at most. Silence: cells.
3. The name begins with `tmux`: wrap every picture command from here on. No name and `TERM` begins with `screen`: cells in 256 colours, no more questions.
4. Ask with `a=q,U=1` for a file that exists, for one that does not, and for one pixel as data. Outside tmux `CSI c` ends the wait. In tmux wait for the last answer, 0.5 s at most.
5. No OK: cells. An OK that comes later still switches to pictures.
6. Only the real file is OK: pictures by file.
7. The missing file is OK too: by file, but as data if `SSH_CONNECTION` is set.
8. Only the data is OK: PNG in pieces of 4096 bytes, with the screen held.

In tmux step 2 is over in under 1 ms and says so by itself, whatever passthrough is. That is why the name comes first: tmux answers `CSI c` before the terminal outside has answered the picture question, so `CSI c` cannot end that wait. `CSI c` wrapped as well does reach the terminal outside and comes back (25 ms through ssh), and would end the wait for a terminal without pictures. With passthrough off only the time limit ends it, or `tmux show -gv allow-passthrough`, which is not tried.
