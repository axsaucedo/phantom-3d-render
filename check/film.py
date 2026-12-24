"""`e3d film`: what ffprobe says about the file, and its frames, played back by ffmpeg, against `draw` at the same times."""
import json, subprocess

import numpy as np
from PIL import Image

from tool import ASSETS, LIMITS, ROOT, TMP, ask, run

MODELS = ASSETS / "samples/Models"
MAN, TRUCK, LAMP = (MODELS / f"{name}/glTF/{name}.gltf" for name in ("CesiumMan", "CesiumMilkTruck", "LightsPunctualLamp"))
FOLDER = TMP / "film"
# What it shows, size, rate as given and as a fraction, seconds, and how many frames that makes. The first is a film as somebody makes it.
FILMS = {
    "a walking man": (MAN, ["--play", "0"], (640, 400), "30", "30/1", 2, 60),
    "his steps far apart, over the end of the loop": (MAN, ["--play", "0"], (322, 202), "6", "6/1", 3, 18),
    "a truck that rolls, by another clock": (TRUCK, ["--play", "Wheels", "--eye", "4,2,5", "--look", "0,1,0"], (418, 86), "23.976", "2997/125", 1, 24),
    "a part of a rate": (MAN, ["--play", "0", "--smooth", "1"], (98, 250), "12.5", "25/2", 1.2, 15),
    "nothing moves": (LAMP, ["--ambient", "0.1"], (128, 80), "10", "10/1", 0.5, 5),
    "less than one frame": (MAN, [], (64, 40), "10", "10/1", 0.01, 1),
    "the smallest": (TRUCK, ["--background", "0.8,0.1,0.1"], (2, 2), "1", "1/1", 3, 3),
}
COLOURS = {"color_space": "bt709", "color_primaries": "bt709", "color_transfer": "bt709", "color_range": "tv", "pix_fmt": "yuv420p", "codec_name": "h264"}


def probe(file):
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-show_entries", "frame=pts_time", "-of", "json", file], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def difference(a, b):
    return np.abs(a.astype(int) - b).mean() / 255


def street(name, *more):
    """The scene of the README with its models found from here, and more lines."""
    scene = FOLDER.parent / f"{name}.scene"
    scene.parent.mkdir(parents=True, exist_ok=True)
    scene.write_text("\n".join([(ROOT / "scenes/street.scene").read_text().replace("../tmp/assets", str(ASSETS)), *more]) + "\n")
    return scene


