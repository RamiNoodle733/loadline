"""The 2026 backtest as three metal bars, rendered in Blender from results/scorecard.json.

    blender -b --factory-startup -P visuals/bars.py -- --scorecard <abs>/results/scorecard.json --out <abs>/site/img/bars.png

Each bar is as tall as that forecast's average miss per hour (lower is better): same hour last week,
Loadline, and ERCOT's own forecast, left to right. Brushed metal bodies with a glowing glass cap in each
forecast's color on the site: steel grey, emerald and violet. The camera is orthographic and square-on,
so the bars sit at exactly 1/6, 1/2 and 5/6 of the width and the page can put labels under them.
"""
import argparse
import json
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--scorecard", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--res", default="1800x1150")
ap.add_argument("--samples", type=int, default=160)
args = ap.parse_args(argv)

overall = json.load(open(args.scorecard))["overall"]
BARS = [("same_hour_last_week", "#8A9692", 0.6), ("loadline", "#18A874", 1.6), ("ercot", "#9085E9", 1.4)]
SPACING, WIDTH = 3.0, 1.35


def lin(hex_color):
    h = hex_color.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def material(name, base, metallic, roughness, emission=None, strength=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = lin(base)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Coat Weight"].default_value = coat
    if emission:
        bsdf.inputs["Emission Color"].default_value = lin(emission)
        bsdf.inputs["Emission Strength"].default_value = strength
    return mat


def box(name, size, location, mat, bevel=0.06):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(scale=True)
    mod = obj.modifiers.new("bevel", "BEVEL")
    mod.width, mod.segments = bevel, 4
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
SILVER = material("Brushed silver", "#C3CCC9", 1.0, 0.3)
OBSIDIAN = material("Obsidian plinth", "#101715", 0.0, 0.55, coat=0.15)
EDGE = material("Plinth edge", "#D5DDDA", 1.0, 0.18)

box("Plinth", (SPACING * 3, 2.4, 0.3), (0, 0, -0.15), OBSIDIAN, bevel=0.05)
box("Plinth edge", (SPACING * 3 + 0.04, 2.44, 0.05), (0, 0, -0.32), EDGE, bevel=0.02)
for i, (key, color, glow) in enumerate(BARS):
    x = (i - 1) * SPACING
    height = overall[key]["mae_gw"]
    cap = 0.28
    box(f"Bar {key}", (WIDTH, WIDTH, height - cap), (x, 0, (height - cap) / 2), SILVER)
    rough = 0.65 if key == "same_hour_last_week" else 0.15  # the grey cap stays matte so no green reflects in it
    box(f"Cap {key}", (WIDTH * 0.98, WIDTH * 0.98, cap),
        (x, 0, height - cap / 2), material(f"Cap {key}", color, 0.0, rough, emission=color, strength=glow), bevel=0.05)

world = bpy.data.worlds.new("World")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = lin("#0B0F0E")
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
scene.world = world


def area(name, loc, size, energy, color="#E3E9E6"):
    data = bpy.data.lights.new(name, "AREA")
    data.size, data.energy, data.color = size, energy, lin(color)[:3]
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = Vector(loc)
    obj.rotation_euler = (Vector((0, 0, 1.5)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


area("Key", (-6, -8, 7), 6, 900)
area("Fill", (7, -6, 4), 5, 350)
area("Top", (0, 0, 10), 10, 500)
area("Rim, emerald", (0, 7, 4), 8, 350, "#18A874")
area("Softbox, front", (0, -9, 5.5), 11, 650)

cam_data = bpy.data.cameras.new("Camera")
cam_data.type = "ORTHO"
cam_data.ortho_scale = SPACING * 3
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
tilt = math.radians(11)
cam.location = (0, -20 * math.cos(tilt), 2.45 + 20 * math.sin(tilt))
cam.rotation_euler = (math.pi / 2 - tilt, 0, 0)
scene.camera = cam

scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for dev in prefs.devices:
    dev.use = dev.type == "OPTIX"
scene.cycles.device = "GPU"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
w, h = (int(v) for v in args.res.split("x"))
scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = w, h, 100
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except Exception:
    pass
try:
    ng = bpy.data.node_groups.new("Glow", "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.inputs["Type"].default_value = "Bloom"
    glare.inputs["Threshold"].default_value = 1.0
    glare.inputs["Strength"].default_value = 0.35
    out = ng.nodes.new("NodeGroupOutput")
    ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
    ng.links.new(glare.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
except Exception as error:
    print("compositor skipped:", error)
scene.render.film_transparent = True  # the bars stand on the page itself
scene.render.image_settings.color_mode = "RGBA"
scene.render.filepath = args.out
bpy.ops.render.render(write_still=True)
print("wrote", args.out)
