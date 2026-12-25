#!/usr/bin/env python3
"""Writes 00-architecture.svg, the one picture here that no run of e3d gives. Colours as in LOOK.md: python3 docs/walkthrough/diagram.py"""
from pathlib import Path

PURPLE, BLUE, PINK, BRIGHT, DIM = "#a870ff", "#00b0ff", "#ff5e87", "#e6e6e6", "#969696"
out = []


def text(x, y, words, colour=BRIGHT, size=14, anchor="middle"):
    out.append(f'<text x="{x}" y="{y}" fill="{colour}" font-size="{size}" text-anchor="{anchor}">{words}</text>')


def box(x, y, width, height, name, lines, colour):
    out.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="10" fill="#10081a" stroke="{colour}" stroke-width="2"/>')
    text(x + width / 2, y + 28, name, colour, 17)
    for i, line in enumerate(lines):
        text(x + width / 2, y + 54 + i * 20, line, size=13)


def arrow(points, words="", at=(0, 0)):
    out.append(f'<polyline points="{points}" fill="none" stroke="{DIM}" stroke-width="2" marker-end="url(#tip)"/>')
    text(*at, words, DIM, 12)


box(20, 40, 170, 86, "model file", [".gltf or .glb", "from any other tool"], DIM)
box(20, 166, 170, 86, "scene file", ["text, one line", "for each thing"], DIM)
box(20, 292, 170, 86, "e3d run", ["add, set, move, step", "on stdin"], DIM)
box(270, 40, 180, 132, "src/load", ["reads the file", "checks every number", "names each error", "decodes textures"], BLUE)
box(270, 232, 180, 146, "src/scene", ["the tree of nodes", "animations and time", "scripts", "all state lives here"], PURPLE)
box(540, 40, 180, 126, "src/draw", ["what is in front", "textures and light", "on the processor"], PINK)
box(540, 206, 180, 126, "src/gpu", ["the same by Metal", "chosen by --gpu", "never falls back"], PINK)
box(810, 136, 180, 146, "src/show", ["pane, half blocks", "PNG, mp4, arrays", "reports or JSON", "compare"], BLUE)
arrow("190,83 262,83")
arrow("190,209 230,209 230,280 262,280")
arrow("190,335 262,335")
arrow("360,172 360,224", "model", (386, 203))
arrow("450,305 495,305 495,103 532,103", "a pose", (495, 326))
arrow("495,269 532,269")
arrow("720,103 765,103 765,190 802,190", "pixels", (765, 93))
arrow("720,269 765,269 765,230 802,230")
arrow("900,282 900,362 458,362", "keys and passing time move the camera and the scene", (680, 382))
text(20, 420, "One program, one process. Nothing is kept between two commands but the files that you name.", DIM, 13, "start")
(Path(__file__).parent / "00-architecture.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" width="1010" height="440" viewBox="0 0 1010 440" font-family="Menlo, ui-monospace, monospace"><title>The parts of e3d</title>'
    f'<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{DIM}"/></marker></defs>'
    '<rect width="100%" height="100%" rx="12" fill="#0a0612"/>\n' + "\n".join(out) + "\n</svg>\n"
)