def living():
    """Frame i against `run` after i steps: a man walks, a truck turns, and a script takes the sun away in the first step."""
    script = 'script street/lamp probe on=frame do="remove street/sun"'
    scene, file, fps, count, size = street("film", script), FOLDER / "street.mp4", 6, 12, (160, 100)
    out = run("film", scene, "-o", file, "--fps", str(fps), "--seconds", str(count / fps), "--size", "160x100", "--threads", "2")
    if out.returncode:
        yield "a film", f"exit {out.returncode}: {out.stderr[:200]}"
        return
    play = subprocess.run(["ffmpeg", "-v", "error", "-i", file, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    frames = np.frombuffer(play, np.uint8).reshape(-1, size[1], size[0], 3)
    picture = lambda i: f'draw "{FOLDER / f"street{i}.png"}" size=160x100 threads=2'
    answers = ask(street("run"), [script] + [line for i in range(count) for line in ([f"step {1 / fps!r}"] if i else []) + [picture(i)]])
    assert all(a.get("ok") for a in answers), answers
    drawn = [np.asarray(Image.open(FOLDER / f"street{i}.png")) for i in range(count)]
    yield "the count", None if len(frames) == count else f"{len(frames)}"
    for i, frame in enumerate(frames):
        off = [difference(frame, d) for d in drawn]
        good = off[i] <= LIMITS["film"]["mean_difference"] and off[i] == min(off)
        yield f"frame {i}", None if good else f"{off[i] * 255:.1f} of 255 away, and nearest to {off.index(min(off))}"


def checks():
    FOLDER.mkdir(parents=True, exist_ok=True)
    told, shown, own = [], [], []
    for number, (name, (scene, how, (width, height), rate, exact, seconds, count)) in enumerate(FILMS.items()):
        file = FOLDER / f"{number}.mp4"
        file.unlink(missing_ok=True)
        size = f"{width}x{height}"
        out = run("film", scene, "-o", file, "--fps", rate, "--seconds", str(seconds), "--size", size, "--threads", "2", *how)
        if out.returncode or json.loads(out.stdout) != {"ok": True}:
            told.append((name, f"exit {out.returncode}: {out.stdout}{out.stderr[:200]}"))
            continue
        found = probe(file)
        stream, fps = found["streams"][0], eval(exact)
        times = [float(f["pts_time"]) for f in found["frames"]]
        want = COLOURS | {"width": width, "height": height, "nb_read_frames": str(count), "r_frame_rate": exact, "avg_frame_rate": exact}
        wrong = [f"{k} is {stream.get(k)} and not {v}" for k, v in want.items() if stream.get(k) != v]
        if len(found["streams"]) != 1:
            wrong.append("more than one stream")
        if abs(float(found["format"]["duration"]) - count / fps) > 0.002:
            wrong.append(f"{found['format']['duration']} s long and not {count / fps}")
        if any(abs(t - i / fps) > 0.001 for i, t in enumerate(times)):
            wrong.append(f"frames at {times[:3]}")
        told.append((name, "; ".join(wrong) or None))

        play = subprocess.run(["ffmpeg", "-v", "error", "-i", file, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        frames = np.frombuffer(play, np.uint8).reshape(-1, height, width, 3)
        options = dict(zip([w.removeprefix("--") for w in how[::2]], how[1::2]))
        long = 0
        if "play" in options:
            animations = json.loads(run("tree", scene).stdout)["animations"]
            long = animations[0]["seconds"]
        lines = []
        for i in range(count):
            more = options | ({"time": repr(i / fps % long)} if long else {})
            lines.append(f'draw "{FOLDER / f"{i}.png"}" size={size} threads=2 ' + " ".join(f"{k}={v}" for k, v in more.items()))
        assert all(a == {"ok": True} for a in ask(scene, lines))
        drawn = [np.asarray(Image.open(FOLDER / f"{i}.png")) for i in range(count)]
        off = [difference(a, b) for a, b in zip(frames, drawn)]
        far = [i for i, d in enumerate(off) if d > LIMITS["film"]["mean_difference"]]
        shown.append((name, f"frame {far[0]} is {off[far[0]] * 255:.1f} of 255 away" if far or len(frames) != count else None))
        # Two frames beside each other can be nearer than the limit, so each also has to be like its own time and not like the one before or after.
        for i, frame in enumerate(frames):
            for other in (i - 1, i + 1):
                if 0 <= other < count and difference(drawn[i], drawn[other]) > 1 / 255:
                    own.append((f"{name}, frame {i} and not {other}", None if off[i] < difference(frame, drawn[other]) else "it shows the other time"))
    yield "size, count, rate, length and colours by ffprobe", "program", told
    yield "played back by ffmpeg, each frame is what draw shows then", "program", shown
    yield "each frame shows its own time", "program", own

    yield "a scene file: its scripts and what plays run on", "own", living()

    out = run("film", LAMP, "-o", FOLDER / "usual.mp4", "--threads", "2", "--smooth", "1")
    stream = probe(FOLDER / "usual.mp4")["streams"][0] if out.returncode == 0 else {}
    got = [stream.get(k) for k in ("width", "height", "r_frame_rate", "nb_read_frames")]
    yield "without options: 640x400, 30 a second, 5 seconds", "program", [("a film", None if got == [640, 400, "30/1", "150"] else f"{got} {out.stderr[:200]}")]

    cases, left = [], FOLDER / "none.mp4"
    left.unlink(missing_ok=True)
    for name, args in {
        "an odd width": [MAN, "--size", "101x100"], "an odd height": [MAN, "--size", "100x101"], "no pictures a second": [MAN, "--fps", "0"], "less than no time": [MAN, "--seconds", "-1"],
        "a time and no animation": [MAN, "--time", "1"], "an animation it lacks": [MAN, "--play", "dance"], "a scene that is not there": [FOLDER / "none.gltf"], "a word for a rate": [MAN, "--fps", "fast"], "an option of raw": [MAN, "--show", "depth"],
    }.items():
        out = run("film", *args, "-o", left)
        good = out.returncode == 1 and not out.stdout and out.stderr.startswith("e3d: ") and out.stderr.count("\n") == 1 and "not built" not in out.stderr and not left.exists()
        cases.append((name, None if good else f"exit {out.returncode}: {out.stdout}{out.stderr}{' and leaves a file' if left.exists() else ''}"))
    for name, args in {"no folder": [MAN, "-o", FOLDER / "none/film.mp4"], "nowhere to write": [MAN]}.items():
        out = run("film", *args, "--size", "64x40")
        good = out.returncode == 1 and not out.stdout and out.stderr.startswith("e3d: ") and out.stderr.count("\n") == 1 and "not built" not in out.stderr
        cases.append((name, None if good else f"exit {out.returncode}: {out.stdout}{out.stderr}"))
    yield "what cannot be filmed is an error", "own", cases
