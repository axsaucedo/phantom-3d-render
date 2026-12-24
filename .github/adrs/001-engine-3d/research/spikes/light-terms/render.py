"""Runs inside Blender: loads each case's glTF with Blender's own importer, swaps the material for one isolated term, renders linear floats.

Blender --background --factory-startup --python render.py -- <folder with cases.json>
"""
import json, math, os, sys
import bpy
import mathutils
import numpy as np

folder = sys.argv[sys.argv.index("--") + 1]
cases = json.load(open(os.path.join(folder, "cases.json")))
importer_energy = {}


def new_nodes(material):
    material.use_nodes = True
    tree = material.node_tree
    out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
    return tree, out


def principled(tree, m, distribution):
    n = tree.nodes.new("ShaderNodeBsdfPrincipled")
    n.distribution = distribution
    n.inputs["Base Color"].default_value = (*m["color"], 1)
    n.inputs["Roughness"].default_value = m["roughness"]
    n.inputs["Metallic"].default_value = m.get("metallic", 0)
    n.inputs["IOR"].default_value = 1.5
    return n


def glossy(tree, m, distribution="GGX"):
    n = tree.nodes.new("ShaderNodeBsdfAnisotropic")
    n.distribution = distribution
    n.inputs["Color"].default_value = (1, 1, 1, 1)
    n.inputs["Roughness"].default_value = m["roughness"]
    return n


def swap(material, m, term):
    """Each term is the simplest Cycles node that contains it and nothing else."""
    if term == "keep":
        return
    if term == "decoded first":
        # Cycles filters 8 bit pictures before it decodes them. A float picture, decoded by Blender beforehand, filters as glTF asks.
        for node in (n for n in material.node_tree.nodes if n.type == "TEX_IMAGE"):
            px = np.array(node.image.pixels).reshape(-1, 4)
            px[:, :3] = [mathutils.Color(c).from_srgb_to_scene_linear()[:] for c in px[:, :3]]
            image = bpy.data.images.new("decoded", *node.image.size, float_buffer=True, is_data=True)
            image.pixels = px.ravel()
            image.pack()
            node.image = image
        return
    tree, out = new_nodes(material)
    if term == "diffuse":
        n = tree.nodes.new("ShaderNodeBsdfDiffuse")
        n.inputs["Color"].default_value = (*m.get("color", [1, 1, 1]), 1)
        n.inputs["Roughness"].default_value = 0
    elif term == "specular":
        n = glossy(tree, m)
    elif term == "metal":
        n = principled(tree, {**m, "metallic": 1}, "GGX")
    elif term == "dielectric specular":
        # Metal at f0 = 0.04 with a white edge is Schlick's formula; the Principled dielectric is not.
        n = principled(tree, {**m, "color": [0.04] * 3, "metallic": 1}, "GGX")
    elif term == "whole, single":
        n = principled(tree, m, "GGX")
    elif term == "whole, multiple":
        n = principled(tree, m, "MULTI_GGX")
    normal_map = next((x for x in tree.nodes if x.type == "NORMAL_MAP"), None)
    if normal_map:
        tree.links.new(normal_map.outputs[0], n.inputs["Normal"])
    tree.links.new(n.outputs[0], out.inputs["Surface"])


for case in cases:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    path = os.path.join(folder, case["name"] + ".gltf")
    for mode in ("SPEC", "RAW", "COMPAT") if case.get("light") else ("COMPAT",):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=path, export_import_convert_lighting_mode=mode)
        for lamp in bpy.data.lights:
            importer_energy[f"{case['name']} {mode}"] = [lamp.energy, getattr(lamp, "spot_blend", None)]
    scene = bpy.context.scene
    scene.camera = next(o for o in scene.objects if o.type == "CAMERA")

    light = case.get("light")
    if light:
        lamp = bpy.data.lights[0]
        # Cycles' sun strength is what a facing surface receives, per square metre: lux as it stands.
        # A lamp of P sends P / (4 pi) into each unit of solid angle: candela times 4 pi. A spot is a lamp with a mask.
        lamp.energy = light["intensity"] * (1 if light["type"] == "directional" else 4 * math.pi)
        if light["type"] == "directional":
            lamp.angle = 0
        else:
            lamp.shadow_soft_size = 0
        if light["type"] == "spot":
            lamp.spot_size = 2 * light["outer"]
            ci, co = math.cos(light["inner"]), math.cos(light["outer"])
            # Cycles ramps over (1 - cos(outer)) * blend, in cosines. The importer sets 1 - inner / outer, in angles.
            lamp.spot_blend = (ci - co) / (1 - co)

    s = scene
    s.render.engine = "CYCLES"
    s.cycles.device = "CPU"
    s.render.threads_mode, s.render.threads = "FIXED", 2
    s.cycles.samples = 1
    s.cycles.use_adaptive_sampling = s.cycles.use_denoising = False
    s.cycles.max_bounces = 0
    s.cycles.sample_clamp_direct = s.cycles.sample_clamp_indirect = 0
    s.cycles.blur_glossy = 0
    s.cycles.light_sampling_threshold = 0
    # One ray through the middle of the pixel, so the formula can be asked at one point.
    s.cycles.pixel_filter_type, s.cycles.filter_width = "GAUSSIAN", 0.01
    s.render.resolution_x = s.render.resolution_y = case["size"]
    s.render.resolution_percentage = 100
    s.view_settings.view_transform = "Raw"
    s.render.image_settings.file_format = "OPEN_EXR"
    s.render.image_settings.color_depth = "32"
    s.render.image_settings.color_mode = "RGB"

    material = next(o for o in s.objects if o.type == "MESH").data.materials[0]
    if hasattr(material.cycles, "use_bump_map_correction"):
        material.cycles.use_bump_map_correction = False
    original = material
    mesh = next(o for o in s.objects if o.type == "MESH").data
    for term in case["terms"]:
        mesh.materials[0] = original.copy()
        swap(mesh.materials[0], case.get("material", {}), term)
        name = f"{case['name']}.{term.replace(' ', '_').replace(',', '')}"
        s.render.filepath = os.path.join(folder, name + ".exr")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(s.render.filepath)
        image.colorspace_settings.name = "Non-Color"
        px = np.empty(case["size"] ** 2 * image.channels, np.float32)
        image.pixels.foreach_get(px)
        np.save(os.path.join(folder, name + ".npy"), px.reshape(case["size"], case["size"], -1)[::-1, :, :3])

json.dump({"blender": bpy.app.version_string, "importer": importer_energy}, open(os.path.join(folder, "blender.json"), "w"), indent=1)
print("RENDERED", len(cases), "cases")
