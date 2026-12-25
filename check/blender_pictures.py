"""Draws pictures with Blender Cycles as e3d means them: one sun from the camera, no shadows, no light that bounces. Runs inside Blender:

    Blender --background --factory-startup --python blender_pictures.py -- jobs.json

A job is one of blender_rays.py with "to", the PNG to write, and "power", the light of the sun in lux.
"""
import json
import os
import sys

import bpy
from mathutils import Matrix

path = sys.argv[sys.argv.index("--") + 1]
folder = os.path.dirname(path)
# blender_rays.py answers its jobs as it is read. Here only its way to load and pose a file is wanted, so it gets none.
nothing = os.path.join(folder, "nothing.json")
with open(nothing, "w") as f:
    f.write("[]")
sys.argv = ["", "--", nothing, os.path.join(folder, "nothing.npz")]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_rays as rays
import numpy as np

for job in json.load(open(path)):
    rays.load(job["model"])
    rays.set_pose(job.get("animation"), job.get("time", 0.0))
    scene, view = bpy.context.scene, job["camera"]
    eye, target, up = (rays.TO_BLENDER @ np.array(view[k], float) for k in ("eye", "target", "up"))
    back = (eye - target) / np.linalg.norm(eye - target)
    right = np.cross(up, back) / np.linalg.norm(np.cross(up, back))
    place = np.eye(4)
    place[:3, 0], place[:3, 1], place[:3, 2], place[:3, 3] = right, np.cross(back, right), back, eye

    lens = bpy.data.cameras.new("eye")
    lens.sensor_fit, lens.angle, lens.clip_start, lens.clip_end = "VERTICAL", view["yfov"], 1e-4, 1e5
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy, sun.angle, sun.use_shadow = job["power"], 0, False
    for thing in (lens, sun):
        ob = bpy.data.objects.new(thing.name, thing)
        ob.matrix_world = Matrix(place.tolist())
        scene.collection.objects.link(ob)
        if thing is lens:
            scene.camera = ob

    r, c = scene.render, scene.cycles
    r.engine, r.resolution_x, r.resolution_y, r.resolution_percentage, r.film_transparent, r.filepath = "CYCLES", job["width"], job["height"], 100, True, job["to"]
    r.threads_mode, r.threads = "FIXED", 2
    r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.color_depth = "PNG", "RGBA", "16"
    c.device, c.samples, c.use_denoising, c.max_bounces, c.pixel_filter_type, c.use_adaptive_sampling = "CPU", 64, False, 0, "BOX", False
    scene.view_settings.view_transform, scene.view_settings.look = "Standard", "None"
    bpy.ops.render.render(write_still=True)
