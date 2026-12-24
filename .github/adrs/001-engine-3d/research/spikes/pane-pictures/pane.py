"""Runs in a pane: python3 pane.py HOW WIDTH HEIGHT PER_SECOND COUNT SECONDS OUT

HOW is data, file or half (half-block characters over the whole pane). With "+hold" the pane is held (synchronised output) while a picture is sent. PER_SECOND 0 is as fast as the pane takes them.
Every picture is another one: its number is in its first pixels. OUT gets when each was written, as JSON.
"""
import base64, json, os, pathlib, struct, sys, time

how, w, h, rate, count, seconds, out = sys.argv[1], *map(int, sys.argv[2:7]), pathlib.Path(sys.argv[7])
how, hold = how.removesuffix("+hold"), how.endswith("+hold")
# The protocol's marks for row and column 0 to 60, as in src/pictures.rs of ph.
RANGES = [(0x305, 0x305), (0x30D, 0x30E), (0x310, 0x310), (0x312, 0x312), (0x33D, 0x33F), (0x346, 0x346), (0x34A, 0x34C), (0x350, 0x352), (0x357, 0x357), (0x35B, 0x35B), (0x363, 0x36F), (0x483, 0x487), (0x592, 0x595), (0x597, 0x599), (0x59C, 0x5A1), (0x5A8, 0x5A9)]
MARKS = [chr(c) for a, b in RANGES for c in range(a, b + 1)]
PLACE, HALF = chr(0x10EEEE), chr(0x2580)


def write(b):
    b = memoryview(b)
    while b:
        b = b[os.write(1, b):]


def stamp(n):
    return b"PIC!" + struct.pack(">Q", n)


time.sleep(1.5)
cols, rows = os.get_terminal_size()
write(b"\x1b[2J\x1b[?25l")
if how != "half":
    # A cell of the window that watches is 10 by 20 pixels, so nothing is scaled.
    c, r = w // 10, h // 20
    keys = f"a=T,U=1,q=2,i=7,f=24,s={w},v={h},c={c},r={r}"
    cells = "".join(f"\x1b[{y + 1};1H\x1b[38;2;0;0;7m" + PLACE + MARKS[y] + MARKS[0] + PLACE * (c - 1) for y in range(r))
    write(cells.encode() + b"\x1b[0m")
    raw = [os.urandom(w * h * 3) for _ in range(4)]
if how == "data":
    tails = []
    for b in raw:
        d = base64.b64encode(b)
        parts = [d[i:i + 4096] for i in range(0, len(d), 4096)]
        tails.append((parts[0][16:], b"".join(b"\x1b_Gm=%d;%s\x1b\\" % (i < len(parts) - 2, p) for i, p in enumerate(parts[1:]))))

done = []
start = time.time()
n = 0
while n < count and time.time() - start < seconds:
    if rate:
        time.sleep(max(0, start + n / rate - time.time()))
    if hold:
        write(b"\x1b[?2026h")
    if how == "data":
        first, rest = tails[n % 4]
        write(b"\x1b_G%s,m=1;%s%s\x1b\\%s" % (keys.encode(), base64.b64encode(stamp(n)), first, rest))
    elif how == "file":
        # Eight names in turn: whoever is behind still finds a whole picture.
        f = out.parent / f"pic{n % 8}.rgb"
        f.write_bytes(stamp(n) + raw[n % 4][12:])
        write(b"\x1b_G%s,t=f;%s\x1b\\" % (keys.encode(), base64.b64encode(str(f).encode())))
    else:
        px = lambda x, y: f"{(x * 2 + n * 3) % 256};{(y * 4 + n * 5) % 256};{(x + y + n * 7) % 256}"
        frame = "".join(f"\x1b[{y + 1};1H" + "".join(f"\x1b[38;2;{px(x, 2 * y)};48;2;{px(x, 2 * y + 1)}m{HALF}" for x in range(cols)) for y in range(rows))
        write(b"\x1b[?2026h" + frame.encode() + b"\x1b[?2026l")
    if hold:
        write(b"\x1b[?2026l")
    done.append(time.time())
    n += 1
out.write_text(json.dumps({"start": start, "done": done, "cells": [cols, rows]}))
time.sleep(1)
