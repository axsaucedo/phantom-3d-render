#!/usr/bin/env python3
"""Runs e3d in a pseudo-terminal and writes what it shows as an SVG: python3 docs/walkthrough/render.py [NAME...]

The commands are those of WALKTHROUGH.md, run from the root of the repository after make setup and make build.
A picture that e3d view sends with the kitty protocol is put where the terminal would show it. Nothing here is drawn by hand.
With the word film it writes docs/film.svg, the film at the top of the README, from one session of e3d view.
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
ROOT = HERE.parent.parent
S = "tmp/assets/samples/Models"
# What the blocks of WALKTHROUGH.md write before the commands below read it.
BEFORE = f"""mkdir -p tmp
printf '%s\\n' 'step 0.5' 'set street/lamp power=60 color=1,0.3,0.5' 'remove street/truck/Yup2Zup/Cesium_Milk_Truck/duck' 'draw tmp/later.png' 'set street/nobody pos=0,0,0' > tmp/lines
printf '%s\\n' 'add world node' 'add world/child node' 'script world/child probe' 'script world probe on=frame do="remove world/child"' 'step 0.04' 'step 0.04' > tmp/script-lines
head -c 60000 {S}/Duck/glTF-Binary/Duck.glb > tmp/half.glb
target/release/e3d draw {S}/DamagedHelmet/glTF/DamagedHelmet.gltf -o tmp/sun.png --eye 2.0415,1.4497,3.1792 --look 0.1092,0.0006,-0.0412 --fov 45.8366 --size 480x360 --ambient 0 --smooth 8 --background 0.00518,0.00243,0.01033
target/release/e3d raw {S}/Duck/glTF/Duck.gltf -o tmp/numbers --show depth,normal,node
"""

# name, columns, rows (0: as many as it needs), what is typed, and for view the seconds to wait and the keys to press
E3D = "target/release/e3d"
SHOTS = [
    ("01-view", 100, 32, f"{E3D} view scenes/street.scene", [2.5, "right", "right", 0.6, " ", 0.6]),
    ("25-deep", 100, 32, f"{E3D} view examples/deep.scene --gpu", [2.5, "right", "right", 0.6, " ", 0.6]),
    ("26-tmux", 100, 32, f"printf '%s\\n' 'set -g allow-passthrough on' 'set -g default-terminal tmux-256color' 'set -as terminal-features \",*:RGB\"' 'set -g status-style bg=#10081a,fg=#a870ff' 'set -g status-right \"\"' > tmp/tmux.conf; TERM=xterm-256color TMUX= tmux -S tmp/tmux.socket -f tmp/tmux.conf new-session '{E3D} view examples/deep.scene --gpu'", [3.5, "right", "right", 0.6, " ", 1.0]),
    ("27-help", 100, 0, f"{E3D} help at; {E3D} version; {E3D} veiw"),
    ("05-compare", 110, 0, f"{E3D} compare tmp/sun.png docs/walkthrough/04-helmet-blender.png -o tmp/difference.png"),
    ("12-tree", 90, 0, f"{E3D} tree {S}/Fox/glTF/Fox.gltf"),
    ("13-at", 90, 0, f"{E3D} at scenes/street.scene 300 105"),
    ("15-run", 90, 0, f"{E3D} run scenes/street.scene < tmp/lines"),
    ("17-scripts", 100, 0, f"{E3D} run < tmp/script-lines"),
    ("18-check", 120, 0, f"{E3D} check {S}/Duck/glTF/Duck.gltf {S}/SheenChair/glTF/SheenChair.gltf tmp/half.glb"),
    ("19-broken", 130, 0, f"{E3D} draw tmp/half.glb -o tmp/half.png; {E3D} draw {S}/Duck/glTF/Duck.gltf -o tmp/duck.png --camera nobody"),
    ("20-raw", 90, 0, f"uv run -q --no-project --with numpy python -c \"import numpy; d = numpy.load('tmp/numbers/depth.npy'); print(d.shape, d[200, 320])\"; " + f"{E3D} at {S}/Duck/glTF/Duck.gltf 320 200"),
    ("21-plain", 120, 0, f"{E3D} at scenes/street.scene 300 105 | cat; NO_COLOR=1 {E3D} check {S}/Duck/glTF/Duck.gltf"),
    ("22-halves", 80, 26, f"TERM=xterm-256color {E3D} view scenes/street.scene", [2.5, " ", 0.6]),
    ("23-time", 90, 0, f"time {E3D} draw {S}/FlightHelmet/glTF/FlightHelmet.gltf -o tmp/flight.png --threads 1"),
    ("24-gpu", 90, 0, f"time {E3D} draw {S}/DamagedHelmet/glTF/DamagedHelmet.gltf --eye 1.5,1,2.3 --look 0,0,0 --size 1920x1080 -o tmp/one.png --threads 1; echo; time {E3D} draw {S}/DamagedHelmet/glTF/DamagedHelmet.gltf --eye 1.5,1,2.3 --look 0,0,0 --size 1920x1080 -o tmp/gpu.png --gpu; echo; {E3D} compare tmp/one.png tmp/gpu.png"),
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
        elif end == "J" or end in "hl" and private and 1049 in n:
            # The other screen starts empty, and the first one is empty here when the program comes back to it.
            self.cells, self.picture, self.y, self.x = {}, None, 0, 0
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
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" font-family="Menlo, ui-monospace, monospace" font-size="{SIZE}"><title>{html.escape(title)}</title><rect width="100%" height="100%" rx="8" fill="{GROUND}"/>\n{self.body(rows)}\n</svg>\n'

    def body(self, rows):
        """The picture and the cells, without the frame around them."""
        out = []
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
        return "\n".join(out)


def start(columns, rows, typed, pictures=True):
    """Types a command into a shell at the root of the repository. Gives the screen, a way to listen for some seconds, and the ends to press keys and to close."""
    master, tty = os.openpty()
    fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack("HHHH", rows or 200, columns, columns * 10, (rows or 200) * 20))
    # Nothing of the machine but where its programs are. One core for each e3d, since others may share the machine.
    env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "TMPDIR": str(ROOT / "tmp"), "LANG": "en_US.UTF-8", "TERM": "xterm-ghostty", "RAYON_NUM_THREADS": "1"}
    program = subprocess.Popen(["/bin/sh", "-c", typed], cwd=ROOT, env=env, stdin=tty, stdout=tty, stderr=tty, start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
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

    def close():
        code = program.wait(10)
        os.close(tty), os.close(master)
        return code

    return screen, listen, lambda key: os.write(master, KEYS.get(key, key).encode()), close


def shot(name, columns, rows, typed, keys=()):
    """Keeps the screen as it is after the last key, or at the end."""
    screen, listen, press, close = start(columns, rows, typed, pictures=not name.endswith("halves"))
    if keys:
        for key in keys:
            listen(key) if isinstance(key, float) else press(key)
        picture = screen.svg(rows, typed)
        press("q")
        listen(10)
    else:
        listen(120)
        picture = screen.svg(rows, typed)
    code = close()
    (HERE / f"{name}.svg").write_text(picture)
    print(f"{name}: exit {code}, {len(picture) // 1024} KB")


# The story of the film: what is said under the picture, the keys that are pressed, and how many pictures are kept after them.
FILM_TYPED = f"{E3D} view examples/deep.scene --size 480x300; {E3D} at examples/deep.scene 320 200"
FILM = [("e3d view examples/deep.scene", "the scene moves by itself", [], 5), ("right arrow, twice", "the camera turns", ["right", "right"], 3), ("+ and +", "closer", ["+", "+"], 3),
        ("space", "time stops", [" "], 2), ("space", "and goes on", [" "], 2), ("- and -, left arrow twice", "back to where it was", ["-", "-", "left", "left"], 3)]


def film():
    """One session of e3d view in a pseudo-terminal, a picture every 0.4 seconds, shown one after the other. Then what e3d at says about a pixel of the same scene."""
    columns, rows = 80, 25
    screen, listen, press, close = start(columns, rows, FILM_TYPED)
    listen(2.5)
    shots = []
    for typed, label, keys, count in FILM:
        for key in keys:
            press(key)
        for _ in range(count):
            listen(0.4)
            shots.append((typed, label, 0.4, screen.body(rows)))
        shots[-1] = (*shots[-1][:2], 1.2, shots[-1][3])
    press("q")
    listen(60)
    shots.append(("q, then: e3d at examples/deep.scene 320 200", "what is at a pixel", 5.0, screen.body(rows)))
    code = close()
    width, height = columns * CELL + 2 * EDGE, rows * LINE + 2 * EDGE + 30
    total, at = sum(s[2] for s in shots), 0
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" font-family="Menlo, ui-monospace, monospace" font-size="{SIZE}"><title>{html.escape(FILM_TYPED)}</title><rect width="100%" height="100%" rx="8" fill="{GROUND}"/>']
    for n, (typed, label, seconds, body) in enumerate(shots):
        a, b = at / total, (at + seconds) / total
        at += seconds
        last = n == len(shots) - 1
        values, times = ("visible;hidden", f"0;{b:.4f}") if n == 0 else ("hidden;visible", f"0;{a:.4f}") if last else ("hidden;visible;hidden", f"0;{a:.4f};{b:.4f}")
        # Where nothing is animated the last screen stays.
        out.append(f'<g visibility="{"visible" if last else "hidden"}"><animate attributeName="visibility" values="{values}" keyTimes="{times}" dur="{total:.2f}s" calcMode="discrete" repeatCount="indefinite"/>')
        out.append(body)
        out.append(f'<text x="{EDGE}" y="{height - 16}" fill="#ff5e87">{html.escape(typed)}</text><text x="{width - EDGE:.0f}" y="{height - 16}" fill="#969696" text-anchor="end">{html.escape(label)}</text></g>')
    picture = "\n".join(out) + "\n</svg>\n"
    (HERE.parent / "film.svg").write_text(picture)
    print(f"film: exit {code}, {len(shots)} pictures, {total:.1f} s, {len(picture) // 1024} KB")


if __name__ == "__main__":
    if sys.argv[1:] == ["film"]:
        sys.exit(film())
    subprocess.run(["/bin/sh", "-ec", BEFORE], cwd=ROOT, check=True, env=os.environ | {"RAYON_NUM_THREADS": "1"})
    for each in SHOTS:
        if not sys.argv[1:] or each[0] in sys.argv[1:]:
            shot(*each)
