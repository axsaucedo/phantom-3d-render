# Phase 1, terminals and cost

- 2026-12-25: `view` writes 185 MB/s to the disk at 1920x1080. Through a memory map of the same files it is nothing.
- 2026-12-25: A picture sent as data is missing in up to two of three looks at the window, although every one is answered with OK. With the screen held (`CSI ? 2026 h`) none is missing. Only looking at the window shows this.
- 2026-12-25: ph says OK to a file that does not exist, and screen lets the terminal outside say OK to a picture it cannot show. An OK is no proof.
- 2026-12-25: tmux takes an unwrapped picture command for the title of the pane.
- 2026-12-25: `open -g -n` with Ghostty 1.4.0 makes no window. With a folder to open it does, but that window takes the focus. A sshd of our own runs without root.
- 2026-12-25: A picture left in Ghostty by one test made the next one look as if it passed. The probe now deletes its own.
