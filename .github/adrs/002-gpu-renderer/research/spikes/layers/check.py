"""Asks `layers` all questions of a file, and says what is over the limits. e3d itself, asked live, is the source of truth.

python3 check.py LAYERS QUESTIONS [more words for every question, such as fault=twins]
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
sums, top, bad, miscounted = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float)), 0, 0
for line, answer in zip(lines, map(json.loads, out.stdout.splitlines()), strict=True):
    kind, name = re.search(r"kind=(\S+)", line)[1], re.search(r"([^/]+)\.gltf", line)[1]
    if "error" in answer:
        print(f"  {name}: {answer['error']}")
        bad += 1
        continue
    for key in ("covered", "surfaces", "other", "swapped", "judged", "copy_wrong", "left"):
        sums[kind][key] += answer[key]
    sums[kind]["scenes"] += 1
    for key in ("most", "aside", "depth", "of_limit"):
        top[kind][key] = max(top[kind][key], answer[key])
    wrong = answer["left"] or answer["copy_wrong"] or answer["of_limit"] > 1 or answer["miscounted"]
    miscounted += answer["miscounted"] > 0
    bad += bool(wrong)
    if wrong and not more or "-v" in os.environ.get("LAYERS", "") or kind == "model" and not more:
        print(f"  {name}: {answer}")
for kind, s in sums.items():
    t = top[kind]
    print(f"{kind:12} {s['scenes']:3.0f} scenes  {t['most']:3.0f} layers  {s['covered']:8.0f} covered  {s['surfaces']:9.0f} surfaces  {s['other']:7.0f} other  {s['swapped']:7.0f} of them only in order  "
          f"judged {s['judged']:5.0f}  left {s['left']:4.0f}  aside {t['aside']:.5f}  depth {t['depth']:.3f}  of limit {t['of_limit']:.3f}")
print(f"{bad} of {len(lines)} scenes over a limit, {miscounted} noticed by the count alone")
sys.exit(bad > 0)
