#!/usr/bin/env python3
"""Runs e3d in a pseudo-terminal and writes what it shows as an SVG: render.py [NAME...]

The commands are those of WALKTHROUGH.md, with the full paths of the checkout on the owner's Mac, run from /.
A picture that e3d view sends with the kitty protocol is put where the terminal would show it. Nothing here is drawn by hand.
"""
import base64, fcntl, html, os, re, select, struct, subprocess, sys, termios, time, unicodedata, zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CELL, LINE, SIZE, EDGE = 8.43, 18, 14, 16  # the width of a Menlo cell at 14 px, and the space round it
GROUND, TEXT = "#0a0612", "#e6e6e6"
KEYS = {"left": "\x1b[D", "right": "\x1b[C", "up": "\x1b[A", "down": "\x1b[B"}
PLACE, HALF = chr(0x10EEEE), chr(0x2580)
TOKEN = re.compile(r"\x1b_G([^;\x1b]*);?([^\x1b]*)\x1b\\|\x1b\[([?>=]?)([0-9;]*)([@-~])|\x1b[()].|\x1b\].*?(?:\a|\x1b\\)|\x1b.|(.)", re.S)
HALF_SENT = re.compile(r"\x1b(\[[?>=]?[0-9;]*|_[^\x1b]*\x1b?|\][^\a\x1b]*\x1b?|[()])?$")
ROOT = "renderer-3d"
S = f"{ROOT}/tmp/assets/samples/Models"

# name, columns, rows (0: as many as it needs), what is typed, and for view the seconds to wait and the keys to press
E3D = f"{ROOT}/target/release/e3d"
SHOTS = [
    ("01-view", 100, 32, f"{E3D} view {ROOT}/scenes/street.scene", [2.5, "right", "right", 0.6, " ", 0.6]),
    ("25-deep", 100, 32, f"{E3D} view {ROOT}/examples/deep.scene --gpu", [2.5, "right", "right", 0.6, " ", 0.6]),
    ("26-tmux", 100, 32, f"printf '%s\\n' 'set -g allow-passthrough on' 'set -g default-terminal tmux-256color' 'set -as terminal-features \",*:RGB\"' 'set -g status-style bg=#10081a,fg=#a870ff' 'set -g status-right \"\"' > {ROOT}/tmp/tmux.conf; TERM=xterm-256color TMUX= /opt/homebrew/bin/tmux -S {ROOT}/tmp/tmux.socket -f {ROOT}/tmp/tmux.conf new-session '{E3D} view {ROOT}/examples/deep.scene --gpu'", [3.5, "right", "right", 0.6, " ", 1.0]),
    ("27-help", 100, 0, f"{E3D} help at; {ROOT}/target/release/gltfpane version; {E3D} veiw"),
    ("05-compare", 110, 0, f"{E3D} compare {ROOT}/tmp/hall.png {ROOT}/docs/walkthrough/04-hall-blender.png -o {ROOT}/tmp/difference.png"),
    ("12-tree", 90, 0, f"{E3D} tree {S}/Fox/glTF/Fox.gltf"),
    ("13-at", 90, 0, f"{E3D} at {ROOT}/scenes/street.scene 300 105"),
    ("15-run", 90, 0, f"{E3D} run {ROOT}/scenes/street.scene < {ROOT}/tmp/lines"),
    ("17-scripts", 100, 0, f"{E3D} run < {ROOT}/tmp/script-lines"),
    ("18-check", 120, 0, f"{E3D} check {S}/Duck/glTF/Duck.gltf {S}/SheenChair/glTF/SheenChair.gltf {ROOT}/tmp/half.glb"),
    ("19-broken", 130, 0, f"{E3D} draw {ROOT}/tmp/half.glb -o {ROOT}/tmp/half.png; {E3D} draw {S}/Duck/glTF/Duck.gltf -o {ROOT}/tmp/duck.png --camera nobody"),
    ("20-raw", 90, 0, f"uv run -q --no-project --with numpy python -c \"import numpy; d = numpy.load('{ROOT}/tmp/numbers/depth.npy'); print(d.shape, d[200, 320])\"; " + f"{E3D} at {S}/Duck/glTF/Duck.gltf 320 200"),
    ("21-plain", 120, 0, f"{E3D} at {ROOT}/scenes/street.scene 300 105 | cat; NO_COLOR=1 {E3D} check {S}/Duck/glTF/Duck.gltf"),
    ("22-halves", 80, 26, f"TERM=xterm-256color {E3D} view {ROOT}/scenes/street.scene", [2.5, " ", 0.6]),
    ("23-time", 90, 0, f"time {E3D} draw {S}/FlightHelmet/glTF/FlightHelmet.gltf -o {ROOT}/tmp/flight.png --threads 1"),
    ("24-gpu", 90, 0, f"time {E3D} draw {S}/Sponza/glTF/Sponza.gltf --eye -8,2,0 --look 5,3,0 --fov 60 --size 1920x1080 -o {ROOT}/tmp/one.png --threads 1; echo; time {E3D} draw {S}/Sponza/glTF/Sponza.gltf --eye -8,2,0 --look 5,3,0 --fov 60 --size 1920x1080 -o {ROOT}/tmp/gpu.png --gpu; echo; {E3D} compare {ROOT}/tmp/one.png {ROOT}/tmp/gpu.png"),
]


