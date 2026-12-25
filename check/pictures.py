# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.3.5", "pillow==12.0.0", "opencv-python-headless==4.12.0.88"]
# ///
"""Ten models drawn by e3d and by Blender Cycles, side by side on a page for the owner: make pictures. It judges nothing, the checks do that."""
import json
import subprocess

import cv2
import numpy as np

import shapes
import tool

OUT = tool.ROOT / "tmp/pictures"
SIZE = (480, 360)
GROUND = np.array([16, 8, 26]) / 255
MODELS = [("DamagedHelmet", None), ("BoomBox", None), ("WaterBottle", None), ("Avocado", None), ("Lantern", None), ("AntiqueCamera", None), ("BarramundiFish", None), ("Fox", ("Run", 0.3)), ("CesiumMan", (0, 0.6)), ("Sponza", None)]


def linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def encoded(c):
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def e3d(*args):
    return subprocess.run([str(tool.E3D), *map(str, args)], check=True, capture_output=True, text=True, timeout=300).stdout


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = []
    for name, moment in MODELS:
        file = shapes.path_of(name)
        play = ["--play", moment[0], "--time", moment[1]] if moment else []
        camera = dict(eye=[-8, 2, 0], target=[5, 3, 0], up=[0, 1, 0], yfov=float(np.radians(60)))
        if name != "Sponza":
            found = json.loads(e3d("raw", file, "--show", "position,node", "--size", "200x150", "-o", OUT / "raw", *play) or "{}")
            seen = tool.arrays(OUT / "raw")
            points = seen["position"][seen["node"] >= 0]
            camera = shapes.camera(points[None], "front")
            camera["eye"] = (np.array(camera["target"]) + 0.8 * (np.array(camera["eye"]) - camera["target"])).tolist()
        job = dict(model=str(file), camera=camera, width=SIZE[0], height=SIZE[1], power=3, to=str(OUT / f"{name}-cycles.png"))
        jobs.append(job | (dict(animation=moment[0], time=moment[1]) if moment else {}))
        look = [f"--{w}" for w in shapes.words(camera).split()]
        ground = ",".join(repr(float(c)) for c in linear(GROUND))
        e3d("draw", file, "-o", OUT / f"{name}-e3d.png", "--size", f"{SIZE[0]}x{SIZE[1]}", "--smooth", 8, "--ambient", 0, "--background", ground, *look, *play)

    (OUT / "jobs.json").write_text(json.dumps(jobs))
    with open(OUT / "blender.log", "w") as log:
        subprocess.run([tool.BLENDER, "--background", "--factory-startup", "--threads", "2", "--python-exit-code", "1", "--python", tool.ROOT / "check/blender_pictures.py", "--", OUT / "jobs.json"], stdout=log, stderr=log, check=True, timeout=1800)

    rows = ""
    for name, moment in MODELS:
        file = OUT / f"{name}-cycles.png"
        theirs = cv2.imread(str(file), cv2.IMREAD_UNCHANGED).astype(float)[..., [2, 1, 0, 3]] / 65535
        mixed = encoded(linear(theirs[..., :3]) * theirs[..., 3:] + linear(GROUND) * (1 - theirs[..., 3:]))
        cv2.imwrite(str(file), np.round(mixed[..., ::-1] * 255).astype("u1"))
        told = json.loads(e3d("compare", OUT / f"{name}-e3d.png", file, "-o", OUT / f"{name}-diff.png"))
        what = f"{name}, {moment[0]} at {moment[1]} s" if moment else name
        print(f"{what}: {told['flip']:.4f}")
        rows += f"<h2>{what} <b>{told['flip']:.4f}</b></h2><p>" + "".join(f'<img src="{name}-{k}.png" alt="{name}, {k}">' for k in ("e3d", "cycles", "diff")) + "</p>\n"
    (OUT / "index.html").write_text(f"""<!doctype html><meta charset="utf-8"><title>e3d beside Blender Cycles</title>
<style>body{{background:#10081a;color:#e4dcf0;font:16px/1.5 ui-monospace,Menlo,monospace;margin:48px}}h1{{color:#a870ff}}h2{{color:#a870ff;font-size:18px;margin:40px 0 8px}}b{{color:#00b0ff}}p{{margin:0}}img{{width:32%;margin-right:1%;border-radius:6px}}</style>
<h1>e3d beside Blender Cycles</h1>
<p>Left e3d, in the middle Cycles, right where an eye sees a difference. The number is the mean FLIP difference: 0 is the same, 1 is black against white. Both have one sun of 3 lux from the camera, no shadows and no light that bounces, since version 1 has neither.</p>
{rows}""")


main()
