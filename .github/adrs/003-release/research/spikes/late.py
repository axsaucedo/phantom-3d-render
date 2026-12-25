# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow"]
# ///
"""Is a picture still whole when the terminal reads it late, and when the pane changes its size? uv run late.py, with E3D_PROGRAM as in cost.py."""
import base64, os, shutil, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "check"))
from film import street
from tool import CLEAN, E3D, TMP
from view import PICTURE, TRUCK, Terminal, own_camera, drawn

import re


class Late(Terminal):
    """Reads each picture at once, and again so many milliseconds later."""

    late, waits, seen = (50, 100, 200, 240, 300, 400), [], {}

    def answer(self, part):
        super().answer(part)
        for m in re.finditer(PICTURE.pattern, part):
            keys = dict(k.split(b"=", 1) for k in m[1].split(b",") if b"=" in k)
            if keys.get(b"a") == b"T":
                size = int(keys[b"s"]) * int(keys[b"v"]) * 3
                file = Path(base64.b64decode(m[2]).decode())
                now = file.read_bytes()
                self.last = ((int(keys[b"s"]), int(keys[b"v"])), now[:size], len(now))
                self.short = getattr(self, "short", 0) + (len(now) < size)
                self.waits += [(time.time() + ms / 1000, ms, file, now[:size]) for ms in self.late]
        self.pictures = self.pictures[-1:]

    def again(self):
        due = [w for w in self.waits if w[0] <= time.time()]
        self.waits = [w for w in self.waits if w not in due]
        for _, ms, file, was in due:
            is_ = file.read_bytes()[: len(was)] if file.exists() else b""
            what = "whole" if is_ == was else "short" if len(is_) < len(was) else "other"
            self.seen[ms, what] = self.seen.get((ms, what), 0) + 1


files = TMP / "late"
shutil.rmtree(files, ignore_errors=True)
files.mkdir(parents=True)
(TMP / "view").mkdir(exist_ok=True)  # where `drawn` puts its pictures
env = CLEAN | {"TMPDIR": str(files), "RAYON_NUM_THREADS": "1"}
t = Late(E3D, "view", street("late"), "--threads", "1", "--gpu", "--size", "640x400", env=env)
t.listen(2)
t.waits, t.seen = [], {}
end = time.time() + 8
while time.time() < end:
    t.listen(0.004)
    t.again()
for ms in t.late:
    print(f"read {ms:3} ms late:", {what: n for (m, what), n in sorted(t.seen.items()) if m == ms})
print("short when read at once:", t.short)
t.key("q")
print("ended", t.ended())

t = Late(E3D, "view", TRUCK, "--threads", "1", "--eye", "4,2.5,6", "--look", "0,1,0", env=env)
t.short = 0
for rows, columns in ((30, 100), (12, 30), (30, 100), (40, 60), (8, 90), (30, 100)):
    t.resize(rows, columns)
    t.listen(2.5)
    size, picture, length = t.last
    want = drawn(TRUCK, size, own_camera((4, 2.5, 6), (0, 1, 0)))[0]
    want = want if isinstance(want, bytes) else bytes(want)
    print(f"pane {columns}x{rows}: picture {size}, file {length} bytes, needed {len(picture)}, that of draw: {picture == want}")
print("short files", t.short)
t.key("q")
print("ended", t.ended())