def png(width, height, rgb):
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + rgb[y * width * 3 : (y + 1) * width * 3] for y in range(height))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 9)) + part(b"IEND", b"")


class Screen:
    """The cells of a terminal, as far as e3d needs one, and the last picture that it was sent."""

    def __init__(self, columns):
        self.columns, self.cells, self.y, self.x, self.ink, self.ground, self.picture, self.held = columns, {}, 0, 0, TEXT, None, None, ""

    def feed(self, text, answer):
        # The end may be half a command. The rest comes with the next part.
        text = self.held + text
        half = HALF_SENT.search(text)
        text, self.held = (text[: half.start()], half[0]) if half else (text, "")
        for m in TOKEN.finditer(text):
            if m[1] is not None:
                self.graphics(dict(k.split("=", 1) for k in m[1].split(",") if "=" in k), m[2], answer)
            elif m[5]:
                self.command(m[3], m[4], m[5], answer)
            elif m[6] == "\n":
                self.y += 1
            elif m[6] == "\r":
                self.x = 0
            elif m[6] == "\t":
                self.x = self.x // 8 * 8 + 8
            elif m[6] and ord(m[6]) >= 32 and not unicodedata.combining(m[6]):
                if self.x == self.columns:
                    self.x, self.y = 0, self.y + 1
                self.cells[self.y, self.x] = (m[6], self.ink, self.ground)
                self.x += 1

    def graphics(self, keys, data, answer):
        if keys.get("a") == "q":
            answer(f"\x1b_Gi={keys['i']};OK\x1b\\")
        elif keys.get("a") == "T":
            width, height = int(keys["s"]), int(keys["v"])
            try:
                pixels = Path(base64.b64decode(data).decode()).read_bytes()
            except FileNotFoundError:
                return  # it is already replaced by a newer one
            # The file may be longer than its picture. S says how many bytes count.
            pixels = pixels[: int(keys.get("S", len(pixels)))]
            if len(pixels) == width * height * 3:
                self.picture = width, height, pixels, int(keys["c"]), int(keys["r"])
                answer(f"\x1b_Gi={keys['i']};OK\x1b\\")

    def command(self, private, numbers, end, answer):
        n = [int(x or 0) for x in numbers.split(";")]
        if end == "H":
            self.y, self.x = max(n[0], 1) - 1, max(n[1] if len(n) > 1 else 1, 1) - 1
        # The next four are what tmux moves with.
        elif end == "d":
            self.y = max(n[0], 1) - 1
        elif end == "G":
            self.x = max(n[0], 1) - 1
        elif end == "C":
            self.x += max(n[0], 1)
        elif end == "X":
            self.cells = {at: c for at, c in self.cells.items() if at[0] != self.y or not self.x <= at[1] < self.x + max(n[0], 1)}
        elif end == "J" or end == "h" and private and 1049 in n:
            self.cells = {}
        elif end == "K":
            self.cells = {at: c for at, c in self.cells.items() if at[0] != self.y or at[1] < self.x}
        elif end == "c" and not private:
            answer("\x1b[?62c")
        elif end == "t" and n[0] == 16:
            answer("\x1b[6;20;10t")
        elif end == "m" and not private:
            while n:
                code = n.pop(0)
                if code == 0:
                    self.ink, self.ground = TEXT, None
                elif code == 39:
                    self.ink = TEXT
                elif code == 49:
                    self.ground = None
                elif code in (38, 48) and len(n) >= 4:
                    colour = "#%02x%02x%02x" % tuple(n[1:4])
                    del n[:4]
                    self.ink, self.ground = (colour, self.ground) if code == 38 else (self.ink, colour)

    def svg(self, rows, title):
        rows = rows or max(y for y, _ in self.cells) + 1
        width, height = self.columns * CELL + 2 * EDGE, rows * LINE + 2 * EDGE
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" font-family="Menlo, ui-monospace, monospace" font-size="{SIZE}"><title>{html.escape(title)}</title><rect width="100%" height="100%" rx="8" fill="{GROUND}"/>']
        places = [at for at, c in self.cells.items() if c[0] == PLACE]
        if places and self.picture:
            wide, high, pixels, columns, lines = self.picture
            y, x = min(places)
            out.append(f'<image x="{EDGE + x * CELL:.2f}" y="{EDGE + y * LINE}" width="{columns * CELL:.2f}" height="{lines * LINE}" preserveAspectRatio="none" href="data:image/png;base64,{base64.b64encode(png(wide, high, pixels)).decode()}"/>')
        for y in range(rows):
            row = [(self.cells.get((y, x), (" ", TEXT, None))) for x in range(self.columns)]
            top = EDGE + y * LINE
            x = 0
            while x < self.columns:
                char, ink, ground = row[x]
                end = x + 1
                while end < self.columns and row[end][1:] == (ink, ground) and (row[end][0] == HALF) == (char == HALF) and row[end][0] != PLACE and (char == HALF or ground or row[end][0] != " " or end + 1 < self.columns and row[end + 1][0] != " " and row[end + 1][1:] == (ink, ground)):
                    end += 1
                left, wide = EDGE + x * CELL, (end - x) * CELL
                # Whole pixels, so that no line shows between two rectangles.
                side = f'x="{round(left)}" width="{round(left + wide) - round(left)}"'
                if ground:
                    out.append(f'<rect {side} y="{top}" height="{LINE}" fill="{ground}"/>')
                if char == HALF:
                    out.append(f'<rect {side} y="{top}" height="{LINE // 2}" fill="{ink}"/>')
                elif char != PLACE and (text := "".join(c[0] for c in row[x:end])).strip():
                    out.append(f'<text x="{left:.2f}" y="{top + 13.5}" fill="{ink}" textLength="{wide:.2f}" lengthAdjust="spacingAndGlyphs" xml:space="preserve">{html.escape(text)}</text>')
                x = end
        return "\n".join(out) + "\n</svg>\n"


