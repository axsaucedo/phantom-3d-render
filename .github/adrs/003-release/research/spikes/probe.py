"""Runs inside a terminal: probe.py OUT STEP...   and writes what the terminal said to OUT as JSON.

STEP is ask, or HOW:MEDIUM:SECONDS[:PER_SECOND] with HOW plain or tmux (wrapped for allow-passthrough) and MEDIUM file, png, png+hold (the terminal holds its screen meanwhile) or png+two (two numbers in turn, and the cells change to the new one when it is whole), or hold:SECONDS, which leaves the last picture on the screen, or id:NUMBER, the number of the picture from here on. From 256 on its cells need a true colour.
Every picture asks for an answer (q=0), and the next one is sent when that came or half a second is over. So the rate is what the terminal says it took.
"""
import base64, fcntl, json, os, select, struct, sys, termios, time, tty
from pathlib import Path

out, steps = Path(sys.argv[1]), sys.argv[2:]
here = out.parent
W, H, C, R = 640, 400, 64, 20
PLACE = chr(0x10EEEE)
MARKS = [chr(c) for a, b in [(0x305, 0x305), (0x30D, 0x30E), (0x310, 0x310), (0x312, 0x312), (0x33D, 0x33F), (0x346, 0x346), (0x34A, 0x34C), (0x350, 0x352), (0x357, 0x357), (0x35B, 0x35B), (0x363, 0x36F)] for c in range(a, b + 1)]
ID = 77  # under 256, so that the colour of its cells is one of the palette and no multiplexer rounds it
said = {}


def send(data):
    data = memoryview(data)
    while data:
        data = data[os.write(1, data) :]


def hear(seconds, until=lambda got: False):
    got, end = b"", time.time() + seconds
    while time.time() < end and not until(got):
        if select.select([0], [], [], 0.002)[0]:
            got += os.read(0, 1 << 16)
    return got


def wrap(how, data):
    return b"\x1bPtmux;" + data.replace(b"\x1b", b"\x1b\x1b") + b"\x1b\\" if how == "tmux" else data


def apc(keys, data=b""):
    return b"\x1b_G" + keys.encode() + (b";" + data if data else b"") + b"\x1b\\"


def ask(name, data, seconds=1.0, until=lambda got: False):
    start = time.time()
    send(data)
    got = hear(seconds, until)
    said[name] = {"got": got.decode("latin1"), "ms": round((time.time() - start) * 1000, 1)}


def questions():
    dot = here / "dot.rgb"
    dot.write_bytes(bytes(3))
    name = base64.b64encode(str(dot).encode())
    da = lambda got: got.endswith(b"c") and b"\x1b[?" in got
    ask("version, DA1", b"\x1b[>0q\x1b[c", until=da)
    ask("cell, DA1", b"\x1b[16t\x1b[c", until=da)
    ask("file, DA1", apc("a=q,U=1,i=31,s=1,v=1,f=24,t=f", name) + b"\x1b[c", until=da)
    ask("file that is not there, DA1", apc("a=q,U=1,i=32,s=1,v=1,f=24,t=f", base64.b64encode(b"/nowhere/x")) + b"\x1b[c", until=da)
    ask("data, DA1", apc("a=q,U=1,i=33,s=1,v=1,f=24,t=d", b"AAAA") + b"\x1b[c", until=da)
    ask("DA1 then the wrapped file", b"\x1b[c" + wrap("tmux", apc("a=q,U=1,i=34,s=1,v=1,f=24,t=f", name)), until=lambda got: b"i=34" in got)
    ask("wrapped data", wrap("tmux", apc("a=q,U=1,i=35,s=1,v=1,f=24,t=d", b"AAAA")), until=lambda got: b"i=35" in got)
    ask("wrapped DA1", wrap("tmux", b"\x1b[c"), until=da)


def cells(clear="\x1b[2J"):
    colour = f"5;{ID}" if ID < 256 else "2;%d;%d;%d" % tuple(ID.to_bytes(3, "big"))
    rows = [f"\x1b[{y + 1};1H\x1b[38;{colour}m{PLACE}{MARKS[y]}{MARKS[0]}{PLACE * (C - 1)}" for y in range(R)]
    send((clear + "".join(rows) + "\x1b[0m").encode())


def commands(medium, n):
    keys = f"a=T,U=1,i={ID},c={C},r={R}"
    if medium == "file":
        file = here / f"p{n % 8}.rgb"
        file.write_bytes(raw[n % len(raw)])
        return [apc(f"{keys},f=24,s={W},v={H},t=f", base64.b64encode(str(file).encode()))]
    data = base64.b64encode(pngs[n % len(pngs)])
    parts = [data[i : i + 4096] for i in range(0, len(data), 4096)]
    all = [apc(f"{keys},f=100,t=d,m={int(len(parts) > 1)}", parts[0])] + [apc(f"m={int(i < len(parts) - 1)}", p) for i, p in enumerate(parts) if i]
    return [b"\x1b[?2026h"] + all + [b"\x1b[?2026l"] if medium == "png+hold" else all


def pictures(step, how, medium, seconds, pace=0):
    global ID
    cells()
    hear(0.3)
    n, took, bad, start = 0, [], [], time.time()
    while time.time() - start < seconds:
        time.sleep(max(0, start + n / pace - time.time()) if pace else 0)
        before = time.time()
        if medium == "png+two":
            ID = 77 + n % 2
        send(b"".join(wrap(how, c) for c in commands(medium, n)))
        got = hear(0.5, lambda got: got.endswith(b"\x1b\\"))
        (took if b";OK" in got else bad).append(round((time.time() - before) * 1000, 1) if b";OK" in got else got.decode("latin1"))
        if medium == "png+two":
            cells("")
        n += 1
    took.sort()
    said[step] = {"sent": n, "ok": len(took), "per second": round(len(took) / (time.time() - start), 1), "ms middle": took[len(took) // 2] if took else None, "ms worst": took[-1] if took else None, "bad": bad[:3], "load": round(os.getloadavg()[0])}


if __name__ == "__main__":
    raw, pngs = [f.read_bytes() for f in sorted(here.glob("frame*.rgb"))], [f.read_bytes() for f in sorted(here.glob("frame*.png"))]
    before, last = termios.tcgetattr(0), "plain"
    tty.setraw(0)
    try:
        said["size"] = struct.unpack("HHHH", fcntl.ioctl(1, termios.TIOCGWINSZ, bytes(8)))
        send(b"\x1b[?1049h\x1b[?25l\x1b[2J")
        for step in steps:
            how, *more = step.split(":")
            if how == "ask":
                questions()
            elif how == "id":
                ID = int(more[0])
            elif how == "hold":
                out.with_suffix(".held").write_text("")
                time.sleep(float(more[0]))
            else:
                pictures(step, how, more[0], *map(float, more[1:]))
                last = how
            out.write_text(json.dumps(said, indent=1))
        # Else a later program with the same number would seem to show pictures.
        send(wrap(last, apc(f"a=d,d=I,i={ID},q=2")) + b"\x1b[0m\x1b[?25h\x1b[?1049l")
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, before)
    out.write_text(json.dumps(said, indent=1))
    out.with_suffix(".done").write_text("")
