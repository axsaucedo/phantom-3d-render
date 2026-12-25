"""Proves check/gpu/ on the renderer of this spike: it passes what is sound, and notices each planted fault.

The fault "excused" is planted here: where the GPU may see the neighbour, by the step or in one plane, it keeps the node but gets the colour of the software renderer.
A judge that takes the node of one surface and the colour of another lets it pass.

ENGINE_ASSETS=... uv run --with numpy --with pillow judge.py PROGRAM [all] [FAULT...]     all: every scene of the topic, else the made ones and a few models
"""
import json, subprocess, sys, threading, time
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[6] / "check"))
import gpu

PROGRAM, *FAULTS = sys.argv[1:]
everything = "all" in FAULTS
FAULTS = [f for f in FAULTS if f != "all"]
SOME = {"LightsPunctualLamp", "NormalTangentMirrorTest", "DamagedHelmet", "TextureSettingsTest", "BoxAnimated small", "AlphaBlendModeTest", "CesiumMan in motion", "MetalRoughSpheres"}


class Drawer:
    """`light run FAULT`, one for each of the two threads."""

    def __init__(self, fault):
        self.fault, self.own, self.all = fault, threading.local(), []

    def __call__(self, file, lines):
        if not hasattr(self.own, "p"):
            self.own.p = subprocess.Popen([PROGRAM, "run", self.fault], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            self.all.append(self.own.p)
        out = []
        for line in lines:
            self.own.p.stdin.write(f'"{file}" {line}\n')
            self.own.p.stdin.flush()
            out.append(json.loads(self.own.p.stdout.readline() or '{"error": "it ended"}'))
        return out

    def end(self):
        for p in self.all:
            p.stdin.close()
            p.wait(60)


gpu.build()
scenes = [s for s in gpu.scenes() if everything or s[3] == "640x400" or s[0] in SOME]
for fault in FAULTS:
    start, drawer, answers = time.time(), Drawer("none" if fault == "excused" else fault), {}

    def how(file, lines, drawer=drawer, fault=fault):
        out = drawer(file, lines)
        if fault == "excused":
            folder = Path(lines[0].split('"')[1])
            soft = folder.with_name("soft")
            gpu.ask(file, [lines[0].replace(str(folder), str(soft)).removesuffix(" gpu")])
            other = np.load(folder / "node.npy") != np.load(soft / "node.npy")
            for name in ("base", "light"):
                got = np.load(folder / f"{name}.npy")
                got[other] = np.load(soft / f"{name}.npy")[other]
                np.save(folder / f"{name}.npy", got)
        return out

    ask = gpu.ask_scene

    def kept(scene, *args, answers=answers):
        answers[scene[0]] = ask(scene, *args)
        return answers[scene[0]]

    gpu.ask_scene = kept
    bad = [(name, why) for name, why in gpu.judged(scenes, gpu.ARRAYS, True, " gpu", how) if why]
    gpu.ask_scene = ask
    drawer.end()
    gpu.judge.end()
    terms = Counter(w["term"] for a in answers.values() for w in a.get("worst", [])[:1])
    print(f"{fault}: {len(bad)} of {len(scenes)} scenes notice it, by {dict(terms)}, {time.time() - start:.1f} s", flush=True)
    if fault == "none":
        total = Counter()
        for a in answers.values():
            total.update({k: a.get(k, 0) for k in ("samples", "hit", "judged", "right", "step", "plane", "wrong")})
        print("  ", dict(total))
        for key in ("step", "plane"):
            most = sorted(((a[key] / max(a["hit"], 1), n) for n, a in answers.items() if key in a), reverse=True)[:4]
            print(f"   most by {key}:", ", ".join(f"{n} {s:.4%}" for s, n in most))
        near = [(a["picture"]["near"] / a["picture"]["pixels"], a["flip"], n) for n, a in answers.items() if "picture" in a]
        print("   pictures: least share within a step", min(near)[::2], "largest FLIP", max((f, n) for _, f, n in near))
    for name, why in bad[: 200 if fault == "none" else 1]:
        print("  ", name, why[:260])
gpu.judge.end()
