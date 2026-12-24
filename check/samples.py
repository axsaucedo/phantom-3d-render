"""The Khronos sample models. The live validator finds no error in them (loader-suite.md), so neither may e3d."""
import json, struct
from collections import Counter

from tool import ASSETS, check, run

# Each requires an extension that version 1 does not have. The other 145 models open.
REFUSED = {
    "ClearCoatCarPaint": ["KHR_materials_clearcoat"],
    "CommercialRefrigerator": ["KHR_materials_transmission"],
    "CubeVisibility": ["KHR_node_visibility"],
    "LightVisibility": ["KHR_node_visibility"],
    "MeshoptCubeTest": ["KHR_mesh_quantization"],
    "PlaysetLightTest": ["KHR_materials_emissive_strength"],
    "PotOfCoalsAnimationPointer": ["KHR_materials_specular", "KHR_materials_transmission", "KHR_materials_volume"],
    "ScatterAnemone": ["KHR_materials_transmission", "KHR_materials_volume"],
    "SheenTestGrid": ["KHR_materials_sheen"],
    "SheenWoodLeatherSofa": ["EXT_texture_webp"],
    "SpecGlossVsMetalRough": ["KHR_materials_pbrSpecularGlossiness"],
    "SpecularSilkPouf": ["KHR_materials_sheen", "KHR_materials_specular"],
}
# Its glTF form only uses the extension and opens. Its GLB form requires it.
REFUSED_GLB = {"IridescenceSuzanne": ["KHR_materials_iridescence"]}


def checks():
    models = ASSETS / "samples/Models"
    files = sorted(f for f in models.glob("*/*/*") if f.suffix in (".gltf", ".glb"))
    answers, _ = check(files)
    assert len(answers) == len(files) == 316, f"{len(answers)} answers for {len(files)} files"
    opened, refused, wrong = {}, {}, {}
    for file, answer in zip(files, answers):
        model = file.parts[-3]
        want = REFUSED.get(model) or (REFUSED_GLB.get(model) if file.suffix == ".glb" else None) or []
        named = sorted(w["message"].split("'")[1] for w in answer["warnings"] if w["at"].startswith("/extensionsRequired/"))
        why = None
        if answer["errors"]:
            why = f"{file.name}: {answer['errors'][0]['code']} at {answer['errors'][0]['at']}"
        elif named != want:
            why = f"{file.name}: required but not supported should be {want}, is {named}"
        part = refused if model in REFUSED else opened
        part[model] = part.get(model) or why
    assert (len(opened), len(refused)) == (145, 12)
    yield "models that open, in every form they have", "recorded", opened.items()

    # check only warns about them. Every other command refuses them, by name.
    for model, names in REFUSED.items():
        out = run("tree", next((models / model / "glTF").glob("*.gltf")))
        if out.returncode != 1 or out.stdout or len(out.stderr.splitlines()) != 1 or not all(n in out.stderr for n in names):
            refused[model] = refused[model] or f"tree exits with {out.returncode} and says {out.stderr!r}"
    yield "models refused, the extension named", "recorded", refused.items()

    cases = []
    for file, answer in zip(files, answers):
        data = file.read_bytes()
        tree = json.loads(data[20 : 20 + struct.unpack("<I", data[12:16])[0]] if file.suffix == ".glb" else data)
        want = Counter(f"/meshes/{m}/primitives/{p}/mode" for m, mesh in enumerate(tree.get("meshes", [])) for p, part in enumerate(mesh["primitives"]) if part.get("mode", 4) < 4)
        got = Counter(w["at"] for w in answer["warnings"] if w["code"] == "NOT_DRAWN")
        if want or got:
            cases.append((f"{file.parts[-3]}/{file.name}", None if want == got else f"{len(want)} primitives are points or lines, {len(got)} warnings"))
    yield "points and lines are warned about", "own", cases

    # COMMANDS.md: one warning for each extension of a file that version 1 does not have, and nothing else in an ordinary file.
    cases = []
    for file, answer in zip(files, answers):
        data = file.read_bytes()
        tree = json.loads(data[20 : 20 + struct.unpack("<I", data[12:16])[0]] if file.suffix == ".glb" else data)
        want = sorted({*tree.get("extensionsUsed", []), *tree.get("extensionsRequired", [])} - {"KHR_lights_punctual", "KHR_materials_unlit", "KHR_texture_transform"})
        got = sorted(w["message"].split("'")[1] if w["code"] == "UNSUPPORTED_EXTENSION" else w["code"] for w in answer["warnings"] if w["code"] != "NOT_DRAWN")
        cases.append((f"{file.parts[-3]}/{file.name}", None if want == got and answer["file"] == str(file) else f"{answer['file']}: warnings should be {want}, are {got}"))
    yield "ordinary files: the warnings of COMMANDS.md and no others", "own", cases

    good, warned = models / "Box/glTF/Box.gltf", models / "ClearCoatCarPaint/glTF/ClearCoatCarPaint.gltf"
    broken = ASSETS / "validator/test/base/data/buffer_view/invalid_length.gltf"
    cases = []
    for name, args, code, lines in (
        ("a good file", [good], 0, 1),
        ("a file with warnings", [warned], 0, 1),
        ("a broken file", [broken], 1, 1),
        ("good and broken, in order", [good, broken, good], 1, 3),
        ("no such file", [good, models / "none.gltf"], 1, 2),
        ("no file", [], 1, 0),
        ("--json first", ["--json", good], 0, 1),
        ("--json last", [good, "--json"], 0, 1),
        ("an unknown option", [good, "--jsn"], 1, 0),
    ):
        out = run("check", *args)
        told = len(out.stderr.splitlines())
        why = None if (out.returncode, len(out.stdout.splitlines()), told) == (code, lines, 0 if lines else 1) else f"exits with {out.returncode}, {len(out.stdout.splitlines())} answers, {told} lines on stderr"
        cases.append((name, why))
    yield "exit codes of check", "own", cases
