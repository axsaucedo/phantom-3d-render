# Learnings: phase 5, the living tree

- 2026-12-24: Godot also locks the node above a branch that leaves. A node in its exit cannot add to the parent of the branch that is removed, nor take anything from it: tried with three changes, all refused. When a branch enters or becomes ready, that node is free. `COMMANDS.md` said it is never locked, as in Godot, and that was wrong for exit. It is corrected, the program follows it, and the live check has the cases.
- 2026-12-24: Godot loses a node in one more way: a `reparent` to a parent that is locked removes first and is refused then. Such cases are left out.
- 2026-12-24: A branch that is moved or removed by a node in its own exit gets exit twice in Godot. Ours gets it once.
- 2026-12-24: A path is a poor name in a random check, since a node that moved has another one. The check follows Godot's log and works out each path at the moment of each change. Where a node is out of the tree, it has none, and the case is left out. For this and the reasons above, 94 of 300 random cases are not compared.
- 2026-12-24: Degrees to radians and back is not exact, and one bit can change a pixel. A saved scene is the same byte for byte only because a turn is kept in the degrees it was given in, and an angle is written as the degrees that give the same radians.
- 2026-12-24: A tolerance for skew has to look at each column by itself. With one for the whole matrix, the 1 in its corner hid every skew under a small scale.
- 2026-12-24: The duck of the samples brings a camera, and "the first camera in the tree" then is the duck's. The first picture of the street showed the truck from there. Whoever writes a scene puts the camera first.
- 2026-12-24: Lines asked for in a callback run after it returns and before anything else happens. That is the same for the tree as running inside it, and no script is ever called while it runs, so Rust needs no tricks.
- 2026-12-24: A check that follows a log has to stop at the first thing it cannot follow. Ours went on, made a loop of parents and turned for nine minutes.
- 2026-12-24: Setting `turn` or `scale` on a node that is skewed drops the skew in Godot too, and `pos` keeps it. 24 cases of even, skewed and mirrored parents agree. We had only believed it.
- 2026-12-24: A case that is left out because the reference and the contract differ is a finding about the contract. This one was right to report and wrong to leave out for good.
