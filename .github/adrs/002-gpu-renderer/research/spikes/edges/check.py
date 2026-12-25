"""Asks `edges` all questions of a file, and says what is over the limits. e3d itself, asked live, is the source of truth.

python3 check.py EDGES QUESTIONS [more words for every question, such as fault=corner]
"""
import json
import os
import re
import subprocess
import sys
from collections import defaultdict

program, questions, *more = sys.argv[1:]
lines = [" ".join([line.strip(), *more]) for line in open(questions)]
out = subprocess.run([program], input="\n".join(lines) + "\n", capture_output=True, text=True, env={**os.environ, "RAYON_NUM_THREADS": "1"}, check=True)
sums, bad = defaultdict(lambda: defaultdict(float)), 0
for line, answer in zip(lines, map(json.loads, out.stdout.splitlines()), strict=True):
    kind, name = re.search(r"kind=(\S+)", line)[1], re.search(r"([^/]+)\.gltf", line)[1]
    if "error" in answer:
        print(f"  {name}: {answer['error']}")
        bad += 1
        continue
    s = sums[kind]
    for key in ("samples", "hit", "other", "other_node", "copy_wrong", "left"):
        s[key] += answer[key]
    s["scenes"] += 1
    s["by_depth"] += answer["by_depth"][0]
    s["step"], s["of_limit"] = max(s["step"], answer["by_step"][1]), max(s["of_limit"], answer["of_limit"])
    # Rows of a closed shape that show what is behind it.
    s["holes"] += answer["holes"][1] if kind == "closed" else 0
    wrong = answer["left"] or answer["copy_wrong"] or answer["of_limit"] > 1 or kind == "closed" and answer["holes"][1]
    bad += bool(wrong)
    if wrong and not more or answer["by_depth"][0] and kind in ("real", "model"):
        print(f"  {name}: {answer}")
for kind, s in sums.items():
    print(f"{kind:12} {s['scenes']:3.0f} scenes  {s['hit']:9.0f} hit  {s['other']:7.0f} other  {s['other_node']:6.0f} other node  step {s['step']:.5f}  depth {s['of_limit']:.3f} of its limit  left {s['left']:.0f}  holes {s['holes']:.0f}")
print(f"{bad} of {len(lines)} scenes over a limit")
sys.exit(bad > 0)
