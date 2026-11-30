"""Loadline emblem: the mark as emerald metal plates, rendered in Blender (Cycles).

Art direction: Rami's two reference boards (emerald metal with precision bevels; emerald glass framed in
chrome) and Codex concepts built from them. Each L is a thick plate: wide 45-degree bevels of polished
silver rise from a thin chrome edge to a flat, brushed emerald face that glows faintly from within. The back L is a separate plate set behind the front one. The studio is
built for the bevels: a softbox straight above lights the top facets, strip lights at the sides light the
side facets, and the lower facets fall into shadow, so every facet reads.

python brand/emblem_geometry.py   (plate outlines -> brand/logo/emblem-geometry.json)
blender -b --factory-startup -P brand/logo3d.py -- --geometry <abs>/brand/logo/emblem-geometry.json
        --out <abs>/renders/emblem --views hero,angle,icon,light --res 2048x2048 --samples 256
"""
import argparse
import json
import math
import sys

import bmesh
import bpy
from mathutils import Quaternion, Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--geometry", required=True)
ap.add_argument("--out", required=True, help="output path prefix; _<view>.png is appended")
ap.add_argument("--views", default="hero")
ap.add_argument("--res", default="1600x1600")
ap.add_argument("--samples", type=int, default=128)
ap.add_argument("--glb", help="also export the emblem's three plates to this GLB file, for the website")
args = ap.parse_args(argv)


def lin(hex_color, alpha=1.0):
    h = hex_color.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4 for u in c) + (alpha,)


geometry = json.load(open(args.geometry))
points = [p for plate in geometry["plates"] for p in plate["outline"]]
xs, ys = [p[0] for p in points], [p[1] for p in points]
cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
SCALE = 4.0 / (max(ys) - min(ys))  # the mark is 4 units tall


def to_xz(x, y):
    return (x - cx) * SCALE, -(y - cy) * SCALE


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


# ---------------------------------------------------------------- materials
def new_material(name):
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
    except Exception:
        pass
    nt = mat.node_tree
    for node in list(nt.nodes):
        nt.nodes.remove(node)
    return mat, nt


