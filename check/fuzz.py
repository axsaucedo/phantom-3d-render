"""Files damaged in many ways, from one fixed seed. e3d answers for each and never panics."""
import json, os, random, shutil, struct

from tool import ASSETS, LIMITS, TMP, run

ODD = [None, True, -1, 0, 1, 2, 3, 0.5, 255, 65536, 2**31, 2**32 - 1, 2**53, 2**63, 2**64 - 1, -(2**63), 1e30, 1e308, "", "x", "MAT4", "%", "%ff", "data:", "data:;base64,A", ".", "/dev/zero", [], {}, [[]], [0], {"a": 0}]


def places(value, path=()):
    """Every place in a JSON tree, as (container, key)."""
    for key, below in list(value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()):
        yield value, key
        yield from places(below)


def damage_tree(rng, tree):
    for _ in range(rng.randint(1, 4)):
        spots = list(places(tree))
        if not spots:
            break
        holder, key = rng.choice(spots)
        how = rng.randrange(5)
        if how == 0:
            del holder[key]
        elif how == 1:  # a value from elsewhere in the same file
            holder[key] = json.loads(json.dumps(rng.choice(spots)[0]))
        elif how == 2 and type(holder[key]) in (int, float):
            holder[key] = holder[key] + rng.choice([-1, 1, 2, 4, 1000, -1000])
        else:
            holder[key] = rng.choice(ODD)


def damage_bytes(rng, data):
    data = bytearray(data)
    for _ in range(rng.randint(1, 4)):
        how, at = rng.randrange(5), rng.randrange(len(data) + 1)
        if how == 0:
            del data[at:]
        elif how == 1:
            del data[at : at + rng.randint(1, 64)]
        elif how == 2:
            data[at:at] = rng.randbytes(rng.randint(1, 16))
        elif how == 3:
            data[at : at + 1] = rng.randbytes(1)
        else:  # a number in the header of the file or of a chunk
            at = rng.choice([0, 4, 8, 12, 16, at & ~3])
            data[at : at + 4] = struct.pack("<I", rng.choice([0, 1, 11, 12, 13, len(data), 2**31, 2**32 - 4, 2**32 - 1]))
    return bytes(data)


def glb(tree, rest):
    text = json.dumps(tree).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sIIII", b"glTF", 2, 20 + len(text) + len(rest), len(text), 0x4E4F534A) + text + rest


def checks():
    limits = LIMITS["fuzz"]
    rng = random.Random(limits["seed"])
    seeds = []
    for f in sorted([*ASSETS.glob("samples/Models/*/*/*.gl*"), *ASSETS.glob("validator/test/base/data/*/*.gl*")]):
        if f.suffix in (".gltf", ".glb") and 0 < f.stat().st_size < 40_000:
            seeds.append(f)
    shutil.rmtree(TMP / "fuzz", ignore_errors=True)
    (TMP / "fuzz").mkdir(parents=True)
    files = []
    for i in range(limits["files"]):
        seed = rng.choice(seeds)
        data = seed.read_bytes()
        if rng.random() < 0.6:
            try:
                tree, rest = json.loads(data), None
            except ValueError:
                try:
                    end = 20 + struct.unpack("<I", data[12:16])[0]
                    tree, rest = json.loads(data[20:end]), data[end:]
                except (ValueError, struct.error):
                    tree = None
            if isinstance(tree, dict):
                # Buffers beside the seed keep their place, so that the damage is met further in.
                for thing in [*tree.get("buffers", []), *tree.get("images", [])] if isinstance(tree.get("buffers", []), list) and isinstance(tree.get("images", []), list) else []:
                    if isinstance(thing, dict) and isinstance(thing.get("uri"), str) and not thing["uri"].startswith("data:") and (seed.parent / thing["uri"]).is_file():
                        thing["uri"] = os.path.relpath(seed.parent / thing["uri"], TMP / "fuzz").replace("%", "%25")
                damage_tree(rng, tree)
                data = json.dumps(tree).encode() if rest is None else glb(tree, rest)
        else:
            data = damage_bytes(rng, data)
        files.append(TMP / "fuzz" / f"{i:05}{seed.suffix}")
        files[-1].write_bytes(data)

    cases = []
    while files:  # a file that stops the program costs one more start, and the rest still run
        some = files[: limits["files_per_start"]]
        out = run("check", *some, timeout=limits["seconds_per_start"])
        lines = out.stdout.splitlines()
        for file, line in zip(some, lines):
            try:
                answer = json.loads(line)
                ok = answer["file"] == str(file) and all(set(e) == {"code", "at", "message"} for e in answer["errors"] + answer["warnings"])
                cases.append((file.name, None if ok else f"answers {line[:100]}"))
            except (ValueError, KeyError) as e:
                cases.append((file.name, f"{e}: {line[:100]}"))
        if len(lines) < len(some):
            last = (out.stderr.strip().splitlines() or ["nothing"])[0]
            cases.append((some[len(lines)].name, f"stopped with {out.returncode}: {last}"))
            files = files[len(lines) + 1 :]
        else:
            files = files[len(some) :]
    yield f"damaged files, seed {limits['seed']}: an answer, no panic", "own", cases
