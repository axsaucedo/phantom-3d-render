# Learnings from the research

- 2026-12-24: Godot 4.3 aborts when a node frees itself or a sibling at once inside enter, ready or exit. Leave those cases out of the live checks.
- 2026-12-24: In Godot a refused `reparent` still removes the node, so moving a node under itself loses it.
- 2026-12-24: Godot colours its errors on stderr even when it is not a terminal. A check that looks for lines that begin with `ERROR:` finds none and passes. Strip the colours first.
- 2026-12-24: Pictures sent to a pane as data are held up by the pseudo-terminal (4 to 10 MB a second at a load of 200), not by ph. Sent as files, 1280x800 at 30 a second goes through.
- 2026-12-24: What a program writes into a pane is no measure of what is shown: ph took 2087 pictures a second and passed on 2 in 40.
