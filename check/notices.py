"""Prints what THIRD-PARTY.txt says: the notices of all crates and of the Rust library that go into the program. make dist packs it.

    python3 check/notices.py TARGET FOLDER_OF_THE_TOOLCHAIN

Everything comes from this machine: the crates from cargo's cache, where a build has put them, and the notices of Rust from the toolchain.
"""
import html, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The text of https://spdx.org/licenses/MIT.html.
MIT = """MIT License

Copyright (c) {people}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""
target, toolchain = sys.argv[1:]
found = subprocess.run(["cargo", "metadata", "--offline", "--locked", "--format-version", "1", "--filter-platform", target, "--manifest-path", ROOT / "Cargo.toml"], capture_output=True, text=True, check=True)
tree = json.loads(found.stdout)
used = {node["id"] for node in tree["resolve"]["nodes"]}

# The same text is there once, with all crates that have it.
texts = {}
for crate in sorted((p for p in tree["packages"] if p["id"] in used and p["source"]), key=lambda p: (p["name"], p["version"])):
    files = sorted(f for f in Path(crate["manifest_path"]).parent.iterdir() if re.match("licen[cs]e|copying|copyright|notice|unlicense", f.name, re.I) and f.is_file())
    # Where a crate leaves the choice, MIT is taken, and the long text of Apache is not needed.
    if any("MIT" in f.name for f in files):
        files = [f for f in files if "APACHE" not in f.name.upper()]
    words = [f.read_text().strip() for f in files]
    if not words:
        # Some crates name their licence and forget the file.
        assert "MIT" in crate["license"], f"{crate['name']} has no licence file, and its licence is {crate['license']}"
        people = ", ".join(re.sub(" *<.*>", "", a) for a in crate["authors"]) or f"the authors of {crate['name']}"
        words = [MIT.format(people=people)]
    for text in words:
        texts.setdefault(text, []).append(f"{crate['name']} {crate['version']} ({crate['license']})")

print("e3d is under the licence in LICENSE. It contains the crates below and the library of Rust, each under its own.")
for text, crates in texts.items():
    print("\n" + "=" * 80, *crates, "-" * 80, text, sep="\n")
page = (Path(toolchain) / "share/doc/rust/COPYRIGHT-library.html").read_text()
page = html.unescape(re.sub("<[^>]*>", "", re.sub("<title>.*?</title>", "", page, flags=re.S)))
print("\n" + "=" * 80, re.sub(r"\s*\n\s*\n\s*", "\n\n", page).strip(), sep="\n")
