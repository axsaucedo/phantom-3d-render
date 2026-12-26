# /// script
# requires-python = ">=3.11"
# dependencies = ["flip-evaluator==1.7", "numpy==2.3.5", "pillow==12.0.0"]
# ///
"""Plants one fault at a time in a test build and shows that a check notices: a case that passed does not pass any more.

`make faults` builds the program first, and `make faults TOPIC=light` plants only those of one topic. The program reads E3D_FAULT only in that build. A fault that nothing notices is a missing check.
"""
import json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Name in the program, the topic that has to notice, what goes wrong.
FAULTS = [
    ("unaligned", "validator", "a GLB chunk of any length is taken"),
    ("percent", "samples", "%20 in the name of a file stays as it is"),
    ("sparse", "samples", "the sparse values of an accessor are left out"),
    ("refuse", "samples", "a file that requires an unknown extension is not refused"),
    ("bounds", "fuzz", "an accessor may reach past its buffer view"),
    ("pipe", "look", "a pipe gets the colours too"),
    ("neon", "look", "neon outside ph, and none inside"),
    ("half_pixel", "shapes", "rays go through the corner of a pixel and not its middle"),
    ("angle", "shapes", "the angle of the camera is 1% wrong"),
    ("turn", "shapes", "a rotation turns the other way"),
    ("parent", "shapes", "a node forgets its parent"),
    ("weights", "shapes", "the weights of the bones are ignored"),
    ("hidden", "shapes", "faces that look away are drawn"),
    ("mirror", "shapes", "a mirror does not turn the front round"),
    ("morph", "shapes", "changed shapes are ignored"),
    ("sparse", "shapes", "the sparse values of an accessor are left out"),
    ("strip", "shapes", "all triangles of a strip are wound one way"),
    ("farthest", "shapes", "the farthest surface wins"),
    ("near", "shapes", "nothing is cut off near the eye"),
    ("seam", "shapes", "points that are nearly the same stay apart"),
    ("required", "validator", "a missing property is not told"),
    ("range", "validator", "a number may have any value"),
    ("reference", "validator", "an index may point at nothing"),
    ("padding", "validator", "the columns of small matrices are not padded"),
    ("target", "validator", "one buffer view may hold vertices and indices"),
    ("vertex", "validator", "an index may be past the last vertex"),
    ("order", "live", "sparse indices may come in any order"),
    ("times", "validator", "the times of an animation may go backwards"),
    ("unit", "validator", "a normal may have any length"),
    ("loop", "validator", "nodes may be their own ancestors"),
    ("joint", "validator", "a vertex may name a joint that the skin does not have"),
    ("image", "validator", "nobody looks into the images"),
    ("place", "validator", "an extension may stand anywhere"),
    ("lines", "samples", "nothing says that points and lines are not drawn"),
    ("weights", "motion", "the weights of the bones are ignored"),
    ("inverse", "motion", "the inverse bind matrices are ignored"),
    ("own_node", "motion", "the node of a mesh with bones moves it too"),
    ("morph", "motion", "changed shapes are ignored"),
    ("still_shapes", "motion", "an animation does not move the weights of shapes"),
    ("straight", "motion", "turns are blended in a straight line"),
    ("longer", "motion", "turns go the longer way round"),
    ("tangents", "motion", "the tangents of cubic curves are dropped"),
    ("unscaled", "motion", "tangents are not scaled by the time between keys"),
    ("no_step", "motion", "a step is blended like a line"),
    ("again", "motion", "an animation starts again after its last key"),
    ("bright", "light", "all light is 10% too bright"),
    ("gamma", "light", "raw light is in sRGB and not linear"),
    ("pi", "light", "the diffuse term is not divided by pi"),
    ("alpha", "light", "alpha is the roughness and not its square"),
    ("shadowing", "light", "masking and shadowing do not know of each other"),
    ("fresnel", "light", "nothing mirrors more at a low angle"),
    ("diffuse", "light", "what is mirrored also goes into the surface"),
    ("falloff", "light", "a lamp fades with the distance and not its square"),
    ("cone", "light", "the angles of a spot are taken as whole ones"),
    ("green", "light", "green in a normal map points down"),
    ("decode", "light", "the colours of a texture are not decoded"),
    ("late", "light", "a texture is filtered before it is decoded"),
    ("half_texel", "light", "the middle of a texel is at its corner"),
    ("mirrored", "light", "a mirrored texture is repeated"),
    ("upside_down", "light", "textures stand on their head"),
    ("uv_turn", "light", "a moved texture turns the other way"),
    ("uv_order", "light", "a moved texture is turned before it is scaled"),
    ("swapped", "light", "red and blue are swapped in textures"),
    ("png_gamma", "light", "the picture has a power of 2.2 in place of the sRGB curve"),
    ("front_first", "light", "see-through surfaces are mixed from front to back"),
    ("occlusion", "light", "occlusion also dims the light of lamps"),
    ("cutoff", "light", "nothing is cut out"),
    ("second_uv", "light", "every texture uses the first uv"),
    ("tangent", "light", "the sign of a tangent is ignored"),
    ("emission", "light", "surfaces give off no light"),
    ("spot_way", "light", "a spot shines the other way"),
    ("film_again", "film", "a film shows its second frame twice"),
    ("film_short", "film", "a film has one frame too few"),
    ("film_rate", "film", "a film runs one picture a second faster"),
    ("film_colours", "film", "a film has the colours of old television and does not say so"),
    ("film_loop", "film", "the animation in a film does not start again"),
    ("film_asleep", "film", "the scripts of a scene file do not run"),
    ("film_asleep", "view", "the scripts of a scene file do not run"),
    ("view_keys", "view", "the arrow keys turn the other way round"),
    ("view_short", "view", "the camera stops one step before its place"),
    ("view_left", "view", "the terminal is not put back"),
    ("view_alternate", "view", "the alternate screen stays on at the end"),
    ("view_files", "view", "the files of the pictures stay behind"),
    ("view_even", "view", "the camera moves at an even speed"),
    ("view_jump", "view", "a second key starts from where the first one started"),
    ("view_rest", "view", "pictures are sent when nothing moves"),
    ("view_time", "view", "space does not stop time"),
    ("neon", "view", "neon outside ph, and none inside"),
    ("flip_filter", "compare", "FLIP does not look from a distance: its filter of the eye is left out"),
    ("flip_degree", "compare", "FLIP counts 60 pixels a degree and not 67"),
    ("flip_edges", "compare", "FLIP does not mind edges and points"),
    ("flip_steps", "compare", "the colours of the difference are mixed in linear light"),
    ("children_first", "living", "enter runs children before their parent"),
    ("parent_first", "living", "ready runs a parent before its children"),
    ("ready_again", "living", "ready comes again after a move"),
    ("exit_forward", "living", "exit runs the first child first"),
    ("frame_new", "living", "frame also runs a node that was added in the same frame"),
    ("no_lock", "living", "a parent is never locked"),
    ("later_now", "living", "later runs its line at once"),
    ("no_keep", "living", "keep is ignored"),
    ("lost_node", "living", "a move that is refused loses the node"),
    ("forgets_range", "living", "save leaves out the range of a lamp"),
    ("turn_order", "living", "a turn is made in another order of axes"),
    ("free_above", "living", "the node above a branch that leaves is not locked"),
    ("folder", "living", "files are looked for in the current folder"),
    ("in_place", "command", "files are written in their place"),
    ("broken_stays", "command", "a broken texture spoils the next picture of a session"),
    ("gpu_corner", "gpu", "the GPU has one corner in a hundred a tenth of a pixel off"),
    ("gpu_grid", "gpu", "points are not rounded for the GPU"),
    ("gpu_twins", "gpu", "the GPU takes the second of two equal triangles"),
    ("gpu_farther", "gpu", "the GPU keeps the farther surface"),
    ("gpu_sides", "gpu", "the GPU confuses front and back"),
    ("gpu_cutoff", "gpu", "the GPU cuts nothing out"),
    ("gpu_ignored", "gpu", "work that the GPU did not do counts as done"),
    ("gpu_texel", "gpu", "on the GPU textures are read a hundredth of a texel to the side"),
    ("gpu_rough1", "gpu", "on the GPU roughness is 1% off"),
    ("gpu_bright1", "gpu", "on the GPU light is 1% too strong"),
    ("gpu_bright", "gpu", "on the GPU light is 10% too strong"),
    ("gpu_gamma", "gpu", "on the GPU raw light is in sRGB"),
    ("gpu_pi", "gpu", "on the GPU the diffuse term is not divided by pi"),
    ("gpu_alpha", "gpu", "on the GPU alpha is the roughness and not its square"),
    ("gpu_shadowing", "gpu", "on the GPU masking and shadowing do not know of each other"),
    ("gpu_fresnel", "gpu", "on the GPU nothing mirrors more at a low angle"),
    ("gpu_diffuse", "gpu", "on the GPU what is mirrored also goes into the surface"),
    ("gpu_falloff", "gpu", "on the GPU a lamp fades with the distance and not its square"),
    ("gpu_cone", "gpu", "on the GPU the angles of a spot are taken as whole ones"),
    ("gpu_spot_way", "gpu", "on the GPU a spot shines the other way"),
    ("gpu_green", "gpu", "on the GPU green in a normal map points down"),
    ("gpu_tangent", "gpu", "on the GPU the sign of a tangent is ignored"),
    ("gpu_decode", "gpu", "on the GPU the colours of a texture are not decoded"),
    ("gpu_late", "gpu", "on the GPU a texture is filtered before it is decoded"),
    ("gpu_half_texel", "gpu", "on the GPU the middle of a texel is at its corner"),
    ("gpu_mirrored", "gpu", "on the GPU a mirrored texture is repeated"),
    ("gpu_upside_down", "gpu", "on the GPU textures stand on their head"),
    ("gpu_uv_turn", "gpu", "on the GPU a moved texture turns the other way"),
    ("gpu_uv_order", "gpu", "on the GPU a moved texture is turned before it is scaled"),
    ("gpu_swapped", "gpu", "on the GPU red and blue are swapped in textures"),
    ("gpu_png_gamma", "gpu", "on the GPU the picture has a power of 2.2 in place of the sRGB curve"),
    ("gpu_occlusion", "gpu", "on the GPU occlusion also dims the light of lamps"),
    ("gpu_second_uv", "gpu", "on the GPU every texture uses the first uv"),
    ("gpu_emission", "gpu", "on the GPU surfaces give off no light"),
    ("gpu_shares", "gpu_live", "the GPU mixes corners by shares that only nearly add up to 1"),
    ("gpu_tile", "gpu_live", "the GPU leaves out the second tile"),
    ("gpu_layer", "gpu_live", "the GPU loses the farthest see-through layer"),
    ("gpu_last_layer", "gpu_live", "the GPU stops one see-through layer too early"),
    ("gpu_layers_swapped", "gpu_live", "the GPU mixes the two farthest see-through layers in the other order"),
    ("gpu_behind", "gpu_live", "the GPU shows see-through surfaces that are behind a solid one"),
    ("gpu_alpha_twice", "gpu_live", "the GPU counts alpha twice"),
    ("gpu_lamps", "gpu_live", "the GPU leaves out the lamps after the first ten thousand"),
    ("gpu_stale", "gpu_live", "the GPU goes on with the textures of the picture before"),
    ("gpu_ground", "gpu_live", "the GPU has no background behind see-through surfaces"),
]


