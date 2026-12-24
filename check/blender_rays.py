"""Asks Blender what each ray hits in a glTF file. Runs inside Blender, once for many models:

    Blender --background --factory-startup --python blender_rays.py -- jobs.json answers.npz

jobs.json is a list of {"model": path, "camera": {"eye", "target", "up", "yfov"}, "width", "height"} and, if wanted, "animation" (index or name) with "time" in seconds, or "scene_rays": true. All in glTF terms: Y up, metres, radians. Jobs on the same model should be neighbours, since each change of model is an import.

answers.npz has, for job N, the arrays "N.hit", "N.distance" (along the ray, inf for a miss), "N.normal" (of the flat triangle, on its front side, Y up), "N.node" (index in the file, -1 for a miss), "N.names" (of all nodes, by index), "N.material" (index in the file, -1 for none) and "N.uv" (first set, as in the file), row by row from the top left. "N.error" has the reason instead when Blender cannot load the model.

Rays pass through the back of a single-sided surface, as the specification asks. With "scene_rays" they stop at the first surface of either side and come from scene.ray_cast, which shows that the tool's own part changes nothing. That mode gives no material and no uv.
"""
import json
import sys
import time
import traceback

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from io_scene_gltf2.blender.imp.animation import BlenderAnimation
from io_scene_gltf2.blender.imp.scene import BlenderScene

# glTF (x, y, z) is Blender (x, -z, y): a quarter turn about X.
TO_BLENDER = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
# A power of two keeps key times exact, and a high one keeps them apart: Blender takes times that are
# closer than a ten-thousandth of a frame for the same.
FPS = 1024

# Only the importer knows which object came from which node, since names change when they repeat.
# Its state is caught here, with the pose of the file before any animation is laid over it.
caught = {}
make_animations = BlenderScene.create_animations


def catch(gltf):
    rest = []
    for ob in bpy.data.objects:
        for thing in [ob, *(ob.pose.bones if ob.pose else [])]:
            rest.append((thing, thing.location.copy(), thing.rotation_quaternion.copy(), thing.scale.copy()))
    keys = [(block, block.value) for k in bpy.data.shape_keys for block in k.key_blocks]
    caught.update(gltf=gltf, rest=rest, keys=keys)
    make_animations(gltf)


BlenderScene.create_animations = staticmethod(catch)


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    bpy.ops.import_scene.gltf(filepath=path, disable_bone_shape=True)


def set_pose(animation, time):
    for data in [*bpy.data.objects, *bpy.data.shape_keys]:
        if data.animation_data:
            data.animation_data.action = None
    for thing, place, turn, scale in caught["rest"]:
        thing.location, thing.rotation_quaternion, thing.scale = place, turn, scale
    for block, value in caught["keys"]:
        block.value = value
    frame = 0.0
    if animation is not None:
        animations = caught["gltf"].data.animations
        if isinstance(animation, str):
            animation = [a.name for a in animations].index(animation)
        BlenderAnimation.restore_animation(caught["gltf"], animations[animation].track_name)
        frame = time * FPS
    bpy.context.scene.frame_set(int(frame), subframe=frame - int(frame))


def origins():
    """Name of a Blender object -> node index, for the objects that carry a mesh of the default scene."""
    gltf = caught["gltf"]
    out = {}
    for key, v in gltf.vnodes.items():
        node = v.mesh_node_idx
        # Copies made by EXT_mesh_gpu_instancing are called "node.copy".
        if hasattr(v, "mesh_idx"):
            node = int(key.split(".")[0])
        ob = getattr(v, "blender_object", None)
        if node is not None and ob is not None and (gltf.data.scene or 0) in gltf.vnodes[node].scenes:
            out[ob.name] = node
    return out


def triangles():
    nodes = origins()
    numbers = {name: i for i, m in enumerate(caught["gltf"].data.materials or []) for name in m.blender_material.values()}
    parts = [(np.empty((0, 3, 3)), np.empty((0, 3, 2)), np.empty(0, int), np.empty(0, int), np.empty(0, bool))]
    for inst in bpy.context.evaluated_depsgraph_get().object_instances:
        ob = inst.object
        if ob.type != "MESH" or ob.original.name not in nodes:
            continue
        m = np.array(inst.matrix_world, float)
        mesh = ob.to_mesh()
        mesh.calc_loop_triangles()
        n = len(mesh.loop_triangles)
        place = np.empty(len(mesh.vertices) * 3, "f4")
        mesh.vertices.foreach_get("co", place)
        corner, loop, slot = np.empty(n * 3, "i4"), np.empty(n * 3, "i4"), np.empty(n, "i4")
        mesh.loop_triangles.foreach_get("vertices", corner)
        mesh.loop_triangles.foreach_get("loops", loop)
        mesh.loop_triangles.foreach_get("material_index", slot)
        p = (place.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])[corner.reshape(-1, 3)]
        uv = np.zeros((n, 3, 2))
        if mesh.uv_layers:
            flat = np.empty(len(mesh.loops) * 2, "f4")
            mesh.uv_layers[0].uv.foreach_get("vector", flat)
            uv = flat.reshape(-1, 2)[loop].reshape(-1, 3, 2) * [1, -1] + [0, 1]
        # Blender keeps the front of a mirrored object in front, so the corners turn round to say the same.
        if np.linalg.det(m[:3, :3]) < 0:
            p, uv = p[:, [0, 2, 1]], uv[:, [0, 2, 1]]
        slots = list(mesh.materials) or [None]
        number = np.array([numbers.get(s.name, -1) if s else -1 for s in slots])
        # No material in the file means the default one, which is single sided in glTF. The importer makes a double
        # sided one up when such a mesh has vertex colours.
        single = np.array([s.use_backface_culling if s and s.name in numbers else True for s in slots])
        parts.append((p, uv, np.full(n, nodes[ob.original.name]), number[slot], single[slot]))
        ob.to_mesh_clear()
    return tuple(np.concatenate(x) for x in zip(*parts))