def principled(name, base, metallic, roughness, spread=0.0, anisotropic=0.0, coat=0.0, coat_roughness=0.04,
               glow=0.0, glow_color=None, brush=None):
    mat, nt = new_material(name)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = lin(base)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Anisotropic"].default_value = anisotropic
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if glow:
        bsdf.inputs["Emission Color"].default_value = lin(glow_color or base)
        bsdf.inputs["Emission Strength"].default_value = glow
    if spread:
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 26.0
        noise.inputs["Detail"].default_value = 8.0
        if brush:  # brushed grain: fine across the grain, long along it (the "brush" UV map runs along each stroke)
            coords = nt.nodes.new("ShaderNodeUVMap")
            coords.uv_map = "brush"
            mapping = nt.nodes.new("ShaderNodeMapping")
            mapping.inputs["Scale"].default_value = (1.2, 160.0, 1.0)
            nt.links.new(coords.outputs["UV"], mapping.inputs["Vector"])
            nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
            noise.inputs["Scale"].default_value = 1.0
            tangent = nt.nodes.new("ShaderNodeTangent")
            tangent.direction_type = "UV_MAP"
            tangent.uv_map = "brush"
            nt.links.new(tangent.outputs["Tangent"], bsdf.inputs["Tangent"])
        vary = nt.nodes.new("ShaderNodeMapRange")
        vary.inputs["To Min"].default_value = max(0.02, roughness - spread)
        vary.inputs["To Max"].default_value = roughness + spread
        nt.links.new(noise.outputs["Fac"], vary.inputs["Value"])
        nt.links.new(vary.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = roughness
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


CHROME = principled("Polished chrome", "#E9EFED", 1.0, 0.05)
FACETS = principled("Polished silver bevel", "#CDD5D2", 1.0, 0.15, coat=0.3, coat_roughness=0.05)
BACK_FACETS = principled("Polished silver bevel, back plate", "#AEB8B4", 1.0, 0.17, coat=0.3, coat_roughness=0.05)


def face_material(name, base, glow):
    return principled(name, base, 1.0, 0.24, spread=0.12, anisotropic=0.8, coat=0.15, coat_roughness=0.1,
                      glow=glow, brush=True)


STEM_FACE = face_material("Emerald face, stem", "#12AD76", 0.12)
FOOT_FACE = face_material("Emerald face, foot", "#12AD76", 0.12)
BACK_STEM_FACE = face_material("Emerald face, back stem", "#0E9466", 0.08)
BACK_FOOT_FACE = face_material("Emerald face, back foot", "#0E9466", 0.08)
CHROME_I, FACET_I, FACE_I, FACE_B_I = range(4)


# ---------------------------------------------------------------- plates
def solid(name, outline, front_y, depth):
    bm = bmesh.new()
    n = len(outline)
    front_v = [bm.verts.new((px, front_y, pz)) for px, pz in outline]
    back_v = [bm.verts.new((px, front_y + depth, pz)) for px, pz in outline]
    bm.faces.new(front_v)
    bm.faces.new(back_v[::-1])
    for i in range(n):
        bm.faces.new((front_v[i], front_v[(i + 1) % n], back_v[(i + 1) % n], back_v[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    return bm


def front_face(bm):
    return max((f for f in bm.faces if f.normal.y < -0.99), key=lambda f: f.calc_area())


UP_THE_SLANT = Vector((math.sin(math.radians(15.5)), 0.0, math.cos(math.radians(15.5))))
ACROSS = Vector((1.0, 0.0, 0.0))


def plate(name, outline_2d, front_y, depth, bevel, materials, miter=None, grains=None):
    """Chrome sides and edge, then wide emerald bevels rising 45 degrees to a flat emerald face."""
    grains = grains or {}
    bm = solid(name, [to_xz(x, y) for x, y in outline_2d], front_y, depth)
    for f in bm.faces:
        f.material_index = CHROME_I
    face = front_face(bm)
    bmesh.ops.bevel(bm, geom=list(face.edges), offset=0.018, offset_type="OFFSET", segments=2, profile=0.5,
                    affect="EDGES", clamp_overlap=True)  # a rounded chrome lip that catches a hairline highlight
    bm.normal_update()
    face = front_face(bm)
    bmesh.ops.inset_region(bm, faces=[face], thickness=0.012, depth=0.0, use_even_offset=True)
    for f in bmesh.ops.inset_region(bm, faces=[face], thickness=bevel, depth=bevel, use_even_offset=True)["faces"]:
        f.material_index = FACET_I
    face.material_index = FACE_I
    if miter:  # split the face on the line from the outer corner to the inner corner, like a mitred frame
        a, b = (Vector((p[0], 0, p[1])) for p in miter)
        corner_a = min(face.verts, key=lambda v: (v.co.x - a.x) ** 2 + (v.co.z - a.z) ** 2).co.copy()
        corner_b = min(face.verts, key=lambda v: (v.co.x - b.x) ** 2 + (v.co.z - b.z) ** 2).co.copy()
        d = corner_b - corner_a
        normal = Vector((-d.z, 0.0, d.x)).normalized()
        bmesh.ops.bisect_plane(bm, geom=[face, *face.edges, *face.verts], plane_co=corner_a, plane_no=normal)
        for f in bm.faces:
            if f.material_index == FACE_I and (f.calc_center_median() - corner_a).dot(normal) < 0:
                f.material_index = FACE_B_I  # the foot side
    uv = bm.loops.layers.uv.new("brush")
    for f in bm.faces:
        along = grains.get(f.material_index, ACROSS)
        perpendicular = Vector((along.z, 0.0, -along.x))
        for loop in f.loops:
            loop[uv].uv = (loop.vert.co.dot(along), loop.vert.co.dot(perpendicular))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for mat in materials:
        me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    scene.collection.objects.link(obj)
    return obj


front_spec, back_stem, back_foot = geometry["plates"]
outer_corner, inner_corner = to_xz(*front_spec["outline"][0]), to_xz(*front_spec["outline"][3])
emblem = [
    plate(front_spec["name"], front_spec["outline"], 0.0, 0.34, 0.2, [CHROME, FACETS, STEM_FACE, FOOT_FACE],
          miter=(outer_corner, inner_corner), grains={FACE_I: UP_THE_SLANT, FACE_B_I: ACROSS}),
    plate(back_stem["name"], back_stem["outline"], 0.3, 0.3, 0.18, [CHROME, BACK_FACETS, BACK_STEM_FACE, BACK_STEM_FACE],
          grains={FACE_I: UP_THE_SLANT}),
    plate(back_foot["name"], back_foot["outline"], 0.3, 0.3, 0.18, [CHROME, BACK_FACETS, BACK_FOOT_FACE, BACK_FOOT_FACE]),
]


# ---------------------------------------------------------------- app-icon tile: obsidian glass with a chrome rim
def rounded_square(half, radius, steps=16):
    corners = [(half - radius, half - radius, 0), (-(half - radius), half - radius, 90),
               (-(half - radius), -(half - radius), 180), (half - radius, -(half - radius), 270)]
    outline = []
    for ccx, ccz, start in corners:
        for k in range(steps + 1):
            a = math.radians(start + 90 * k / steps)
            outline.append((ccx + radius * math.cos(a), ccz + radius * math.sin(a)))
    return outline


TILE_GLASS = principled("Obsidian glass", "#0E1F18", 0.0, 0.14, coat=1.0, coat_roughness=0.06)
bm = solid("Tile", rounded_square(3.45, 1.15), 0.6, 0.5)
for f in bm.faces:
    f.material_index = 0
face = front_face(bm)
for f in bmesh.ops.bevel(bm, geom=list(face.edges), offset=0.12, offset_type="OFFSET", segments=5, profile=0.5,
                         affect="EDGES", clamp_overlap=True)["faces"]:
    f.material_index = 0
bm.normal_update()
face = front_face(bm)
for f in bm.faces:
    f.material_index = 0 if f.normal.y > -0.99 else 1
me = bpy.data.meshes.new("Tile")
bm.to_mesh(me)
bm.free()
me.materials.append(CHROME)
me.materials.append(TILE_GLASS)
tile = bpy.data.objects.new("Tile", me)
scene.collection.objects.link(tile)


# ---------------------------------------------------------------- backdrops
def card(name, corners, material):
    me = bpy.data.meshes.new(name)
    me.from_pydata(corners, [], [(0, 1, 2, 3)])
    me.materials.append(material)
    obj = bpy.data.objects.new(name, me)
    scene.collection.objects.link(obj)
    return obj


dark, nt = new_material("Dark backdrop")  # near-black, an emerald glow behind the emblem, a faint diagonal sweep
tc = nt.nodes.new("ShaderNodeTexCoord")
dist = nt.nodes.new("ShaderNodeVectorMath")
dist.operation = "DISTANCE"
dist.inputs[1].default_value = (0.5, 0.5, 0.5)
glow_range = nt.nodes.new("ShaderNodeMapRange")
glow_range.inputs["From Max"].default_value = 0.26
glow_range.inputs["To Min"].default_value = 0.10
glow_range.inputs["To Max"].default_value = 0.0
glow_range.interpolation_type = "SMOOTHSTEP"
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
diag = nt.nodes.new("ShaderNodeMath")
diag.operation = "ADD"
band = nt.nodes.new("ShaderNodeMapRange")
band.inputs["From Min"].default_value = 1.05
band.inputs["From Max"].default_value = 1.25
band.interpolation_type = "SMOOTHSTEP"
band_back = nt.nodes.new("ShaderNodeMapRange")
band_back.inputs["From Min"].default_value = 1.25
band_back.inputs["From Max"].default_value = 1.6
band_back.inputs["To Min"].default_value = 1.0
band_back.inputs["To Max"].default_value = 0.0
sweep = nt.nodes.new("ShaderNodeMath")
sweep.operation = "MULTIPLY"
sweep_gain = nt.nodes.new("ShaderNodeMath")
sweep_gain.operation = "MULTIPLY"
sweep_gain.inputs[1].default_value = 0.09
total = nt.nodes.new("ShaderNodeMath")
total.operation = "ADD"
emit = nt.nodes.new("ShaderNodeEmission")
emit.inputs["Color"].default_value = lin("#18A874")
out = nt.nodes.new("ShaderNodeOutputMaterial")
L = nt.links.new
L(tc.outputs["Generated"], dist.inputs[0])
L(dist.outputs["Value"], glow_range.inputs["Value"])
L(tc.outputs["Generated"], sep.inputs[0])
L(sep.outputs["X"], diag.inputs[0])
L(sep.outputs["Z"], diag.inputs[1])
L(diag.outputs[0], band.inputs["Value"])
L(diag.outputs[0], band_back.inputs["Value"])
L(band.outputs["Result"], sweep.inputs[0])
L(band_back.outputs["Result"], sweep.inputs[1])
L(sweep.outputs[0], sweep_gain.inputs[0])
L(glow_range.outputs["Result"], total.inputs[0])
L(sweep_gain.outputs[0], total.inputs[1])
L(total.outputs[0], emit.inputs["Strength"])
L(emit.outputs["Emission"], out.inputs["Surface"])
B = 12.0
dark_backdrop = card("Dark backdrop", [(-B, 9, -B), (B, 9, -B), (B, 9, B), (-B, 9, B)], dark)

light_wall = principled("Studio white", "#F2F5F3", 0.0, 0.6)
light_backdrop = card("Light backdrop", [(-30, 1.6, -30), (30, 1.6, -30), (30, 1.6, 30), (-30, 1.6, 30)], light_wall)

face_card, nt = new_material("Face softbox")  # behind the camera, mirrored by the flat faces: bright top-left
tc = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
mix = nt.nodes.new("ShaderNodeMath")
mix.operation = "ADD"
ramp = nt.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.55, (0.0, 0.0, 0.0, 1.0)
ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 1.6, lin("#E3E9E6")
emit = nt.nodes.new("ShaderNodeEmission")
emit.inputs["Strength"].default_value = 3.0
out = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(tc.outputs["Generated"], sep.inputs[0])
inv = nt.nodes.new("ShaderNodeMath")
inv.operation = "SUBTRACT"
inv.inputs[0].default_value = 1.0
nt.links.new(sep.outputs["X"], inv.inputs[1])
nt.links.new(inv.outputs[0], mix.inputs[0])
nt.links.new(sep.outputs["Z"], mix.inputs[1])
mapper = nt.nodes.new("ShaderNodeMapRange")
mapper.inputs["From Max"].default_value = 2.0
nt.links.new(mix.outputs[0], mapper.inputs["Value"])
nt.links.new(mapper.outputs["Result"], ramp.inputs["Fac"])
ramp.color_ramp.elements[1].position = 1.0
ramp.color_ramp.elements[0].position = 0.45
nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
card("Face softbox", [(-40, -48, -20), (40, -48, -20), (40, -48, 20), (-40, -48, 20)], face_card)

world = bpy.data.worlds.new("World")
scene.world = world
try:
    world.use_nodes = True
except Exception:
    pass
background = world.node_tree.nodes["Background"]


# ---------------------------------------------------------------- lights, aimed so each bevel direction has its own
def area(name, loc, target, size, energy, color="#E3E9E6", tilt=0.0):
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size, data.size_y = size
    data.energy = energy
    data.color = lin(color)[:3]
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = Vector(loc)
    aim = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y")
    obj.rotation_euler = (aim @ Quaternion((0, 0, 1), math.radians(tilt))).to_euler()
    return obj


lights = {
    "top": area("Softbox above (top bevels)", (0, -0.5, 10), (0, -0.5, 0), (12, 5), 1150),
    "left": area("Strip left (left bevels)", (-10, -0.5, 0.5), (0, -0.5, 0.5), (2.5, 12), 800),
    "right": area("Strip right (right bevels)", (10, -0.5, -0.5), (0, -0.5, -0.5), (2.5, 12), 450),
    "key": area("Key", (-8, -9, 6), (0, 0, 0), (6, 6), 500),
    "rim_a": area("Rim, emerald", (-6, 7, 3), (0, 0, 0), (1.5, 9), 1500, "#18A874"),
    "rim_b": area("Rim, white", (6, 7, -2), (0, 0, 0), (1.5, 9), 450),
    "streak": area("Streak (the diagonal highlight)", (-5, -40, 3), (0, 0, 0), (0.9, 60), 800, tilt=38),
}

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
scene.cycles.sample_clamp_indirect = 8.0
scene.cycles.max_bounces = 10
scene.cycles.glossy_bounces = 6
w, h = (int(v) for v in args.res.split("x"))
scene.render.resolution_x, scene.render.resolution_y = w, h
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except Exception:
    pass

try:  # a soft bloom, and nothing else
    ng = bpy.data.node_groups.new("Emblem post", "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.inputs["Type"].default_value = "Bloom"
    glare.inputs["Threshold"].default_value = 1.3
    glare.inputs["Strength"].default_value = 0.3
    glare.inputs["Size"].default_value = 0.55
    gout = ng.nodes.new("NodeGroupOutput")
    ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
    ng.links.new(glare.outputs["Image"], gout.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
except Exception as error:
    print("compositor skipped:", error)

# ---------------------------------------------------------------- views
cam_data = bpy.data.cameras.new("Camera")
cam_data.sensor_width = 36
cam_data.clip_end = 1000
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

VIEWS = {
    # name: (camera, target, lens, f-stop, show tile, light studio)
    "hero": ((0.0, -34.0, 0.0), (0.0, 0.0, 0.0), 165, 11.0, False, False),
    "angle": ((-13.0, -25.0, -5.5), (0.2, 0.15, 0.0), 120, 6.3, False, False),
    "icon": ((0.0, -34.0, 0.0), (0.0, 0.0, 0.0), 125, 11.0, True, False),
    "light": ((0.0, -34.0, 0.0), (0.0, 0.0, 0.0), 165, 11.0, False, True),
}
if args.glb:  # the plates alone, with their materials; the page supplies its own lighting
    bpy.ops.object.select_all(action="DESELECT")
    for obj in emblem:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = emblem[0]
    bpy.ops.export_scene.gltf(filepath=args.glb, export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True, export_tangents=True)
    print("wrote", args.glb)

for name in [view for view in args.views.split(",") if view in VIEWS]:
    loc, target, lens, fstop, show_tile, studio_light = VIEWS[name]
    tile.hide_render = not show_tile
    dark_backdrop.hide_render = studio_light
    light_backdrop.hide_render = not studio_light
    background.inputs["Color"].default_value = lin("#C9CFCC") if studio_light else lin("#030505")
    background.inputs["Strength"].default_value = 0.9 if studio_light else 1.0
    lights["rim_a"].data.energy = 0 if studio_light else 1500
    lights["rim_b"].data.energy = 0 if studio_light else 450
    lights["key"].data.energy = 1400 if studio_light else 500
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam_data.lens = lens
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = (Vector(target) - Vector(loc)).length
    cam_data.dof.aperture_fstop = fstop
    scene.render.filepath = f"{args.out}_{name}.png"
    bpy.ops.render.render(write_still=True)
    print("wrote", scene.render.filepath)
