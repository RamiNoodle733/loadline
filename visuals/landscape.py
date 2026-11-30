"""Loadline hero: a year of real ERCOT hourly demand as 365 obsidian slices.

Each slice is one day; its top edge is that day's 24-hour load curve and carries a glowing line.
Hours run left to right (midnight to 11 p.m.), days run away from the camera, height is demand
above 30 GW. The brightest line is the year's record day. Built only from year.csv, which
export_year.py writes from EIA-930.

Render (Blender 5.2, Cycles; pass absolute paths, Blender resolves relative ones oddly):
blender -b --factory-startup -P landscape.py -- --csv <abs>/year.csv --out <abs>/renders/loadline-year
        --views hero,object,low --res 2560x1440 --samples 192
"""
import argparse
import csv
import math
import sys

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True)
ap.add_argument("--out", required=True, help="output path prefix; _<view>.png is appended")
ap.add_argument("--views", default="low")
ap.add_argument("--res", default="960x540")
ap.add_argument("--samples", type=int, default=64)
ap.add_argument("--glow", type=float, default=1.0, help="multiplier on line emission")
ap.add_argument("--horizon", type=float, default=0.0, help="optional glow card behind the slab (0 = off; the sky carries the glow)")
ap.add_argument("--thickness", type=float, default=0.72, help="slice thickness as a share of day spacing")
ap.add_argument("--save-blend", default=None)
args = ap.parse_args(argv)

# ---------------------------------------------------------------- palette (sRGB hex -> linear)
def lin(hex_color, alpha=1.0):
    h = hex_color.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4 for u in c) + (alpha,)

OBSIDIAN, EMERALD, DEEP, VIOLET, SILVER = "#0B0F0E", "#18A874", "#0F7A52", "#9085E9", "#E3E9E6"

# ---------------------------------------------------------------- data
with open(args.csv, newline="") as f:
    rows = list(csv.reader(f))[1:]
days = [r[0] for r in rows]
gw = np.array([[float(v) for v in r[1:25]] for r in rows])  # (365, 24)
D = len(days)
peak_day = int(np.unravel_index(gw.argmax(), gw.shape)[0])
month_starts = [i for i, d in enumerate(days) if d.endswith("-01")]
print(f"{D} days, {days[0]} .. {days[-1]}, record {gw.max():.1f} GW on {days[peak_day]}")