def shot(name, columns, rows, typed, keys=()):
    """Types a command into a shell in / and keeps the screen as it is after the last key, or at the end."""
    pictures = not name.endswith("halves")
    master, tty = os.openpty()
    fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack("HHHH", rows or 200, columns, columns * 10, (rows or 200) * 20))
    env = {k: os.environ[k] for k in ("PATH",)} | {"HOME": os.environ["HOME"], "TMPDIR": f"{ROOT}/tmp", "LANG": "en_US.UTF-8", "TERM": "xterm-ghostty", "RAYON_NUM_THREADS": "1"}
    # In a ph pane e3d takes the neon colours that ph's shader lights.
    env |= {"PH_PANE": "1"} if pictures else {}
    program = subprocess.Popen(["/bin/sh", "-c", typed], cwd="/", env=env, stdin=tty, stdout=tty, stderr=tty, start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    screen, letters = Screen(columns), __import__("codecs").getincrementaldecoder("utf-8")("replace")
    # A terminal without pictures answers what it is and nothing about pictures.
    answer = lambda text: os.write(master, text.encode()) if pictures or text.startswith("\x1b[?62") else None

    def listen(seconds):
        end = time.time() + seconds
        while time.time() < end:
            # Once the program is gone there is always something to read, and it is nothing.
            if part := os.read(master, 1 << 20) if select.select([master], [], [], 0.02)[0] else b"":
                screen.feed(letters.decode(part), answer)
            elif program.poll() is not None:
                return

    if keys:
        for key in keys:
            listen(key) if isinstance(key, float) else os.write(master, KEYS.get(key, key).encode())
        picture = screen.svg(rows, typed)
        os.write(master, b"q")
        listen(10)
    else:
        listen(120)
        picture = screen.svg(rows, typed)
    code = program.wait(10)
    os.close(tty), os.close(master)
    (HERE / f"{name}.svg").write_text(picture)
    print(f"{name}: exit {code}, {len(picture) // 1024} KB")


if __name__ == "__main__":
    for each in SHOTS:
        if not sys.argv[1:] or each[0] in sys.argv[1:]:
            shot(*each)
