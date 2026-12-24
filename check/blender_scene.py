"""Builds a scene in Blender and exports it as glTF by itself: nested, turned, stretched and mirrored parts, and a camera under a turned and scaled parent.

Runs before blender_rays.py in the same start and writes made.glb and made.gltf beside its jobs.json. shapes.py knows where the camera is.
"""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

folder = Path(sys.argv[sys.argv.index("--") + 1]).parent
bpy.ops.wm.read_factory_settings(use_empty=True)


def put(make, name, parent=None, at=(0, 0, 0), turn=(0, 0, 0), scale=(1, 1, 1), hide_back=None, **how):
    make(**how)
    ob = bpy.context.object
    ob.name, ob.parent, ob.location, ob.rotation_euler, ob.scale = name, parent, at, turn, scale
    if hide_back is not None:
        paint = bpy.data.materials.new(name)
        paint.use_backface_culling = hide_back
        ob.data.materials.append(paint)
    return ob


add = bpy.ops.object
mesh = bpy.ops.mesh
arm = put(add.empty_add, "arm", at=(0.5, 0.3, 0.2), turn=(0.3, 0.5, 0.7), scale=(1.5, 0.7, 1.2))
box = put(mesh.primitive_cube_add, "box", arm, (0.4, 0, 0.3), (0.2, 0.9, 0), (0.6, 0.4, 0.8), True)
put(mesh.primitive_cone_add, "cone", box, (0, 0, 1.8), (0.5, 0, 0.4), (-1, 1, 0.8), True, vertices=9)
put(mesh.primitive_torus_add, "ring", arm, (-1.5, 0.5, 0), (1.1, 0.2, 0), (0.8, 0.8, 1.6), False)
head = put(mesh.primitive_monkey_add, "head", at=(0, -1.6, 0.4), turn=(0.1, 0, 2.5), scale=(0.7, 0.7, 0.7), hide_back=True)
twin = head.copy()
twin.name, twin.location, twin.scale = "twin", (1.8, 1.4, -0.6), (0.5, -0.8, 0.6)
bpy.context.collection.objects.link(twin)
put(mesh.primitive_grid_add, "floor", at=(0, 0, -1.2), scale=(2.5, 2, 1), hide_back=False)

boom = put(add.empty_add, "boom", turn=(0, 0, 0.4), scale=(2, 2, 2))
eye, target = Vector((1.5, -2.5, 1.25)), Vector((0.1, 0.05, 0))
camera = put(add.camera_add, "camera", boom, eye)
camera.rotation_euler = (target - eye).to_track_quat("-Z", "Y").to_euler()
camera.data.sensor_fit, camera.data.angle, camera.data.clip_start = "VERTICAL", 0.7, 0.01
scene = bpy.context.scene
scene.render.resolution_x, scene.render.resolution_y = 256, 144

for kind, name in (("GLB", "made.glb"), ("GLTF_SEPARATE", "made.gltf")):
    bpy.ops.export_scene.gltf(filepath=str(folder / name), export_format=kind, export_cameras=True)