# Catmull-Rom through the 24 hourly values: passes through every real point, smooth between them.
U = 4
def upsample(v):
    n = len(v)
    out = []
    for i in range(n - 1):
        p0, p1, p2, p3 = v[max(i - 1, 0)], v[i], v[i + 1], v[min(i + 2, n - 1)]
        for s in range(U):
            t = s / U
            out.append(0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(v[-1])
    return np.array(out)

smooth = np.array([upsample(row) for row in gw])  # (365, 93)
NX = smooth.shape[1]

# layout: hours across X, days away from the camera along Y, demand up Z
SX, SY, SZ, BASE_GW = 1.0, 0.12, 0.13, 30.0
xs = (np.linspace(0, 23, NX) - 11.5) * SX
ys = np.arange(D) * SY
zs = (smooth - BASE_GW) * SZ
Z_LO, Z_HI = float(zs.min()), float(zs.max())

# ---------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def new_material(name):
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
    except Exception:
        pass
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return mat, nt

def link_object(name, data):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj

# ---------------------------------------------------------------- 365 slices, one per day
# Each slice is a thin card whose top edge is that day's real load curve. Days are never blended
# together: day-to-day weather swings are real, so each day stands on its own.
T = SY * args.thickness
verts, faces = [], []
for d in range(D):
    base = len(verts)
    for yy in (ys[d] - T / 2, ys[d] + T / 2):
        verts += [(float(xs[i]), float(yy), float(zs[d, i])) for i in range(NX)]
        verts += [(float(xs[i]), float(yy), 0.0) for i in range(NX)]
    ft, fb, bt, bb = base, base + NX, base + 2 * NX, base + 3 * NX
    for i in range(NX - 1):
        faces.append((fb + i, fb + i + 1, ft + i + 1, ft + i))  # front, faces -Y
        faces.append((bb + i + 1, bb + i, bt + i, bt + i + 1))  # back, faces +Y
        faces.append((ft + i, ft + i + 1, bt + i + 1, bt + i))  # top
    faces.append((fb, ft, bt, bb))  # midnight end
    faces.append((fb + NX - 1, bb + NX - 1, bt + NX - 1, ft + NX - 1))  # 11 p.m. end
slices = bpy.data.meshes.new("year_slices")
slices.from_pydata(verts, [], faces)
slices.update()
import bmesh
bm = bmesh.new()
bm.from_mesh(slices)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(slices)
bm.free()
for p in slices.polygons:
    p.use_smooth = True
try:
    slices.set_sharp_from_angle(angle=math.radians(35))
except Exception as e:
    print("sharp edges skipped:", e)

obsidian, nt = new_material("Obsidian")
bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
bsdf.inputs["Base Color"].default_value = lin("#07090A")
bsdf.inputs["Roughness"].default_value = 0.22
bsdf.inputs["Specular IOR Level"].default_value = 0.6
bsdf.inputs["Coat Weight"].default_value = 0.6
bsdf.inputs["Coat Roughness"].default_value = 0.04
out = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

slices.materials.append(obsidian)
link_object("Year slices", slices)

# ---------------------------------------------------------------- the load lines
def glow_material(name, low_hex, mid_hex, high_hex, strength_lo, strength_hi):
    mat, nt = new_material(name)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["From Min"].default_value = Z_LO
    rng.inputs["From Max"].default_value = Z_HI
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.0, lin(low_hex)
    els[1].position, els[1].color = 1.0, lin(high_hex)
    mid = els.new(0.6)
    mid.color = lin(mid_hex)
    power = nt.nodes.new("ShaderNodeMapRange")
    power.inputs["From Min"].default_value = Z_LO
    power.inputs["From Max"].default_value = Z_HI
    power.inputs["To Min"].default_value = strength_lo * args.glow
    power.inputs["To Max"].default_value = strength_hi * args.glow
    emit = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], rng.inputs["Value"])
    nt.links.new(sep.outputs["Z"], power.inputs["Value"])
    nt.links.new(rng.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    nt.links.new(power.outputs["Result"], emit.inputs["Strength"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat

def line_object(name, day_indices, radius, material):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 2
    cu.use_fill_caps = True
    for d in day_indices:
        sp = cu.splines.new("POLY")
        sp.points.add(NX - 1)
        co = np.column_stack([xs, np.full(NX, ys[d] - T / 2 + radius * 0.6), zs[d], np.ones(NX)])
        sp.points.foreach_set("co", co.ravel())
    cu.materials.append(material)
    return link_object(name, cu)

lines_mat = glow_material("Load line glow", DEEP, EMERALD, "#B8F2D9", 1.0, 7.0)
index_mat = glow_material("Month line glow", EMERALD, "#5FD6A6", "#DDFBEF", 2.0, 11.0)
record_mat = glow_material("Record day glow", SILVER, SILVER, "#FFFFFF", 8.0, 26.0)

ordinary = [d for d in range(D) if d not in month_starts and d != peak_day]
line_object("Load lines", ordinary, 0.011, lines_mat)
line_object("Month lines", [d for d in month_starts if d != peak_day], 0.016, index_mat)
line_object("Record day", [peak_day], 0.02, record_mat)

# ---------------------------------------------------------------- floor
floor_me = bpy.data.meshes.new("floor")
S = 20000  # effectively endless, so its far edge sits on the true (level) horizon
floor_me.from_pydata([(-S, -S, -0.002), (S, -S, -0.002), (S, S, -0.002), (-S, S, -0.002)], [], [(0, 1, 2, 3)])
floor_mat, nt = new_material("Floor")
bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
bsdf.inputs["Base Color"].default_value = lin("#050607")
bsdf.inputs["Specular IOR Level"].default_value = 0.5
noise = nt.nodes.new("ShaderNodeTexNoise")
noise.inputs["Scale"].default_value = 0.35
rough = nt.nodes.new("ShaderNodeMapRange")
rough.inputs["To Min"].default_value = 0.03
rough.inputs["To Max"].default_value = 0.09
nt.links.new(noise.outputs["Fac"], rough.inputs["Value"])
nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])
out = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
floor_me.materials.append(floor_mat)
link_object("Floor", floor_me)

# ---------------------------------------------------------------- world: black, faint violet horizon
world = bpy.data.worlds.new("Night")
scene.world = world
try:
    world.use_nodes = True
except Exception:
    pass
nt = world.node_tree
for n in list(nt.nodes):
    nt.nodes.remove(n)
coords = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
band = nt.nodes.new("ShaderNodeMapRange")
band.inputs["From Min"].default_value = -0.005
band.inputs["From Max"].default_value = 0.045
band.inputs["To Min"].default_value = 1.0
band.inputs["To Max"].default_value = 0.0
ramp = nt.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].color = lin("#020303")
ramp.color_ramp.elements[1].color = (0.07, 0.058, 0.21, 1.0)
ramp.color_ramp.interpolation = "EASE"
bg = nt.nodes.new("ShaderNodeBackground")
bg.inputs["Strength"].default_value = 1.0
wout = nt.nodes.new("ShaderNodeOutputWorld")
nt.links.new(coords.outputs["Generated"], sep.inputs[0])
nt.links.new(sep.outputs["Z"], band.inputs["Value"])
# A soft spot of violet glow just above the horizon, behind the slab (+Y): exp(-(x/a)^2 - (z/b)^2)
def wmath(op, a, b=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for k, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[k].default_value = v
        else:
            nt.links.new(v, n.inputs[k])
    return n.outputs[0]
# centered slightly right, behind the summer afternoon peak
gx = wmath("POWER", wmath("DIVIDE", wmath("SUBTRACT", sep.outputs["X"], 0.08), 0.11), 2.0)
gz = wmath("POWER", wmath("DIVIDE", wmath("SUBTRACT", sep.outputs["Z"], 0.03), 0.022), 2.0)
spot = wmath("EXPONENT", wmath("MULTIPLY", wmath("ADD", gx, gz), -1.0))
ahead = nt.nodes.new("ShaderNodeMapRange")
ahead.inputs["From Min"].default_value = 0.0
ahead.inputs["From Max"].default_value = 0.3
nt.links.new(sep.outputs["Y"], ahead.inputs["Value"])
nt.links.new(wmath("MULTIPLY", spot, ahead.outputs["Result"]), ramp.inputs["Fac"])
nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
nt.links.new(bg.outputs["Background"], wout.inputs["Surface"])
world.mist_settings.start = 20
world.mist_settings.depth = 90
world.mist_settings.falloff = "QUADRATIC"


# ---------------------------------------------------------------- violet horizon glow
# A tall emissive card far behind the slab, brightest where it meets the floor: the backlit haze
# from the style frames. The glossy floor mirrors it.
card_me = bpy.data.meshes.new("horizon_glow")
CW, CH, CY = 320.0, 70.0, float(ys[-1]) + 80.0
card_me.from_pydata([(-CW / 2, CY, 0), (CW / 2, CY, 0), (CW / 2, CY, CH), (-CW / 2, CY, CH)], [], [(0, 1, 2, 3)])
card_mat, nt = new_material("Horizon glow")
tc = nt.nodes.new("ShaderNodeTexCoord")
sxyz = nt.nodes.new("ShaderNodeSeparateXYZ")
up = nt.nodes.new("ShaderNodeMapRange")          # fade upward
up.inputs["From Min"].default_value = 0.0
up.inputs["From Max"].default_value = 0.14
up.inputs["To Min"].default_value = 1.0
up.inputs["To Max"].default_value = 0.0
up_pow = nt.nodes.new("ShaderNodeMath"); up_pow.operation = "POWER"; up_pow.inputs[1].default_value = 2.2
side = nt.nodes.new("ShaderNodeMath"); side.operation = "PINGPONG"; side.inputs[1].default_value = 0.5
side_rng = nt.nodes.new("ShaderNodeMapRange")    # fade toward the card's left and right ends
side_rng.inputs["From Min"].default_value = 0.0
side_rng.inputs["From Max"].default_value = 0.5
side_rng.interpolation_type = "SMOOTHSTEP"
mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
gain = nt.nodes.new("ShaderNodeMath"); gain.operation = "MULTIPLY"; gain.inputs[1].default_value = args.horizon
em = nt.nodes.new("ShaderNodeEmission"); em.inputs["Color"].default_value = lin(VIOLET)
co = nt.nodes.new("ShaderNodeOutputMaterial")
L = nt.links.new
L(tc.outputs["Generated"], sxyz.inputs[0])
L(sxyz.outputs["Z"], up.inputs["Value"]); L(up.outputs["Result"], up_pow.inputs[0])
L(sxyz.outputs["X"], side.inputs[0]); L(side.outputs[0], side_rng.inputs["Value"])
L(up_pow.outputs[0], mul.inputs[0]); L(side_rng.outputs["Result"], mul.inputs[1])
L(mul.outputs[0], gain.inputs[0]); L(gain.outputs[0], em.inputs["Strength"])
L(em.outputs["Emission"], co.inputs["Surface"])
card_me.materials.append(card_mat)
if args.horizon > 0:
    link_object("Horizon glow", card_me)

# ---------------------------------------------------------------- lights
def area_light(name, loc, target, size, size_y, energy, hex_color):
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size, data.size_y = size, size_y
    data.energy = energy
    data.color = lin(hex_color)[:3]
    obj = link_object(name, data)
    obj.location = Vector(loc)
    obj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return obj

center = Vector((0, ys[-1] / 2, 2.5))
rim = area_light("Rim (violet)", (0, ys[-1] + 30, 14), (0, ys[-1] * 0.6, 3), 40, 6, 60000, VIOLET)

top_light = area_light("Top (silver)", (8, 18, 40), tuple(center), 20, 20, 2500, SILVER)
slab_only = bpy.data.collections.new("Slab (lit by rim)")
for name in ("Year slices", "Load lines", "Month lines", "Record day"):
    slab_only.objects.link(bpy.data.objects[name])
try:
    rim.light_linking.receiver_collection = slab_only
    top_light.light_linking.receiver_collection = slab_only
except Exception as e:
    print("light linking skipped:", e)

# ---------------------------------------------------------------- render settings
scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for dev in prefs.devices:
    dev.use = dev.type == "OPTIX"
scene.cycles.device = "GPU"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPTIX"
except Exception:
    pass
scene.cycles.max_bounces = 6
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.cycles.sample_clamp_indirect = 4.0
w, h = (int(v) for v in args.res.split("x"))
scene.render.resolution_x, scene.render.resolution_y = w, h
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except Exception:
    pass
scene.view_layers[0].use_pass_mist = True

# ---------------------------------------------------------------- compositor: bloom, haze, vignette
try:
    ng = bpy.data.node_groups.new("Loadline post", "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.inputs["Type"].default_value = "Bloom"
    glare.inputs["Threshold"].default_value = 0.8
    glare.inputs["Strength"].default_value = 0.55
    glare.inputs["Size"].default_value = 0.6
    haze = ng.nodes.new("ShaderNodeMix")
    haze.data_type = "RGBA"
    haze.blend_type = "SCREEN"
    haze_amt = ng.nodes.new("ShaderNodeMath")
    haze_amt.operation = "MULTIPLY"
    haze_amt.inputs[1].default_value = 0.35
    haze.inputs[7].default_value = lin("#0E1A16")  # B color (haze tint)
    mask = ng.nodes.new("CompositorNodeEllipseMask")
    mask.inputs["Size"].default_value = (0.95, 0.85)
    blur = ng.nodes.new("CompositorNodeBlur")
    blur.inputs["Size"].default_value = (w // 4, h // 4)
    vig = ng.nodes.new("ShaderNodeMix")
    vig.data_type = "RGBA"
    vig.blend_type = "MULTIPLY"
    vig_inv = ng.nodes.new("ShaderNodeMath")
    vig_inv.operation = "SUBTRACT"
    vig_inv.inputs[0].default_value = 1.0
    vig_amt = ng.nodes.new("ShaderNodeMath")
    vig_amt.operation = "MULTIPLY"
    vig_amt.inputs[1].default_value = 0.55
    gout = ng.nodes.new("NodeGroupOutput")
    L = ng.links.new
    L(rl.outputs["Image"], glare.inputs["Image"])
    L(rl.outputs["Mist"], haze_amt.inputs[0])
    L(haze_amt.outputs[0], haze.inputs[0])
    L(glare.outputs["Image"], haze.inputs[6])  # A color
    L(mask.outputs["Mask"], blur.inputs["Image"])
    L(blur.outputs["Image"], vig_inv.inputs[1])
    L(vig_inv.outputs[0], vig_amt.inputs[0])
    L(vig_amt.outputs[0], vig.inputs[0])
    L(haze.outputs[2], vig.inputs[6])
    vig.inputs[7].default_value = (0, 0, 0, 1)
    L(vig.outputs[2], gout.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    print("compositor ready")
except Exception as e:
    print("compositor skipped:", e)

# ---------------------------------------------------------------- cameras
VIEWS = {
    # name: (location, target, lens mm, f-stop)
    "low": ((-4.0, -62.0, 8.5), (1.0, 24.0, 3.6), 90, 5.6),
    "front": ((0.0, -66.0, 13.0), (0.0, 22.0, 2.6), 70, 5.6),
    "object": ((-70.0, -60.0, 42.0), (0.0, 21.0, 2.0), 70, 2.8),
    "hero": ((-52.0, -64.0, 19.0), (3.0, 23.0, 2.8), 80, 2.0, -0.10),
}
cam_data = bpy.data.cameras.new("Camera")
cam_data.sensor_width = 36
cam_data.clip_end = 50000  # see the floor all the way to the horizon, where it mirrors the glow
cam = link_object("Camera", cam_data)
scene.camera = cam
for name in args.views.split(","):
    loc, target, lens, fstop, *shift = VIEWS[name]
    cam_data.shift_x = shift[0] if shift else 0.0
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam_data.lens = lens
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = (Vector(target) - Vector(loc)).length
    cam_data.dof.aperture_fstop = fstop
    scene.render.filepath = f"{args.out}_{name}.png"
    bpy.ops.render.render(write_still=True)
    print("wrote", scene.render.filepath)

if args.save_blend:
    bpy.ops.wm.save_as_mainfile(filepath=args.save_blend)