def rays(camera, width, height):
    eye, target, up = (TO_BLENDER @ np.array(camera[k], float) for k in ("eye", "target", "up"))
    forward = (target - eye) / np.linalg.norm(target - eye)
    right = np.cross(forward, up)
    right /= np.linalg.norm(right)
    above = np.cross(right, forward)
    y, x = np.mgrid[0:height, 0:width]
    tall = np.tan(camera["yfov"] / 2)
    x = ((x.ravel() + 0.5) / width * 2 - 1) * tall * width / height
    y = (1 - (y.ravel() + 0.5) / height * 2) * tall
    d = forward + x[:, None] * right + y[:, None] * above
    return eye, d / np.linalg.norm(d, axis=1, keepdims=True)


def answer(job):
    set_pose(job.get("animation"), job.get("time", 0.0))
    eye, directions = rays(job["camera"], job["width"], job["height"])
    n = len(directions)
    distance, normal, node = np.full(n, np.inf), np.zeros((n, 3)), np.full(n, -1)
    material, uv, tri = np.full(n, -1), np.zeros((n, 2)), np.full(n, -1)
    if job.get("scene_rays"):
        nodes, graph = origins(), bpy.context.evaluated_depsgraph_get()
        for i, d in enumerate(directions):
            hit, place, facing, _, ob, _ = bpy.context.scene.ray_cast(graph, eye, d)
            if hit:
                distance[i], normal[i] = np.linalg.norm(np.array(place) - eye), facing
                node[i] = nodes.get(ob.original.name, -1)
    else:
        p, puv, pnode, pmaterial, single = triangles()
        # The eye becomes the origin, since Blender's tree keeps only single precision.
        p = p - eye
        cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        # All of a triangle faces the eye or none of it, so hidden ones go before the rays do.
        # Stepping past them ray by ray would miss a front that lies exactly on a back.
        shown = np.nonzero((np.einsum("ij,ij->i", cross, p[:, 0]) < 0) | ~single)[0]
        if len(shown):
            corners = p[shown].reshape(-1, 3)
            tree = BVHTree.FromPolygons(corners.tolist(), np.arange(len(corners)).reshape(-1, 3).tolist(), all_triangles=True)
            start = Vector((0, 0, 0))
            for i, d in enumerate(directions):
                _, facing, index, far = tree.ray_cast(start, d)
                if index is not None:
                    distance[i], normal[i], tri[i] = far, facing, shown[index]
        hit = tri >= 0
        won = tri[hit]
        node[hit], material[hit] = pnode[won], pmaterial[won]
        a, b, c = p[won, 0], p[won, 1], p[won, 2]
        at = directions[hit] * distance[hit, None]
        square = np.einsum("ij,ij->i", cross[won], cross[won])
        wb = np.einsum("ij,ij->i", np.cross(at - a, c - a), cross[won]) / square
        wc = np.einsum("ij,ij->i", np.cross(b - a, at - a), cross[won]) / square
        uv[hit] = np.einsum("pi,pij->pj", np.stack([1 - wb - wc, wb, wc], 1), puv[won])
    names = np.array([x.name or "" for x in caught["gltf"].data.nodes or []])
    return dict(hit=np.isfinite(distance), distance=distance, normal=normal @ TO_BLENDER, node=node, names=names,
                material=material, uv=uv)


jobs_path, out_path = sys.argv[sys.argv.index("--") + 1 :]
jobs = json.load(open(jobs_path))
out, loaded, failure = {}, None, None
for i, job in enumerate(jobs):
    began = time.time()
    try:
        if job["model"] != loaded:
            loaded, failure = job["model"], None
            try:
                load(loaded)
            except Exception as problem:
                failure = str(problem) or repr(problem)
        if failure:
            raise RuntimeError(failure)
        for key, value in answer(job).items():
            out[f"{i}.{key}"] = value
    except Exception as problem:
        traceback.print_exc()
        out[f"{i}.error"] = str(problem)
    print(f"job {i + 1}/{len(jobs)} {time.time() - began:.2f} s {job['model']}", flush=True)
np.savez_compressed(out_path, **out)
