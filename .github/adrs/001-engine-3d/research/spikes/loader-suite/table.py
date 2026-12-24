"""The validator's test data as one table: code, severity, files, core or extension.

python3 table.py <validator checkout>
"""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path

root = Path(sys.argv[1]).resolve()
OURS = {"KHR_lights_punctual", "KHR_materials_unlit", "KHR_texture_transform"}
SEVERITY = ["error", "warning", "information", "hint"]
files, messages, groups, extra, listed = defaultdict(set), Counter(), defaultdict(list), [], set()

for assets in sorted(root.glob("test/**/assets.json")):
    for folder, group in json.loads(assets.read_text()).items():
        listed |= {str((assets.parent / "data" / folder / name).relative_to(root)) for name in group["tests"]}

for path in sorted(root.glob("test/**/*.report.json")):
    report = json.loads(path.read_text())
    name = str(path.relative_to(root))[: -len(".report.json")]
    part = "core" if name.startswith("test/base/") else name.split("/")[2]
    issues = report["issues"]
    worst = min((m["severity"] for m in issues["messages"]), default=None)
    groups[part].append(worst)
    used = set(report.get("info", {}).get("extensionsUsed", []))
    allowed = OURS if part == "core" else OURS | {part}
    if used - allowed:
        extra.append((name, sorted(used - allowed)))
    if name not in listed:
        extra.append((name, ["not listed in assets.json"]))
    for m in issues["messages"]:
        key = (m["code"], m["severity"], part if part == "core" or part in OURS else "other extension")
        files[key].add(name)
        messages[key] += 1

print(f"{'code':58} {'severity':12} {'where':24} files messages")
for (code, severity, where), names in sorted(files.items(), key=lambda x: (x[0][2] != "core", x[0][2] == "other extension", x[0][2], x[0][1], x[0][0])):
    print(f"{code:58} {SEVERITY[severity]:12} {where:24} {len(names):5} {messages[code, severity, where]:8}")

print(f"\n{'group':38} files  worst: error warning information hint none")
for part in sorted(groups, key=lambda p: (p != "core", p not in OURS, p)):
    count = Counter(groups[part])
    print(f"{part:38} {len(groups[part]):5}         {count[0]:5} {count[1]:7} {count[2]:11} {count[3]:4} {count[None]:4}")
print("\nfiles that use something else:")
for name, why in extra:
    print(" ", name, why)
for label, wanted in (("core", ["core"]), ("ours", sorted(OURS)), ("all", list(groups))):
    codes = {(c, s) for (c, s, w), n in files.items() if w in wanted or label == "all"}
    print(f"{label}: {sum(len(groups[p]) for p in wanted)} files, {len({c for c, s in codes})} codes, {len({c for c, s in codes if s == 0})} of them errors")
