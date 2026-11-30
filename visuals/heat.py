"""The stand for the +1°F study's 3D view on the website, built in Blender.

    blender -b --factory-startup -P visuals/heat.py -- --glb <abs>/site/img/3d/heat.glb [--still <abs>/visuals/renders/heat.png]

An obsidian base with brushed-silver sides and an amber inlay along its front, and three glass panes in
silver frames standing in silver rails, one pane per summer: 2024 at the back, 2026 at the front. The
website (site/js/heat.js) puts each summer's days on its pane as points, using the same scale as here:

    across:  x = (high °F - 90) * 0.72        so 76°F to 104°F spans about -10 to +10
    up:      height = (peak GW - 50) * 0.27   so 50 GW sits on the base and 95 GW near the top

Blender's y axis becomes the web's -z, so the panes at Blender y = +4.2, 0, -4.2 end up at web z = -4.2
(2024), 0 (2025) and +4.2 (2026). An empty named "Summer <year>" marks each pane's origin.
"""
import argparse
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb")
ap.add_argument("--still")
ap.add_argument("--res", default="2000x1250")
ap.add_argument("--samples", type=int, default=128)
args = ap.parse_args(argv)

SUMMERS = {2024: 4.2, 2025: 0.0, 2026: -4.2}  # Blender y of each pane
HALF_WIDTH = 10.6                              # the pane spans 75.3°F to 104.7°F
PANE_HEIGHT = 12.4                             # up to about 96 GW
BASE = (11.6, 6.4, 0.7)                        # half width, half depth, thickness


def lin(hex_color):
    h = hex_color.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def material(name, base, metallic=0.0, roughness=0.5, coat=0.0, emission=None, strength=0.0, alpha=1.0):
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
    if alpha < 1:
        bsdf.inputs["Alpha"].default_value = alpha
        try:
            mat.surface_render_method = "BLENDED"
        except AttributeError:
            mat.blend_method = "BLEND"
    return mat


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
OBSIDIAN = material("Obsidian base top", "#111917", 0.0, 0.3, coat=0.9)
SILVER = material("Brushed silver", "#C9D2CF", 1.0, 0.26)
RAIL = material("Silver rail", "#D9E0DD", 1.0, 0.18)
GLASS = material("Pane glass", "#DCE6E2", 0.0, 0.05, alpha=0.12)
AMBER = material("Amber inlay", "#F0A53A", 0.0, 0.4, emission="#F0A53A", strength=5.0)

parts = []


def box(name, half, center, mat, bevel=0.0, segments=3):
    bpy.ops.mesh.primitive_cube_add(size=2, location=center)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = half
    bpy.ops.object.transform_apply(scale=True)
    obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width, mod.segments = bevel, segments
        for poly in obj.data.polygons:
            poly.use_smooth = True
    parts.append(obj)
    return obj


# ---------- the base: obsidian on top, silver on the sides ----------
hx, hy, depth = BASE
base = box("Base", (hx, hy, depth / 2), (0, 0, -depth / 2), OBSIDIAN, bevel=0.07)
base.data.materials.append(SILVER)
for poly in base.data.polygons:
    poly.material_index = 0 if poly.normal.z > 0.5 else 1
box("Amber inlay", (hx - 0.5, 0.035, 0.02), (0, -hy + 0.32, 0.005), AMBER)

# ---------- three panes, each in a silver frame, standing in a pair of rails ----------
FRAME = 0.07
for year, y in SUMMERS.items():
    box(f"Rail front {year}", (HALF_WIDTH + 0.35, 0.05, 0.14), (0, y - 0.13, 0.12), RAIL, bevel=0.03)
    box(f"Rail back {year}", (HALF_WIDTH + 0.35, 0.05, 0.14), (0, y + 0.13, 0.12), RAIL, bevel=0.03)
    box(f"Pane {year}", (HALF_WIDTH, 0.025, PANE_HEIGHT / 2), (0, y, PANE_HEIGHT / 2), GLASS)
    for name, half, center in [
        ("top", (HALF_WIDTH + FRAME, FRAME, FRAME), (0, y, PANE_HEIGHT)),
        ("left", (FRAME, FRAME, PANE_HEIGHT / 2), (-HALF_WIDTH, y, PANE_HEIGHT / 2)),
        ("right", (FRAME, FRAME, PANE_HEIGHT / 2), (HALF_WIDTH, y, PANE_HEIGHT / 2)),
    ]:
        box(f"Frame {name} {year}", half, center, SILVER, bevel=0.025, segments=2)
    empty = bpy.data.objects.new(f"Summer {year}", None)
    scene.collection.objects.link(empty)
    empty.location = (0, y, 0)
    parts.append(empty)

if args.glb:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in parts:
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=args.glb, export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True)
    print("wrote", args.glb)

if not args.still:
    sys.exit(0)

# ---------- a still of the empty stand, to check the materials ----------
world = bpy.data.worlds.new("World")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = lin("#030505")
scene.world = world


def area(name, loc, size, energy, color="#E3E9E6"):
    data = bpy.data.lights.new(name, "AREA")
    data.size, data.energy, data.color = size, energy, lin(color)[:3]
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = Vector(loc)
    obj.rotation_euler = (Vector((0, 0, 4)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


area("Key", (-14, -18, 20), 12, 3200)
area("Fill", (18, -10, 10), 8, 1200)
area("Rim, amber", (6, 20, 8), 8, 1600, "#F0A53A")
cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = 40
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
cam.location = (20, -30, 14)
cam.rotation_euler = (Vector((0, 0, 5.5)) - cam.location).to_track_quat("-Z", "Y").to_euler()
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
scene.render.filepath = args.still
bpy.ops.render.render(write_still=True)
print("wrote", args.still)
