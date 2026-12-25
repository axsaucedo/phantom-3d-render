"""Films e3d view in tmux in a real Ghostty window, for the README: python3 docs/film.py

It opens a Ghostty of its own, with its own settings, types into it, records that window alone, and closes it after half a minute.
The window takes the focus, so it is only opened when nobody has touched the machine for ten minutes. For macOS, with Ghostty, tmux and ffmpeg.
"""
import os, re, shutil, signal, socket, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "tmp/film"
TMUX = shutil.which("tmux")
RATE, LONG, WIDE = 12.5, 8, 1000  # the scene repeats after 8 seconds
# What is pressed, and when in the film. At the end the camera is where it was, so that the film can run in a loop.
KEYS = [(1.0, "Right"), (1.5, "Right"), (2.0, "Right"), (3.2, "+"), (4.7, "-"), (5.6, "Left"), (6.1, "Left"), (6.6, "Left")]
GHOSTTY = """
command = /bin/sh {start}
title = e3d
background = 10081a
foreground = e6e6e6
font-size = 13
window-width = 150
window-height = 40
window-padding-x = 8
window-padding-y = 6
window-save-state = never
macos-titlebar-proxy-icon = hidden
macos-titlebar-style = transparent
shell-integration = none
confirm-close-surface = false
quit-after-last-window-closed = true
auto-update = off
"""
SETTINGS = """
set -g allow-passthrough on
set -g default-shell /bin/sh
set -g default-command /bin/sh
set -g default-terminal tmux-256color
set -as terminal-features ',xterm-ghostty:RGB'
set -g escape-time 0
set -g pane-border-style fg=#a870ff
set -g pane-active-border-style fg=#a870ff
set -g status-style bg=#10081a,fg=#969696
set -g status-left '#[fg=#a870ff] tmux  #[fg=#969696]left: e3d view examples/deep.scene --gpu'
set -g status-left-length 80
set -g status-right ''
set -g window-status-current-format ''
"""
# Its own environment, so that nothing of the machine shows: no names, no settings, a plain prompt.
START = """
exec /usr/bin/env -i PATH={bin}:/usr/bin:/bin HOME={tmp}/home TMPDIR={tmp}/files TERM="$TERM" TERMINFO="$TERMINFO" COLORTERM=truecolor LANG=en_US.UTF-8 BASH_SILENCE_DEPRECATION_WARNING=1 ENV={tmp}/prompt \\
  {tmux} -S {tmp}/socket -f {tmp}/tmux.conf new-session -c {root} \\; split-window -h -c {root}
"""


def idle():
    """Seconds since somebody touched the keyboard or the mouse."""
    out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True).stdout
    return int(re.search(r'"HIDIdleTime" = (\d+)', out)[1]) / 1e9


def ghosttys():
    return set(map(int, subprocess.run(["/usr/bin/pgrep", "-x", "ghostty"], capture_output=True, text=True).stdout.split()))


def tmux(*words):
    return subprocess.run([TMUX, "-S", TMP / "socket", *words], capture_output=True, text=True, timeout=20).stdout


def record():
    shutil.rmtree(TMP / "files", ignore_errors=True)
    for folder in ("files", "home"):
        (TMP / folder).mkdir(parents=True, exist_ok=True)
    (TMP / "tmux.conf").write_text(SETTINGS)
    (TMP / "prompt").write_text(r"PS1='\[\e[38;2;168;112;255m\]❯\[\e[0m\] '" + "\n")
    (TMP / "start.sh").write_text(START.format(bin=ROOT / "target/release", tmp=TMP, tmux=TMUX, root=ROOT))
    (TMP / "ghostty.conf").write_text(GHOSTTY.format(start=TMP / "start.sh"))
    before, own = ghosttys(), set()
    subprocess.run(["/usr/bin/open", "-n", "-a", "Ghostty", "--args", "--config-default-files=false", f"--config-file={TMP / 'ghostty.conf'}"], check=True)
    try:
        end = time.time() + 20
        while time.time() < end and (len(own) != 1 or tmux("list-panes").count("\n") != 2):
            time.sleep(0.2)
            own = ghosttys() - before
        assert len(own) == 1, f"{len(own)} new Ghostty programs"
        time.sleep(1)
        # Only now the window has its size.
        tmux("resize-pane", "-t", "0.1", "-x", "62")
        time.sleep(0.5)
        for line in ("clear", "grep '^[a-z]' examples/deep.scene | cut -c1-60", "e3d at examples/deep.scene 320 200"):
            tmux("send-keys", "-t", "0.1", line, "Enter")
            time.sleep(1)
        shown = tmux("capture-pane", "-p", "-t", "0.0") + tmux("capture-pane", "-p", "-t", "0.1")
        assert not any(word.lower() in shown.lower() for word in (Path.home().name, socket.gethostname().split(".")[0])), "a private name is in the window"
        tmux("send-keys", "-t", "0.0", "e3d view examples/deep.scene --gpu --size 1920x1600", "Enter")
        tmux("select-pane", "-t", "0.0")
        time.sleep(5)
        start = time.time()
        for at, key in KEYS:
            threading.Timer(at, tmux, ("send-keys", "-t", "0.0", key)).start()
        out = subprocess.run([TMP / "window", str(*own), str(LONG), str(RATE), TMP / "film.rgb"], capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stdout + out.stderr
        (TMP / "times").write_text(out.stdout)
        print(tmux("display-message", "-p", "-t", "0.0", "#{pane_width}x#{pane_height}").strip(), f"cells, recorded in {time.time() - start:.1f} s")
        tmux("send-keys", "-t", "0.0", "q")
        end = time.time() + 5
        while (left := list((TMP / "files").iterdir())) and time.time() < end:
            time.sleep(0.05)
        print(f"view leaves {len(left)} files, after {time.time() - end + 5:.1f} s")
    finally:
        tmux("kill-server")
        time.sleep(1)
        for pid in own & ghosttys():
            os.kill(pid, signal.SIGTERM)


def write():
    size, *times = (TMP / "times").read_text().split("\n")[:-1]
    wide, high = map(int, size.split())
    late = max(float(t) - i / RATE for i, t in enumerate(times))
    print(f"{len(times)} pictures of {wide}x{high}, none more than {late * 1000:.0f} ms late")
    film = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb0", "-s", f"{wide}x{high}", "-r", str(RATE), "-i", TMP / "film.rgb"]
    colours = f"scale={WIDE}:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
    file = ROOT / "docs/deep.gif"
    subprocess.run([*film, "-filter_complex", colours, "-loop", "0", file], check=True)
    print(f"{file.name}: {file.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    TMP.mkdir(parents=True, exist_ok=True)
    if not (TMP / "window").exists():
        subprocess.run(["swiftc", "-O", ROOT / "docs/window.swift", "-o", TMP / "window"], check=True)
    if "again" not in sys.argv:
        if idle() < 600:
            sys.exit("somebody is at the machine, so no window is opened")
        record()
    write()
