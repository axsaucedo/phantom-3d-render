# Does Godot tell the truth about a tree?

Yes. Godot 4.3 can be the live reference for transforms and for the order of callbacks. It is not a reference for what happens when a node is freed at once inside enter, ready or exit: there it breaks itself.

Run on 2026-12-24 with `4.3.stable.official.77dcf97d8`, headless, with a `HOME` in `./tmp`. Under a minute in all, at a load of about 150.

```sh
uv run .github/adrs/001-engine-3d/research/spikes/godot-reference/check.py
```

`tree.gd` takes trees and operations as JSON and prints the log of callbacks, every local and global transform and the order of the tree as JSON. Its format is at its top. `check.py` writes the cases, runs Godot and compares.

## Global transforms

The expected answer is a plain product of 4x4 matrices in numpy, in 64 bits. Godot uses 32 bits. The error is the largest difference of any number in the matrix, as a part of the largest number in it. Each kind has 50 random trees of 2 to 40 nodes. In each tree one node gets a new position in the second frame, so that old globals must be thrown away.

| Transforms | Nodes | Median | Worst | Worst global after a move that keeps the place | Worst new local after it |
|---|---|---|---|---|---|
| position, quaternion, one scale | 932 | 1.3e-7 | 7.1e-7 | 7.1e-7 | 5.2e-7 |
| three scales, so shear further down | 1068 | 1.4e-7 | 1.2e-6 | 4.6e-6 | 2.1e-6 |
| some scales negative | 1036 | 1.3e-7 | 1.3e-6 | 1.6e-6 | 6.9e-7 |
| given as a matrix | 932 | 7.0e-8 | 7.5e-7 | 8.3e-7 | 1.6e-6 |

A limit of 1e-5 fits. Not tried: a scale of 0, `top_level`, trees deeper than these random ones, and positions far from the origin.

## The order rules

Our reading of Godot, tried on 200 other random trees of 1 to 40 nodes. Each rule holds on 200 of 200.

1. **enter**: a parent before its children, children in their order.
2. **ready**: children in their order, then their parent. It starts when the whole added branch has entered.
3. **process**: a parent before its children, children in their order. This is the order of the tree and not of adding.
4. **exit**: children in reverse order, each with all below it, then their parent.

More rules, from single cases:

5. **ready comes once** in the life of a node. Removed and added again, or moved, it gets exit and enter but no second ready.
6. **A move is an exit and an enter** of the whole branch, and the node becomes the last child. A move to the parent it has already does nothing: no callbacks.
7. **The list for process is made at the start of the pass.** A node added in process gets enter and ready at once and its first process in the next frame. A node removed in process before its turn is skipped. A node moved in process before its turn is skipped too, until the next frame.
8. **A change handed to `call_deferred` in enter or ready** runs when the whole branch is ready and before the first process. The new node has its process in that same frame.
9. **`queue_free`** takes effect at the end of the frame, after every process. The node still gets its process in that frame.

## A change inside a callback

The tree is `R(P(A, X(C(D)), B), Q(Z))`. X makes the change, in each of its four callbacks. For exit, P is removed from outside. "Refused" means that Godot prints an error and the call does not do what it was asked; the script goes on.

| Change made by X | in enter | in ready | in process | in exit |
|---|---|---|---|---|
| add a child to itself | works | works | works | works, but see below |
| add a sibling (to P) | refused | refused | works | refused |
| add a node to Q | works | works | works | works |
| remove itself | refused | refused | works | refused |
| remove its child C | works, C never enters | works | works | works, C has exited already |
| remove a sibling, earlier or later | refused | refused | works | refused |
| remove Z in the other branch | works, Z never enters | works | works | works |
| move itself to Q | refused | refused | works | refused |
| move its child C to Q | works | works | works | works |
| move its sibling B to Q | refused | refused | works | refused |
| move Z to itself | works | works | works | works, but see below |
| free itself or a sibling at once | **breaks** | **breaks** | works | **breaks** |
| free its child C at once | works | works | works | works |
| `queue_free` itself | works | works | works | works |

The rule behind it: **a parent is locked while its children enter, become ready or exit.** Its list of children cannot change then. A node's own children are free in its own callback, because their turn is before or after. In process nothing is locked. The errors are `Parent node is busy setting up children` for adding and `Parent node is busy adding/removing children` for removing.

Each of these also ran through `call_deferred` (15 changes in 4 callbacks). None is refused.

What a node added in a callback gets:

- Added to itself in enter, it enters before the children that were there, and is ready after them.
- Added to a branch that has not entered yet, it enters with that branch.
- Added to a branch that has entered, it enters at once. If that branch is not ready yet, its ready comes in its turn there.

## What Godot refuses anywhere

- Adding a node that has a parent.
- Adding a node to itself or under itself.
- `reparent` of a node that has no parent.

**A refused `reparent` can lose the node.** It removes first and adds second. Moving a node under itself exits it, then the add is refused, and it is left outside of the tree.

## Where Godot is wrong or unsafe

These cases must not be used as a reference.

- **Free at once, itself or a sibling, in enter, ready or exit.** The parent refuses to let go, and Godot destroys the node all the same (`Condition "data.parent" is true`). The parent keeps a pointer to nothing. All 6 such runs end with signal 6 (abort) and give no answer. `check.py` runs each in a process of its own; the live checks of our tree should leave them out.
- **Add a child to itself, or move a node to itself, in exit.** The new child enters although its parent is leaving. It never exits when the parent has left, and it goes on getting process in the frames after, while it is not in the tree.
- **`reparent` with the place kept, of a node that is not in the tree yet.** Its global transform cannot be read, Godot says so and takes the identity, so the place is lost.

## What it means for our tree

Take rules 1 to 9 as they are and check them against Godot live. Refuse what Godot refuses. For the unsafe cases our own rule decides: refuse a free at once under a locked parent, and refuse to add to a node that is leaving. Those checks count as "only our own rule".

GDScript cannot see an error, so `ok` in the log is what the tree looks like right after the call. The text of the error comes from stderr, where `tree.gd` marks which operation is running.
