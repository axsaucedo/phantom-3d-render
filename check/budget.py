"""What `e3d view` costs: processor, memory and the disk, while the scene moves and at rest.

Counted by the kernel for the process itself, so others on the machine do not count. The limits are in limits.json. This script plays the terminal and reads every picture, as Ghostty does.
"""
import sys

from film import street
from tool import LIMITS, ROOT, usage
from view import view


def cost(t, seconds):
    """Cores used, MB of memory, MB written, and pictures, over some seconds."""
    child, count, start = t.child(), len(t.pictures), usage(t.child())
    t.listen(seconds)
    end = usage(child)
    return (end[1] - start[1]) / seconds, end[2] / 1e6, (end[0] - start[0]) / 1e6, len(t.pictures) - count


def checks():
    if sys.platform != "darwin":
        yield "only macOS counts this for a process", "program", [("left out", None)]
        return
    limits = LIMITS["budget"]
    for scene in (ROOT / "examples/deep.scene", street("budget")):
        for name, args in (("processor", []), ("gpu", ["--gpu"])):
            most, cases = limits[name], []
            t = view(scene, *args)
            # The files are written once when they are made. That is over after 8 pictures.
            t.listen(60, lambda: len(t.pictures) > 12)
            cores, memory, written, count = cost(t, 6)
            each = cores * 6000 / max(count, 1)
            cases += [
                ("pictures come", None if count > 5 else f"{count} in 6 s"),
                ("processor for a picture", None if each <= most["ms_a_picture"] else f"{each:.1f} ms"),
                ("processor while it moves", None if cores <= most["cores"] else f"{cores:.2f} cores"),
                ("memory", None if memory <= most["megabytes"] else f"{memory:.0f} MB"),
                ("nothing is written to the disk", None if written <= limits["megabytes_written"] else f"{written:.1f} MB for {count} pictures"),
            ]
            t.key(" ")
            t.settle()
            still, _, quiet, more = cost(t, 5)
            cases += [("processor at rest", None if still <= limits["cores_at_rest"] else f"{still:.3f} cores"), ("nothing is sent or written at rest", None if more == 0 and quiet <= limits["megabytes_written"] else f"{more} pictures, {quiet:.1f} MB")]
            t.key("q")
            cases.append(("q ends it", None if t.ended() == 0 else "it does not"))
            t.close()
            print(f"      {scene.stem} {name}: {each:.1f} ms a picture, {cores:.2f} cores at {count / 6:.0f} pictures a second, {memory:.0f} MB, at rest {still:.4f} cores", file=sys.stderr)
            yield f"{scene.stem} on the {name}", "program", cases