def passed(topic, fault):
    out = ROOT / "tmp/check/passed.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    env = os.environ | {"E3D_PROGRAM": str(ROOT / "target/faults/release/e3d"), "E3D_FAULT": fault}
    subprocess.run([sys.executable, ROOT / "check/run.py", topic, "--json", out], env=env, capture_output=True)
    return set(json.loads(out.read_text()))


missed, healthy = 0, {}
for fault, topic, what in FAULTS:
    if sys.argv[1:] and topic not in sys.argv[1:]:
        continue
    if topic not in healthy:
        healthy[topic] = passed(topic, "")
    lost = healthy[topic] - passed(topic, fault)
    missed += not lost
    print(f"  {'noticed' if lost else 'MISSED ':8} {fault:<12} {topic:<10} {len(lost):>5} cases   {what}", flush=True)
if not sys.argv[1:] or "view" in sys.argv[1:]:
    # These faults the program has to survive itself, so there is no healthy run to compare with.
    os.environ["E3D_PROGRAM"] = str(ROOT / "target/faults/release/e3d")
    import view

    for case, why in view.panics():
        missed += why is not None
        print(f"  {'good' if why is None else 'BAD ':8} a panic {case}{'' if why is None else ': ' + why}", flush=True)
sys.exit(1 if missed else 0)
