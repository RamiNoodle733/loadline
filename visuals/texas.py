"""Texas in 3D, built in Blender from the real state outline (US Census, via us-atlas).

    blender -b --factory-startup -P visuals/texas.py -- --outline <abs>/visuals/texas_outline.json \
        --weather <abs>/briefs/2026-12-01.json --glb <abs>/site/img/3d/texas.glb --still <abs>/visuals/renders/texas.png

The model: Texas as an obsidian slab with brushed-silver edges and a glowing emerald border, the four
cities Loadline reads weather for (Dallas, Houston, San Antonio, Austin) as markers, and violet arcs
between them for ERCOT's grid. The GLB carries the slab, border, arcs and one empty per city; the
website adds the forecast pillars itself from each day's data. The still adds the pillars for the
weather in --weather (a brief's JSON), sized and colored by each city's forecast high.
"""
import argparse
import json
import math
import sys

import bmesh
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--outline", required=True)
ap.add_argument("--weather", help="a brief's JSON; its facts give each city's forecast high for the still")
ap.add_argument("--glb")
ap.add_argument("--still")
ap.add_argument("--res", default="2000x1250")
ap.add_argument("--samples", type=int, default=160)
args = ap.parse_args(argv)

CITIES = {"Dallas": (32.8998, -97.0403), "Houston": (29.9844, -95.3414),
          "San Antonio": (29.5337, -98.4698), "Austin": (30.1945, -97.6699)}
LINKS = [("Dallas", "Houston"), ("Dallas", "Austin"), ("Austin", "San Antonio"), ("Austin", "Houston"),
         ("San Antonio", "Houston")]
LON0, LAT0, SCALE = -99.9, 31.2, 1.6
DEPTH = 0.55


def project(lon, lat):
    return ((lon - LON0) * math.cos(math.radians(LAT0)) * SCALE, (lat - LAT0) * SCALE)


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
OBSIDIAN = material("Obsidian glass top", "#121B18", 0.0, 0.28, coat=0.9)
SILVER = material("Brushed silver edge", "#C9D2CF", 1.0, 0.28)
EMERALD = material("Emerald border", "#18A874", 0.0, 0.4, emission="#18A874", strength=6.0)
VIOLET = material("ERCOT grid arc", "#9085E9", 0.0, 0.4, emission="#9085E9", strength=2.2)
RING = material("City ring", "#E3E9E6", 1.0, 0.2, emission="#E3E9E6", strength=1.5)


def link(obj):
    scene.collection.objects.link(obj)
    return obj


# ---------- the slab: the real outline, solidified, edges beveled in silver ----------
outline = json.load(open(args.outline))["rings"][0]


def simplify(pts, tolerance):
    """Ramer-Douglas-Peucker: drop points that sit within `tolerance` of the line between their neighbors."""
    if len(pts) < 3:
        return pts
    (ax, ay), (bx, by) = pts[0], pts[-1]
    length = math.hypot(bx - ax, by - ay) or 1e-9
    far, index = 0.0, 0
    for i, (px, py) in enumerate(pts[1:-1], start=1):
        d = abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / length
        if d > far:
            far, index = d, i
    if far <= tolerance:
        return [pts[0], pts[-1]]
    return simplify(pts[:index + 1], tolerance)[:-1] + simplify(pts[index:], tolerance)


if outline[0] == outline[-1]:
    outline = outline[:-1]
mid = len(outline) // 2  # a closed ring is simplified as two open halves
outline = simplify(outline[:mid + 1], 0.03)[:-1] + simplify(outline[mid:] + outline[:1], 0.03)[:-1]
print('outline points after simplifying:', len(outline))
points = [project(lon, lat) for lon, lat in outline]
if points[0] == points[-1]:
    points = points[:-1]
mesh = bpy.data.meshes.new("Texas")
bm = bmesh.new()
verts = [bm.verts.new((x, y, 0.0)) for x, y in points]
bm.faces.new(verts)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
if bm.faces[0].normal.z < 0:
    bm.faces[0].normal_flip()
bm.to_mesh(mesh)
bm.free()
mesh.materials.append(OBSIDIAN)
mesh.materials.append(SILVER)
slab = link(bpy.data.objects.new("Texas", mesh))
solid = slab.modifiers.new("thickness", "SOLIDIFY")
solid.thickness, solid.offset, solid.use_rim, solid.material_offset_rim = DEPTH, -1.0, True, 1
bevel = slab.modifiers.new("edge", "BEVEL")
bevel.width, bevel.segments, bevel.limit_method, bevel.angle_limit = 0.06, 2, "ANGLE", math.radians(40)

