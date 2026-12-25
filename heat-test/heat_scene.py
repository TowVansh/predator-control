"""Fixed Blender scene used as a repeatable heat load. Args after --: GPU|CPU seconds [width height]"""
import bpy, sys, random

a = sys.argv[sys.argv.index("--") + 1:]
dev, secs = a[0], float(a[1])
w, h = (int(a[2]), int(a[3])) if len(a) > 3 else (1920, 1080)
random.seed(1)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)


def mat(name, **inputs):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    for k, v in inputs.items():
        b.inputs[k.replace("_", " ")].default_value = v
    return m


mats = [
    mat("glass", Base_Color=(.8, .95, 1, 1), Roughness=.05, Transmission_Weight=1.0),
    mat("metal", Base_Color=(.9, .6, .3, 1), Roughness=.2, Metallic=1.0),
    mat("skin", Base_Color=(.8, .4, .3, 1), Roughness=.5, Subsurface_Weight=1.0),
    mat("paint", Base_Color=(.1, .3, .8, 1), Roughness=.3, Coat_Weight=1.0),
]
bpy.ops.mesh.primitive_monkey_add()
src = bpy.context.object
s = src.modifiers.new("s", "SUBSURF")
s.levels = s.render_levels = 3
base = bpy.data.meshes.new_from_object(src.evaluated_get(bpy.context.evaluated_depsgraph_get()))
bpy.data.objects.remove(src, do_unlink=True)
kinds = []
for m in mats:  # one mesh per material, so the 600 copies share memory
    k = base.copy()
    k.materials.clear()
    k.materials.append(m)
    kinds.append(k)
for i in range(600):
    o = bpy.data.objects.new(f"m{i}", kinds[i % 4])
    bpy.context.collection.objects.link(o)
    o.location = (random.uniform(-9, 9), random.uniform(-4, 22), random.uniform(0, 7))
    o.rotation_euler = [random.uniform(0, 6.28) for _ in range(3)]
bpy.ops.mesh.primitive_plane_add(size=80)
bpy.context.object.data.materials.append(mats[3])
bpy.ops.object.light_add(type="AREA", location=(0, -4, 14))
bpy.context.object.data.energy, bpy.context.object.data.size = 3000, 8
bpy.ops.object.camera_add(location=(0, -16, 5), rotation=(1.45, 0, 0))
sc = bpy.context.scene
sc.camera = bpy.context.object
sc.render.engine = "CYCLES"
c = sc.cycles
c.samples, c.use_adaptive_sampling, c.use_denoising, c.time_limit, c.max_bounces = 1000000, False, False, secs, 12
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
if dev == "GPU":
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.get_devices()
    on = []
    for d in p.devices:
        d.use = d.type == "OPTIX"
        on += [d.name] * d.use
    if not on:
        sys.exit("NO_GPU")
    print("DEVICE", on, flush=True)
    c.device = "GPU"
else:
    c.device = "CPU"
bpy.ops.render.render(write_still=False)
print("SCENE_DONE", flush=True)
