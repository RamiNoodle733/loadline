"""The base for the website's 3D calendar of the 2026 backtest, built in Blender.

    blender -b --factory-startup -P visuals/calendar_board.py -- --glb <abs>/site/img/3d/calendar-4.glb --across 4
    blender -b --factory-startup -P visuals/calendar_board.py -- --glb <abs>/site/img/3d/calendar-3.glb --across 3

A year at a glance, like a wall calendar: twelve month grids on an obsidian slab with brushed-silver
sides and an emerald inlay along its front, each month framed in silver, Monday to Sunday across and its
weeks running front to back. Four months across for wide screens, three for narrow ones. The website
(site/js/calendar.js) stands a bar on each day of the backtest, as tall as that day's average forecast
miss. Both use the same layout (web coordinates; Blender's y axis becomes the web's -z):

    month m (0 = January) sits in block column m % across, block row m // across
    block left x  = column * (7 * 0.6 + 0.9) - width / 2
    block back z  = row * (6 * 0.6 + 1.2) - depth / 2 + 0.6     (the 0.6 leaves room for the month's name)
    day cell      = weekday (Monday 0) across, week of the month front to back, 0.6 square
"""
import argparse
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb")
ap.add_argument("--still")
ap.add_argument("--across", type=int, default=4)
ap.add_argument("--res", default="1800x1100")
ap.add_argument("--samples", type=int, default=96)
args = ap.parse_args(argv)

CELL, GAP_X, GAP_Z, LABEL = 0.6, 0.9, 1.2, 0.6
ACROSS = args.across
DOWN = -(-12 // ACROSS)
BLOCK_W, BLOCK_D = 7 * CELL, 6 * CELL
WIDTH = ACROSS * BLOCK_W + (ACROSS - 1) * GAP_X
DEPTH = DOWN * BLOCK_D + (DOWN - 1) * GAP_Z + LABEL


def block(month):
    """(left x, back z) of a month's grid in web coordinates."""
    col, row = month % ACROSS, month // ACROSS
    return col * (BLOCK_W + GAP_X) - WIDTH / 2, row * (BLOCK_D + GAP_Z) - DEPTH / 2 + LABEL


def lin(hex_color):
    h = hex_color.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def material(name, base, metallic=0.0, roughness=0.5, coat=0.0, emission=None, strength=0.0):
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


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
OBSIDIAN = material("Obsidian base top", "#111917", 0.0, 0.32, coat=0.85)
SILVER = material("Brushed silver", "#C9D2CF", 1.0, 0.26)
FRAME = material("Month frame", "#DCE3E0", 1.0, 0.2)
GRID = material("Day grid", "#18211E", 0.0, 0.5)
EMERALD = material("Emerald inlay", "#18A874", 0.0, 0.4, emission="#18A874", strength=5.0)
parts = []


def box(name, x0, x1, z0, z1, y0, y1, mat, bevel=0.0):
    """A box given web-space extents (x across, z toward the viewer, y up)."""
    bpy.ops.mesh.primitive_cube_add(size=2, location=((x0 + x1) / 2, -(z0 + z1) / 2, (y0 + y1) / 2))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = ((x1 - x0) / 2, (z1 - z0) / 2, (y1 - y0) / 2)
    bpy.ops.object.transform_apply(scale=True)
    obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width, mod.segments = bevel, 3
        for poly in obj.data.polygons:
            poly.use_smooth = True
    parts.append(obj)
    return obj


# ---------- the slab ----------
MARGIN, FRONT, THICK = 0.8, 1.2, 0.5
slab = box("Base", -WIDTH / 2 - MARGIN, WIDTH / 2 + MARGIN, -DEPTH / 2 - MARGIN, DEPTH / 2 + FRONT, -THICK, 0,
           OBSIDIAN, bevel=0.06)
slab.data.materials.append(SILVER)
for poly in slab.data.polygons:
    poly.material_index = 0 if poly.normal.z > 0.5 else 1
box("Emerald inlay", -WIDTH / 2, WIDTH / 2, DEPTH / 2 + FRONT - 0.5, DEPTH / 2 + FRONT - 0.44, -0.01, 0.012, EMERALD)

# ---------- each month: a silver frame and a faint grid of its 7 x 6 day cells ----------
W, H = 0.035, 0.016
for month in range(12):
    x0, z0 = block(month)
    x1, z1 = x0 + BLOCK_W, z0 + BLOCK_D
    pad = 0.1
    box(f"Frame {month + 1:02d} back", x0 - pad, x1 + pad, z0 - pad - W, z0 - pad, 0, H, FRAME)
    box(f"Frame {month + 1:02d} front", x0 - pad, x1 + pad, z1 + pad, z1 + pad + W, 0, H, FRAME)
    box(f"Frame {month + 1:02d} left", x0 - pad - W, x0 - pad, z0 - pad - W, z1 + pad + W, 0, H, FRAME)
    box(f"Frame {month + 1:02d} right", x1 + pad, x1 + pad + W, z0 - pad - W, z1 + pad + W, 0, H, FRAME)
    for k in range(1, 7):  # faint lines between the days
        box(f"Grid {month + 1:02d} col {k}", x0 + k * CELL - 0.008, x0 + k * CELL + 0.008, z0, z1, 0, 0.004, GRID)
    for k in range(1, 6):
        box(f"Grid {month + 1:02d} row {k}", x0, x1, z0 + k * CELL - 0.008, z0 + k * CELL + 0.008, 0, 0.004, GRID)

if args.glb:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in parts:
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=args.glb, export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True)
    print("wrote", args.glb, f"({ACROSS} across, {DOWN} down, {WIDTH:.1f} x {DEPTH:.1f})")

if not args.still:
    sys.exit(0)

# ---------- a still of the empty base, to check the materials ----------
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
    obj.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


area("Key", (-10, -14, 16), 14, 2600)
area("Fill", (14, -8, 9), 10, 900)
area("Rim, emerald", (0, 14, 6), 12, 900, "#18A874")
cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = 40
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
cam.location = (2, -24, 22)
cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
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