# ---------- the border, glowing just above the top ----------
def tube(name, coords, radius, mat):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth, curve.bevel_resolution = radius, 1
    spline = curve.splines.new("POLY")
    spline.points.add(len(coords) - 1)
    for p, (x, y, z) in zip(spline.points, coords):
        p.co = (x, y, z, 1.0)
    obj = link(bpy.data.objects.new(name, curve))
    obj.data.materials.append(mat)
    return obj


border = tube("Border", [(x, y, 0.025) for x, y in points + points[:1]], 0.035, EMERALD)

# ---------- ERCOT's grid between the cities, and a marker at each city ----------
positions = {name: project(lon, lat) for name, (lat, lon) in CITIES.items()}
arcs = []
for a, b in LINKS:
    (ax, ay), (bx, by) = positions[a], positions[b]
    span = math.dist((ax, ay), (bx, by))
    coords = []
    for i in range(41):
        t = i / 40
        coords.append((ax + (bx - ax) * t, ay + (by - ay) * t, 0.06 + math.sin(math.pi * t) * span * 0.16))
    arcs.append(tube(f"Grid {a} to {b}", coords, 0.022, VIOLET))

markers = []
for name, (x, y) in positions.items():
    bpy.ops.mesh.primitive_torus_add(major_radius=0.34, minor_radius=0.035, location=(x, y, 0.03))
    ring = bpy.context.active_object
    ring.name = f"Ring {name}"
    ring.data.materials.append(RING)
    markers.append(ring)
    empty = link(bpy.data.objects.new(f"City {name}", None))
    empty.location = (x, y, 0.0)
    markers.append(empty)

# Curves become meshes so every viewer shows the same thing.
for obj in [border, *arcs]:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.convert(target="MESH")

if args.glb:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in [slab, border, *arcs, *markers]:
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=args.glb, export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True)
    print("wrote", args.glb)

if not args.still:
    sys.exit(0)

# ---------- the still: forecast pillars, a studio, a camera ----------
weather = {}
if args.weather:
    facts = json.load(open(args.weather, encoding="utf-8"))["facts"]["weather_forecast"]["cities"]
    weather = {name: values["high_f"] for name, values in facts.items()}


def heat(high_f):
    """Emerald for a mild day, amber for a hot one."""
    t = min(1.0, max(0.0, (high_f - 62) / 36))
    e, a = lin("#18A874"), lin("#F0A53A")
    return [e[i] + (a[i] - e[i]) * t for i in range(3)] + [1.0]


for name, (x, y) in positions.items():
    high = weather.get(name, 75)
    height = max(0.6, (high - 40) * 0.12)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=height, location=(x, y, height / 2), vertices=48)
    pillar = bpy.context.active_object
    glow = bpy.data.materials.new(f"Pillar {name}")
    glow.use_nodes = True
    bsdf = glow.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = heat(high)
    bsdf.inputs["Emission Color"].default_value = heat(high)
    bsdf.inputs["Emission Strength"].default_value = 2.0
    bsdf.inputs["Roughness"].default_value = 0.3
    pillar.data.materials.append(glow)

floor = bpy.data.meshes.new("Floor")
bm = bmesh.new()
for v in [(-60, -60, -DEPTH), (60, -60, -DEPTH), (60, 60, -DEPTH), (-60, 60, -DEPTH)]:
    bm.verts.new(v)
bm.faces.new(bm.verts)
bm.to_mesh(floor)
bm.free()
floor.materials.append(material("Floor", "#070A09", 0.0, 0.85))
link(bpy.data.objects.new("Floor", floor))

world = bpy.data.worlds.new("World")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = lin("#030505")
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
scene.world = world


def area(name, loc, size, energy, color="#E3E9E6"):
    data = bpy.data.lights.new(name, "AREA")
    data.size, data.energy, data.color = size, energy, lin(color)[:3]
    obj = link(bpy.data.objects.new(name, data))
    obj.location = Vector(loc)
    obj.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


area("Key", (-10, -14, 18), 10, 2600)
area("Softbox above", (0, 2, 22), 30, 1400)
area("Fill", (16, -4, 9), 8, 900)
area("Rim, emerald", (4, 22, 6), 6, 1800, "#18A874")

cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = 38
cam = link(bpy.data.objects.new("Camera", cam_data))
cam.location = (6.5, -20.5, 17.5)
cam.rotation_euler = (Vector((-0.4, -0.6, 0.0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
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
    glare.inputs["Strength"].default_value = 0.45
    out = ng.nodes.new("NodeGroupOutput")
    ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
    ng.links.new(glare.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
except Exception as error:
    print("compositor skipped:", error)
scene.render.filepath = args.still
bpy.ops.render.render(write_still=True)
print("wrote", args.still)
