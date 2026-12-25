# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.0.0"]
# ///
"""Runs e3d in a pseudo-terminal and writes what it shows as an SVG: uv run docs/walkthrough/render.py [NAME...]

The commands are those of WALKTHROUGH.md, with the full paths of the checkout on the owner's Mac, run from /.
A picture that e3d view sends with the kitty protocol is put where the terminal would show it. Nothing here is drawn by hand.
"""
import base64, fcntl, html, os, select, struct, subprocess, sys, termios, time, zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from film import PLACE, TEXT, Screen

CELL, LINE, SIZE, EDGE = 8.43, 18, 14, 16  # the width of a Menlo cell at 14 px, and the space round it
GROUND = "#0a0612"
KEYS = {"left": "\x1b[D", "right": "\x1b[C", "up": "\x1b[A", "down": "\x1b[B"}
HALF = chr(0x2580)
ROOT = "renderer-3d"
S = f"{ROOT}/tmp/assets/samples/Models"

# name, columns, rows (0: as many as it needs), what is typed, and for view the seconds to wait and the keys to press
E3D = f"{ROOT}/target/release/e3d"
SHOTS = [
    ("01-view", 100, 32, f"{E3D} view {ROOT}/scenes/street.scene", [2.5, "right", "right", 0.6, " ", 0.6]),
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


def svg(screen, rows, title):
    rows = rows or max(y for y, _ in screen.cells) + 1
    width, height = screen.columns * CELL + 2 * EDGE, rows * LINE + 2 * EDGE
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" font-family="Menlo, ui-monospace, monospace" font-size="{SIZE}"><title>{html.escape(title)}</title><rect width="100%" height="100%" rx="8" fill="{GROUND}"/>']
    places = [at for at, c in screen.cells.items() if c[0] == PLACE]
    if places and screen.picture:
        wide, high, pixels, columns, lines = screen.picture
        y, x = min(places)
        out.append(f'<image x="{EDGE + x * CELL:.2f}" y="{EDGE + y * LINE}" width="{columns * CELL:.2f}" height="{lines * LINE}" preserveAspectRatio="none" href="data:image/png;base64,{base64.b64encode(png(wide, high, pixels)).decode()}"/>')
    for y in range(rows):
        row = [(screen.cells.get((y, x), (" ", TEXT, None))) for x in range(screen.columns)]
        top = EDGE + y * LINE
        x = 0
        while x < screen.columns:
            char, ink, ground = row[x]
            end = x + 1
            while end < screen.columns and row[end][1:] == (ink, ground) and (row[end][0] == HALF) == (char == HALF) and row[end][0] != PLACE and (char == HALF or ground or row[end][0] != " " or end + 1 < screen.columns and row[end + 1][0] != " " and row[end + 1][1:] == (ink, ground)):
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
        picture = svg(screen, rows, typed)
        os.write(master, b"q")
        listen(10)
    else:
        listen(120)
        picture = svg(screen, rows, typed)
    code = program.wait(10)
    os.close(tty), os.close(master)
    (HERE / f"{name}.svg").write_text(picture)
    print(f"{name}: exit {code}, {len(picture) // 1024} KB")


if __name__ == "__main__":
    for each in SHOTS:
        if not sys.argv[1:] or each[0] in sys.argv[1:]:
            shot(*each)
