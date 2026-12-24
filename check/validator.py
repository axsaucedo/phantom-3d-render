"""`e3d check` against the reports recorded with the Khronos glTF Validator.

Only errors count: the same codes at the same places, repeats counted. Message texts, warnings and hints do not (DECISIONS.md).
"""
import json
from collections import Counter

from tool import ASSETS, check

OURS = ("KHR_lights_punctual", "KHR_materials_unlit", "KHR_texture_transform")
# Two of its seven errors come from KHR_materials_pbrSpecularGlossiness, which e3d does not read. All seven have one code and place.
EXPECT_FIVE = "mesh/uv.gltf"


def reports():
    for folder in ["base", *(f"ext/{name}" for name in OURS)]:
        root = ASSETS / "validator/test" / folder / "data"
        for path in sorted(root.glob("**/*.report.json")):
            errors = Counter(
                (m["code"], m["pointer"] if "pointer" in m else f"byte {m['offset']}")
                for m in json.loads(path.read_text())["issues"]["messages"] if m["severity"] == 0
            )
            name = str(path.relative_to(root)).removesuffix(".report.json")
            if name == EXPECT_FIVE:
                assert list(errors.values()) == [7]
                errors = Counter({key: 5 for key in errors})
            yield name, path.with_name(path.name.removesuffix(".report.json")), errors


def checks():
    wanted = list(reports())
    answers, _ = check([file for _, file, _ in wanted])
    assert len(answers) == len(wanted) == 287, f"{len(answers)} answers for {len(wanted)} files"
    broken, good = [], []
    for (name, _, errors), answer in zip(wanted, answers):
        got = Counter((e["code"], e["at"]) for e in answer["errors"])
        missing, extra = errors - got, got - errors
        why = "; ".join(f"{word} {', '.join(f'{c} at {a or chr(34) * 2}' for c, a in list(some.elements())[:3])}" for word, some in (("misses", missing), ("invents", extra)) if some)
        (broken if errors else good).append((name, why or None))
    yield "broken files: the same codes at the same places", "recorded", broken
    yield "good files: no error", "recorded", good
