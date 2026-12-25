# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.3.5", "pillow==12.0.0"]
# ///
"""Records e3d view in a terminal of its own and writes the film of the README: uv run docs/film.py

Every picture and every character is what e3d sent. Only the bar with the command above them is drawn here.
It takes the GPU, so that one core is enough for a picture every time it needs one.
"""
import base64, fcntl, os, re, select, struct, subprocess, termios, time, unicodedata
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent

COLUMNS, ROWS, WIDE, HIGH, BAR = 80, 25, 10, 20, 30
RATE, LONG = 12.5, 8  # the scene repeats after 8 seconds
COMMAND = f"view examples/deep.scene --gpu --smooth 3 --size {COLUMNS * WIDE}x{(ROWS - 1) * HIGH}".split()
TMP = ROOT / "tmp/film"
FONT = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 15)
TEXT, PLACE = "#e6e6e6", chr(0x10EEEE)  # the colour of plain text, and the character that stands for a piece of a picture
TOKEN = re.compile(r"\x1b_G([^;\x1b]*);?([^\x1b]*)\x1b\\|\x1b\[([?>=]?)([0-9;]*)([@-~])|\x1b.|(.)", re.S)
HALF_SENT = re.compile(r"\x1b(\[[?>=]?[0-9;]*|_[^\x1b]*\x1b?)?$")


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
            if len(pixels) == width * height * 3:
                self.picture = width, height, pixels, int(keys["c"]), int(keys["r"])

    def command(self, private, numbers, end, answer):
        n = [int(x or 0) for x in numbers.split(";")]
        if end == "H":
            self.y, self.x = max(n[0], 1) - 1, max(n[1] if len(n) > 1 else 1, 1) - 1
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
                elif code in (38, 48) and len(n) >= 4:
                    colour = "#%02x%02x%02x" % tuple(n[1:4])
                    del n[:4]
                    self.ink, self.ground = (colour, self.ground) if code == 38 else (self.ink, colour)


def record(seconds):
    """What the terminal shows, each time it changes: (the clock of the scene, the picture, the line below)."""
    master, tty = os.openpty()
    fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, COLUMNS * WIDE, ROWS * HIGH))
    env = {"PATH": os.environ["PATH"], "TMPDIR": str(TMP), "LANG": "en_US.UTF-8", "TERM": "xterm-ghostty", "RAYON_NUM_THREADS": "1"}
    program = subprocess.Popen([ROOT / "target/release/e3d", *COMMAND], cwd=ROOT, env=env, stdin=tty, stdout=tty, stderr=tty, start_new_session=True)
    screen, shown, end, held = Screen(COLUMNS), [], time.time() + seconds, b""
    while time.time() < end and program.poll() is None:
        if not select.select([master], [], [], 0.05)[0]:
            continue
        held += os.read(master, 1 << 20)
        # e3d marks the end of each picture and its line, so nothing is taken half.
        whole = held.rfind(b"\x1b[?2026l")
        if whole < 0 and b"\x1b[c" not in held:
            continue
        cut = whole + 8 if whole >= 0 else len(held)
        screen.feed(held[:cut].decode(), lambda text: os.write(master, text.encode()))
        held = held[cut:]
        line = [screen.cells.get((ROWS - 1, x), (" ", "#e6e6e6", None)) for x in range(COLUMNS)]
        words = "".join(c[0] for c in line).split()
        if screen.picture and "s" in words:
            shown.append((float(words[words.index("s") - 1]), screen.picture, line))
    os.write(master, b"q")
    # It can only end when what it still says is read.
    while program.poll() is None:
        if select.select([master], [], [], 0.05)[0]:
            os.read(master, 1 << 20)
    return shown


def window(picture, line):
    """The picture where its cells are, the line below, and a bar with the command above."""
    wide, high, pixels, *_ = picture
    out = Image.new("RGB", (COLUMNS * WIDE, BAR + ROWS * HIGH), (10, 6, 18))
    out.paste(Image.frombytes("RGB", (wide, high), pixels), (0, BAR))
    draw = ImageDraw.Draw(out)
    draw.rectangle((0, 0, out.width, BAR - 1), (24, 14, 40))
    draw.text((14, 6), "❯", (168, 112, 255), FONT)
    draw.text((32, 6), " ".join(["e3d", *COMMAND]), (230, 230, 230), FONT)
    top = BAR + (ROWS - 1) * HIGH
    for x, (char, ink, ground) in enumerate(line):
        if ground:
            draw.rectangle((x * WIDE, top, x * WIDE + WIDE - 1, top + HIGH - 1), ImageColor.getrgb(ground))
        if char == "━":
            # Drawn, since the letter is narrower than the cell and would leave gaps.
            draw.rectangle((x * WIDE, top + 9, x * WIDE + WIDE - 1, top + 10), ImageColor.getrgb(ink))
        elif char not in (" ", PLACE):
            draw.text((x * WIDE, top + 1), char, ImageColor.getrgb(ink), FONT)
    return out


if __name__ == "__main__":
    TMP.mkdir(parents=True, exist_ok=True)
    shown = record(3 * LONG)

    def loop(start):
        """One whole loop from there, and how far a picture in it is from its time at most."""
        times = [start + i / RATE for i in range(round(LONG * RATE))]
        frames = [min(shown, key=lambda s: abs(s[0] - t)) for t in times]
        return max(abs(f[0] - t) for f, t in zip(frames, times)), frames

    # The machine is shared, so the evenest loop is taken.
    late, frames = min((loop(1 + i / 4) for i in range(int(4 * (shown[-1][0] - LONG - 1)))), key=lambda found: found[0])
    print(f"{len(shown)} pictures recorded, {len(frames)} taken, none more than {late * 1000:.0f} ms from its time")
    assert late < 0.04, "the machine was too busy: run it again"
    first = window(*frames[0][1:])
    first.save(TMP / "first.png")
    film = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{first.width}x{first.height}", "-r", str(RATE), "-i", "-"]
    colours = "split[a][b];[a]palettegen=max_colors=200:stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
    file = ROOT / "docs/deep.gif"
    subprocess.run([*film, "-filter_complex", colours, "-loop", "0", file], input=b"".join(window(*f[1:]).tobytes() for f in frames), check=True)
    print(f"{file.name}: {file.stat().st_size / 1e6:.2f} MB")
