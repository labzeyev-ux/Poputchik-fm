"""Obsidian-studio cutaway render of a real .glb/.gltf tank model.

  blender -b -P blender/studio_cutaway.py -- --glb tiger.glb --out out/renders/tiger --frames 240
  blender -b -P blender/studio_cutaway.py -- --glb tiger.glb --out out/renders/tiger_still --still 120 --samples 256

Builds: black world, mirror floor (#020306), three-point area lighting, the model scaled to --length metres and stood on
the floor, a live Boolean section whose cut faces are signal red and which sweeps open over the shot, and an orbiting camera.
Output: PNG frames <out>/0001.png ... (assemble with ffmpeg) or one still. Tested with Blender 4.0 (Cycles, CPU or GPU).
"""
import argparse, math, sys
from pathlib import Path

import bpy
from mathutils import Vector

ap = argparse.ArgumentParser()
ap.add_argument("--glb", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--frames", type=int, default=240)
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--still", type=int, help="render only this frame")
ap.add_argument("--length", type=float, default=8.0, help="model length in metres after scaling")
ap.add_argument("--cut", choices=["side", "front", "none"], default="side", help="side: slice along the hull; front: slice across it")
ap.add_argument("--cut-depth", type=float, default=0.5, help="how far the section reaches at the end, 0..1 of the model width (0.5 = centre line)")
ap.add_argument("--orbit", type=float, default=70.0, help="camera orbit in degrees over the shot")
ap.add_argument("--start-angle", type=float, default=-35.0)
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--res", default="1920x1080")
ap.add_argument("--engine", choices=["CYCLES", "EEVEE"], default="CYCLES")
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start, scene.frame_end, scene.render.fps = 1, a.frames, a.fps


def material(name, color, rough, metal=0.0, emit=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1); b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color" if "Emission Color" in b.inputs else "Emission"].default_value = (*color, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


# ── model: import, join bounds, scale to length, centre on the floor ───────────
bpy.ops.import_scene.gltf(filepath=str(Path(a.glb).resolve()))
meshes = [o for o in scene.objects if o.type == "MESH"]
if not meshes:
    sys.exit("no meshes in " + a.glb)
root = bpy.data.objects.new("MODEL", None); scene.collection.objects.link(root)
for o in scene.objects:
    if o.parent is None and o is not root:
        o.parent = root


def bounds():
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    return Vector(map(min, zip(*pts))), Vector(map(max, zip(*pts)))


lo, hi = bounds()
size = hi - lo
root.scale = (a.length / max(size.x, size.y),) * 3
lo, hi = bounds()
root.location -= Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
lo, hi = bounds()
size = hi - lo
along_x = size.x >= size.y                     # which horizontal axis the hull runs along
L, Wd, Ht = (size.x, size.y, size.z) if along_x else (size.y, size.x, size.z)

# ── live section: a cutter box slides in; faces it creates take the red material ─
if a.cut != "none":
    red = material("CUT_RED", (0.76, 0.05, 0.03), 0.45, emit=0.6)
    bpy.ops.mesh.primitive_cube_add(size=1)
    cutter = bpy.context.active_object; cutter.name = "CUTTER"
    cutter.data.materials.append(red)
    cutter.display_type = "BOUNDS"; cutter.hide_render = True
    big = max(L, Wd, Ht) * 3
    cutter.scale = (big, big, big)
    side_axis = 1 if (a.cut == "side") == along_x else 0      # axis the box travels along
    reach = (Wd if a.cut == "side" else L) * a.cut_depth
    half = (Wd if a.cut == "side" else L) / 2

    def place(frame, depth):
        loc = [0.0, 0.0, big / 2 - 0.5]
        loc[side_axis] = -(half + big / 2) + depth              # box face starts flush with the near side
        cutter.location = loc; cutter.keyframe_insert("location", frame=frame)

    place(1, 0.0); place(int(a.frames * 0.15), 0.0); place(int(a.frames * 0.7), reach); place(a.frames, reach)
    for fc in cutter.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = "BEZIER"
    for o in meshes:
        o.data.materials.append(red)
        mod = o.modifiers.new("SECTION", "BOOLEAN")
        mod.operation, mod.object, mod.solver = "DIFFERENCE", cutter, "EXACT"
        if hasattr(mod, "material_mode"):
            mod.material_mode = "TRANSFER"                     # Blender 4.x: cut faces take the cutter's material

# ── studio ─────────────────────────────────────────────────────────────────────
world = bpy.data.worlds.new("BLACK"); world.use_nodes = True; scene.world = world
world.node_tree.nodes["Background"].inputs[0].default_value = (0.0005, 0.0008, 0.0015, 1)
bpy.ops.mesh.primitive_plane_add(size=L * 40)
bpy.context.active_object.data.materials.append(material("OBSIDIAN_FLOOR", (0.002, 0.003, 0.006), 0.06))


def area(name, loc, power, size, color=(1, 1, 1)):
    d = bpy.data.lights.new(name, "AREA"); d.energy, d.size, d.color = power, size, color
    o = bpy.data.objects.new(name, d); scene.collection.objects.link(o); o.location = loc
    o.rotation_euler = (Vector((0, 0, Ht * 0.5)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


k = L * L * 22                                                  # light power scales with the model footprint
area("KEY", (-L * 0.9, -L * 1.1, L * 1.0), k, L * 0.9, (1.0, 0.96, 0.9))
area("FILL", (L * 1.2, -L * 0.6, L * 0.45), k * 0.25, L * 1.4, (0.8, 0.88, 1.0))
area("RIM", (L * 0.3, L * 1.3, L * 0.8), k * 1.3, L * 0.5, (0.75, 0.85, 1.0))

# ── camera on an orbit rig, always aimed at the hull ───────────────────────────
target = bpy.data.objects.new("TARGET", None); scene.collection.objects.link(target); target.location = (0, 0, Ht * 0.45)
rig = bpy.data.objects.new("ORBIT", None); scene.collection.objects.link(rig); rig.location = target.location
cam = bpy.data.objects.new("CAM", bpy.data.cameras.new("CAM")); scene.collection.objects.link(cam); scene.camera = cam
cam.data.lens = 50; cam.parent = rig; cam.location = (0, -L * 2.6, Ht * 0.6)
tr = cam.constraints.new("TRACK_TO"); tr.target, tr.track_axis, tr.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
rig.rotation_euler = (0, 0, math.radians(a.start_angle)); rig.keyframe_insert("rotation_euler", frame=1)
rig.rotation_euler = (0, 0, math.radians(a.start_angle + a.orbit)); rig.keyframe_insert("rotation_euler", frame=a.frames)
for fc in rig.animation_data.action.fcurves:
    for kp in fc.keyframe_points:
        kp.interpolation = "LINEAR"

# ── render ─────────────────────────────────────────────────────────────────────
w, h = map(int, a.res.lower().split("x"))
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
r.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "Filmic" if "Filmic" in [i.identifier for i in type(scene.view_settings).bl_rna.properties["view_transform"].enum_items] else "AgX"
if a.engine == "CYCLES":
    r.engine = "CYCLES"
    scene.cycles.samples = a.samples
    scene.cycles.use_denoising = True
else:
    r.engine = "BLENDER_EEVEE_NEXT" if bpy.app.version >= (4, 2, 0) else "BLENDER_EEVEE"
    if hasattr(scene.eevee, "use_ssr"):
        scene.eevee.use_ssr = True
out = Path(a.out).resolve(); out.parent.mkdir(parents=True, exist_ok=True)
if a.still:
    scene.frame_set(a.still); r.filepath = str(out) + ".png"
    job = dict(write_still=True)
else:
    r.filepath = str(out) + "/"
    job = dict(animation=True)
try:
    bpy.ops.render.render(**job)
except RuntimeError as e:
    if "Denoise" not in str(e):
        raise
    print("this Blender build has no denoiser: rendering without it (raise --samples for a clean image)")
    scene.cycles.use_denoising = False
    bpy.ops.render.render(**job)
print("RENDER DONE", r.filepath)
