"""render.py (inside Blender) - the Grainz box, its dish of raked grain, the deck tile and the desk.

    blender -b --python-exit-code 3 -P tools/render.py -- <art dir> <out dir> --page pedal|more [--draft] [--lit]

World unit = 100 screen px. Orthographic camera tilted layout.TILT: a point at height z stands z*sin(tilt)*100 px higher
on the screen, so every part is placed from its screen position (layout.py). Renders at 2x.
MIT, (c) 2026 GreasyCratez.
"""
import math
import os
import random
import sys

import bpy
import bmesh
from mathutils import Vector, noise

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import layout as L  # noqa: E402

A = sys.argv[sys.argv.index("--") + 1:]
ART, OUT = A[0], A[1]
PAGE = A[A.index("--page") + 1]
DRAFT, LIT = "--draft" in A, "--lit" in A
T = math.radians(L.TILT)
ST, CT = math.sin(T), math.cos(T)
random.seed(231)


def W(px, py, z=0.0):
    """World point that appears at screen pixel (px, py) at height z."""
    return Vector(((px - 640) / 100.0, ((314 - py) / 100.0 - z * ST) / CT, z))


def lin(c):
    return tuple((v / 255.0) / 12.92 if v / 255.0 <= 0.04045 else ((v / 255.0 + 0.055) / 1.055) ** 2.4 for v in c[:3])


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 24 if DRAFT else 160
sc.cycles.use_denoising = True
prefs = bpy.context.preferences.addons["cycles"].preferences
for backend in ("OPTIX", "CUDA", "HIP", "METAL"):
    try:
        prefs.compute_device_type = backend
        prefs.refresh_devices()
        if any(d.type == backend for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == backend
            sc.cycles.device = "GPU"
            break
    except (TypeError, RuntimeError):
        continue
k = 1 if DRAFT else 2
sc.render.resolution_x, sc.render.resolution_y = L.W * k, L.H * k
sc.render.image_settings.color_mode = "RGB"
sc.view_settings.view_transform = "Standard"
sc.view_settings.look = "None"

sc.world = bpy.data.worlds.new("w")
sc.world.use_nodes = True
bg = sc.world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.75, 0.74, 0.76, 1)
bg.inputs[1].default_value = 0.38

cam = bpy.data.cameras.new("c")
cam.type = "ORTHO"
cam.ortho_scale = L.W / 100.0
co = bpy.data.objects.new("c", cam)
co.location = (0, -20 * ST, 20 * CT)
co.rotation_euler = (T, 0, 0)
sc.collection.objects.link(co)
sc.camera = co


def sun(rx, ry, strength, angle, col):
    d = bpy.data.lights.new("s", "SUN")
    d.energy, d.angle, d.color = strength, math.radians(angle), col
    o = bpy.data.objects.new("s", d)
    o.rotation_euler = (math.radians(rx), math.radians(ry), 0)
    sc.collection.objects.link(o)


sun(-38, -42, 2.35, 18, (1.0, 0.94, 0.84))          # low-ish from the top left: it draws the rake rings
sun(20, 55, 0.45, 40, (0.82, 0.88, 1.0))


def area(loc, energy, size, col=(1, 1, 1)):
    d = bpy.data.lights.new("a", "AREA")
    d.energy, d.size, d.color = energy, size, col
    o = bpy.data.objects.new("a", d)
    o.location = loc
    o.rotation_euler = Vector((-loc[0], -loc[1], -loc[2])).to_track_quat("-Z", "Y").to_euler()
    sc.collection.objects.link(o)


area((-6, 4.5, 5), 90, 2.2, (1.0, 0.96, 0.9))


# ---- materials ------------------------------------------------------------------------------------------------------
def principled(name, color, rough=0.4, metal=0.0, coat=0.0, coat_rough=0.08, spec=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*lin(color), 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Coat Roughness"].default_value = coat_rough
    p.inputs["Specular IOR Level"].default_value = spec
    return m


def glaze(name, light, dark, fleck, rough=0.3, coat=0.5, art=None, top_z=0.0, foot=None, fleck_scale=24.0, lumpy=0.045):
    """A thrown, glazed clay: two tones clouding into each other, dark iron specks, a few pale ones, a slightly uneven skin.
    art = name of the pressed lettering (paint.py); foot = z under which the clay is unglazed."""
    m = principled(name, light, rough, coat=coat, coat_rough=0.12)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    N = nt.nodes.new
    geo = N("ShaderNodeNewGeometry")

    def noise_node(scale, detail=4.0, rough_=0.6):
        n = N("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough_
        nt.links.new(geo.outputs["Position"], n.inputs["Vector"])
        return n.outputs["Fac"]

    def ramp(src, stops):
        r = N("ShaderNodeValToRGB")
        e = r.color_ramp.elements
        e[0].position, e[0].color = stops[0][0], (*stops[0][1], 1)
        e[1].position, e[1].color = stops[-1][0], (*stops[-1][1], 1)
        for pos, col in stops[1:-1]:
            e.new(pos).color = (*col, 1)
        nt.links.new(src, r.inputs["Fac"])
        return r.outputs["Color"]

    def mix(a, b, fac):
        x = N("ShaderNodeMix")
        x.data_type = "RGBA"
        if isinstance(fac, float):
            x.inputs["Factor"].default_value = fac
        else:
            nt.links.new(fac, x.inputs["Factor"])
        for sock, v in ((x.inputs["A"], a), (x.inputs["B"], b)):
            if isinstance(v, tuple):
                sock.default_value = (*v, 1)
            else:
                nt.links.new(v, sock)
        return x.outputs["Result"]

    col = ramp(noise_node(0.75, 5.0, 0.62), [(0.36, lin(dark)), (0.66, lin(light))])
    # glaze runs: finer mottling
    col = mix(col, lin(dark), ramp(noise_node(3.4, 3.0), [(0.52, (0, 0, 0)), (0.74, (0.4, 0.4, 0.4))]))

    def specks(scale, thresh, colour, amount):
        nonlocal col
        v = N("ShaderNodeTexVoronoi")
        v.inputs["Scale"].default_value = scale
        nt.links.new(geo.outputs["Position"], v.inputs["Vector"])
        sep = N("ShaderNodeSeparateColor")
        nt.links.new(v.outputs["Color"], sep.inputs["Color"])
        near = ramp(v.outputs["Distance"], [(0.16, (1, 1, 1)), (0.34, (0, 0, 0))])
        pick = ramp(sep.outputs["Red"], [(thresh, (0, 0, 0)), (thresh + .03, (amount,) * 3)])
        mul = N("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        nt.links.new(near, mul.inputs[0])
        nt.links.new(pick, mul.inputs[1])
        col = mix(col, lin(colour), mul.outputs[0])

    # where the glaze runs thin over the rounded edges the iron body breaks through, rust brown
    sepn0 = N("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sepn0.inputs[0])
    wob0 = N("ShaderNodeMath")
    wob0.operation = "MULTIPLY_ADD"
    nt.links.new(noise_node(6.0), wob0.inputs[0])
    wob0.inputs[1].default_value = 0.55
    nt.links.new(sepn0.outputs["Z"], wob0.inputs[2])
    col = mix(col, lin((118, 68, 36)), ramp(wob0.outputs[0], [(0.45, (0, 0, 0)), (0.86, (.85, .85, .85)), (1.08, (.85, .85, .85)), (1.2, (0, 0, 0))]))

    specks(fleck_scale, 0.80, fleck, 0.85)
    specks(fleck_scale * 2.3, 0.72, fleck, 0.6)
    specks(fleck_scale * 1.4, 0.88, (235, 222, 196), 0.7)
    bump_in = None
    nrm = None
    if art:
        tex = N("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(os.path.join(ART, art + "_col.png"))
        tex.extension = "CLIP"
        htex = N("ShaderNodeTexImage")
        htex.image = bpy.data.images.load(os.path.join(ART, art + "_height.png"))
        htex.image.colorspace_settings.name = "Non-Color"
        htex.extension = "EXTEND"
        mp = N("ShaderNodeMapping")
        # screen position of a point on the top face -> texture coordinates of the flat page
        mp.vector_type = "POINT"
        mp.inputs["Scale"].default_value = (100.0 / L.W, 100.0 * CT / L.H, 0)
        mp.inputs["Location"].default_value = (0.5, 1 - (314 - 100 * top_z * ST) / L.H, 0)
        nt.links.new(geo.outputs["Position"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], tex.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], htex.inputs["Vector"])
        sepn = N("ShaderNodeSeparateXYZ")
        nt.links.new(geo.outputs["Normal"], sepn.inputs[0])
        top = ramp(sepn.outputs["Z"], [(0.72, (0, 0, 0)), (0.9, (1, 1, 1))])
        mul = N("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        nt.links.new(tex.outputs["Alpha"], mul.inputs[0])
        nt.links.new(top, mul.inputs[1])
        col = mix(col, tex.outputs["Color"], mul.outputs[0])
        bp = N("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 1.0
        bp.inputs["Distance"].default_value = 0.06
        nt.links.new(htex.outputs["Color"], bp.inputs["Height"])
        nrm = bp.outputs["Normal"]
    bump = N("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 1.0
    bump.inputs["Distance"].default_value = lumpy
    nt.links.new(noise_node(1.6, 2.0, 0.5), bump.inputs["Height"])
    if nrm:
        nt.links.new(nrm, bump.inputs["Normal"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    if foot is not None:
        sepz = N("ShaderNodeSeparateXYZ")
        nt.links.new(geo.outputs["Position"], sepz.inputs[0])
        wob = N("ShaderNodeMath")
        wob.operation = "MULTIPLY_ADD"
        nt.links.new(noise_node(4.0), wob.inputs[0])
        wob.inputs[1].default_value = -0.16
        nt.links.new(sepz.outputs["Z"], wob.inputs[2])
        band = N("ShaderNodeMapRange")
        band.inputs["From Min"].default_value = foot - .08
        band.inputs["From Max"].default_value = foot - .06
        nt.links.new(wob.outputs[0], band.inputs["Value"])
        col = mix(lin((146, 104, 74)), col, band.outputs["Result"])
        for name_, rawv in (("Coat Weight", 0.0), ("Roughness", 0.85)):
            x = N("ShaderNodeMapRange")
            nt.links.new(band.outputs["Result"], x.inputs["Value"])
            x.inputs["To Min"].default_value = rawv
            x.inputs["To Max"].default_value = p.inputs[name_].default_value
            nt.links.new(x.outputs["Result"], p.inputs[name_])
    nt.links.new(col, p.inputs["Base Color"])
    return m


def link(name, bm_or_mesh, mats, smooth=True):
    if isinstance(bm_or_mesh, bmesh.types.BMesh):
        me = bpy.data.meshes.new(name)
        bm_or_mesh.to_mesh(me)
        bm_or_mesh.free()
    else:
        me = bm_or_mesh
    for m in mats if isinstance(mats, list) else [mats]:
        me.materials.append(m)
    if smooth:
        for f in me.polygons:
            f.use_smooth = True
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    return o


def loft(name, rings, mat, cap_top=True, cap_bottom=False, smooth=True, sharp=False):
    """rings: lists of Vectors, equal length, joined into a tube."""
    bm = bmesh.new()
    vr = [[bm.verts.new(p) for p in r] for r in rings]
    n = len(vr[0])
    for a, b in zip(vr, vr[1:]):
        for i in range(n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    if cap_top:
        bm.faces.new(vr[-1])
    if cap_bottom:
        bm.faces.new(list(reversed(vr[0])))
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = link(name, bm, mat, smooth)
    if smooth and not sharp:
        pass
    return o


def rrect(cx, cy, w, h, r, z, wob=0.0, seed=0, n=40):
    """A rounded rectangle outline in world units (counter-clockwise), hand-thrown: wob = wander of the edge."""
    pts = []
    for (sx, sy, a0) in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        ccx, ccy = cx + sx * (w / 2 - r), cy + sy * (h / 2 - r)
        for i in range(n):
            a = math.radians(a0 + 90 * i / n)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
        # the straight side up to the next corner
        a = math.radians(a0 + 90)
        x0, y0 = ccx + r * math.cos(a), ccy + r * math.sin(a)
        nx, ny = {(1, 1): (cx - (w / 2 - r), cy + h / 2), (-1, 1): (cx - w / 2, cy - (h / 2 - r)),
                  (-1, -1): (cx + (w / 2 - r), cy - h / 2), (1, -1): (cx + w / 2, cy + (h / 2 - r))}[(sx, sy)]
        for i in range(n):
            t = i / n
            pts.append((x0 + (nx - x0) * t, y0 + (ny - y0) * t))
    out = []
    for x, y in pts:
        d = Vector((x - cx, y - cy, 0))
        s = noise.noise(Vector((x * 1.3 + seed, y * 1.3, seed * .7))) * wob
        u = d.normalized()
        out.append(Vector((x + u.x * s, y + u.y * s, z)))
    return out


def slab(name, rect, height, radius, edge, mat, wob=0.0, seed=1):
    """A slab whose top face covers the screen rectangle rect."""
    x, y, w, h = rect
    c = W(x + w / 2, y + h / 2, height)
    ww, hh = w / 100.0, h / 100.0 / CT
    rings = [rrect(c.x, c.y, ww - .03, hh - .03, radius, 0.0, wob, seed)]
    rings.append(rrect(c.x, c.y, ww + .015, hh + .015, radius, 0.05, wob, seed))
    rings.append(rrect(c.x, c.y, ww + .02, hh + .02, radius, height - edge, wob, seed))
    for i in range(1, 9):
        a = math.pi / 2 * i / 8
        ins = edge * (1 - math.cos(a))
        rings.append(rrect(c.x, c.y, ww + .02 - 2 * ins, hh + .02 - 2 * ins, max(.03, radius - ins), height - edge + edge * math.sin(a), wob, seed))
    return loft(name, rings, mat, cap_top=True, cap_bottom=True)


def lathe(name, cx, cy, profile, mat, n=96, wob=0.0, seed=3, cap_top=True):
    """profile: [(radius, z)] from bottom to top, about the world point (cx, cy)."""
    rings = []
    for r, z in profile:
        ring = []
        for i in range(n):
            a = 2 * math.pi * i / n
            s = 1 + noise.noise(Vector((math.cos(a) * 1.4 + seed, math.sin(a) * 1.4, z * 2))) * wob
            ring.append(Vector((cx + r * s * math.cos(a), cy + r * s * math.sin(a), z)))
        rings.append(ring)
    return loft(name, rings, mat, cap_top=cap_top)


# ---- the desk -------------------------------------------------------------------------------------------------------
def desk():
    m = principled("wood", (120, 84, 55), 0.6, coat=0.1, coat_rough=0.34)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    co_ = nt.nodes.new("ShaderNodeNewGeometry")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / 18.0, 1 / 10.0, 1)
    mp.inputs["Location"].default_value = (0.5, 0.5, 0)
    nt.links.new(co_.outputs["Position"], mp.inputs["Vector"])
    al = nt.nodes.new("ShaderNodeTexImage")
    al.image = bpy.data.images.load(os.path.join(ART, "desk_albedo.png"))
    nt.links.new(mp.outputs["Vector"], al.inputs["Vector"])
    nt.links.new(al.outputs["Color"], p.inputs["Base Color"])
    ht = nt.nodes.new("ShaderNodeTexImage")
    ht.image = bpy.data.images.load(os.path.join(ART, "desk_height.png"))
    ht.image.colorspace_settings.name = "Non-Color"
    nt.links.new(mp.outputs["Vector"], ht.inputs["Vector"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.22
    bp.inputs["Distance"].default_value = 0.012
    nt.links.new(ht.outputs["Color"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], p.inputs["Normal"])
    bm = bmesh.new()
    v = [bm.verts.new((x, y, -0.001)) for x, y in ((-9, -5), (9, -5), (9, 5), (-9, 5))]
    bm.faces.new(v)
    link("desk", bm, m, False)


# ---- knobs, keys, windows -------------------------------------------------------------------------------------------
def knob(x, y, d, base_z, mat, seed):
    """A hand-thrown ceramic knob whose flat top is at screen (x, y)."""
    r = d / 200.0
    h = 0.30 if d >= 72 else 0.27
    c = W(x, y, base_z + h)
    prof = [(r * .98, base_z), (r * 1.04, base_z + .03), (r * 1.01, base_z + .07), (r * .93, base_z + .09),
            (r * .90, base_z + h * .55), (r * .88, base_z + h * .75), (r * .83, base_z + h * .91),
            (r * .74, base_z + h * .985), (r * .60, base_z + h), (r * .30, base_z + h + .004)]
    lathe("knob", c.x, c.y, prof, mat, wob=0.018, seed=seed)


def key(x, y, base_z, mat):
    w, h = L.KEY
    c = W(x, y, base_z + .15)
    ww, hh = w / 100.0, h / 100.0 / CT
    well = principled("well", (40, 30, 24), 0.7)
    loft("well", [rrect(c.x, c.y, ww + .09, hh + .09, .12, base_z + .002), rrect(c.x, c.y, ww + .09, hh + .09, .12, base_z + .012)], well)
    rings = [rrect(c.x, c.y, ww, hh, .10, base_z)]
    for i in range(0, 7):
        a = math.pi / 2 * i / 6
        ins = .045 * (1 - math.cos(a))
        rings.append(rrect(c.x, c.y, ww - 2 * ins, hh - 2 * ins, .10 - ins, base_z + .105 + .045 * math.sin(a)))
    loft("key", rings, mat)


def window(x, y, base_z, frame, dark):
    w, h = L.WIN
    c = W(x, y, base_z + .02)
    ww, hh = w / 100.0, h / 100.0 / CT
    loft("rim", [rrect(c.x, c.y, ww + .10, hh + .10, .13, base_z), rrect(c.x, c.y, ww + .09, hh + .09, .125, base_z + .016),
                 rrect(c.x, c.y, ww + .05, hh + .05, .11, base_z + .026)], frame, cap_top=False)
    loft("glass", [rrect(c.x, c.y, ww + .05, hh + .05, .11, base_z + .018), rrect(c.x, c.y, ww + .04, hh + .04, .105, base_z + .022)], dark, smooth=False)


def footswitch(x, y, d, base_z):
    steel = principled("steel", (196, 196, 194), 0.28, metal=1.0)
    brushed = principled("brushed", (170, 170, 168), 0.42, metal=1.0)
    c = W(x, y, base_z + .34)
    r = d / 200.0
    lathe("washer", c.x, c.y, [(r * 1.08, base_z), (r * 1.08, base_z + .045), (r * 1.0, base_z + .06)], brushed, n=64)
    lathe_hex = [[Vector((c.x + r * .86 * math.cos(math.radians(60 * i + 8)), c.y + r * .86 * math.sin(math.radians(60 * i + 8)), z)) for i in range(6)] for z in (base_z + .05, base_z + .15)]
    loft("nut", lathe_hex, steel, smooth=False)
    lathe("bush", c.x, c.y, [(r * .58, base_z + .14), (r * .58, base_z + .20), (r * .50, base_z + .22)], brushed, n=64)
    lathe("cap", c.x, c.y, [(r * .44, base_z + .2), (r * .46, base_z + .27), (r * .41, base_z + .315), (r * .28, base_z + .34), (r * .1, base_z + .35)], steel, n=64)


def lamp(x, y, base_z, on):
    steel = principled("bez", (180, 180, 178), 0.3, metal=1.0)
    c = W(x, y, base_z + .1)
    lathe("bezel", c.x, c.y, [(.135, base_z), (.135, base_z + .045), (.105, base_z + .06)], steel, n=48)
    m = principled("jewel", (196, 226, 240) if on else (86, 106, 112), 0.08, coat=0.6)
    if on:
        p = m.node_tree.nodes["Principled BSDF"]
        p.inputs["Emission Color"].default_value = (*lin((150, 215, 255)), 1)
        p.inputs["Emission Strength"].default_value = 2.6
    lathe("jewel", c.x, c.y, [(.095, base_z + .05), (.09, base_z + .085), (.07, base_z + .115), (.04, base_z + .13), (.01, base_z + .137)], m, n=48)


# ---- the dish of grain ----------------------------------------------------------------------------------------------
def dish(base_z):
    cx, cy, ro, rs = L.DISH
    floor = base_z + .03
    surf = base_z + .095
    c = W(cx, cy, surf)
    R, Rs = ro / 100.0, rs / 100.0
    # two rakes: each has drawn rings about its own centre
    c1 = Vector((c.x - .34, c.y + .22))
    c2 = Vector((c.x + .58, c.y - .52))
    SP = 0.155

    def height(x, y):
        d1 = math.hypot(x - c1.x, y - c1.y)
        d2 = math.hypot(x - c2.x, y - c2.y)
        d = d2 if d2 < .86 else d1
        t = min(1.0, max(0.0, (d - .17) / .08))                       # a smooth eye in the middle
        # a tine's furrow: narrow dark groove, broad rounded ridge
        f = (d / SP) % 1.0
        ridge = (math.sin(math.pi * f) ** .7) - .55
        edge = min(1.0, max(0.0, abs(d2 - .86) / .05))                # where one rake's rings cut across the other's
        bank = .016 * max(0.0, (math.hypot(x - c.x, y - c.y) - (Rs - .16)) / .16)
        return surf + ridge * .068 * t * edge + bank + noise.noise(Vector((x * 7, y * 7, 0))) * .004

    sand = principled("sand", (212, 186, 142), 0.92, spec=0.25)
    rings, n = [], 420
    nr = 190
    for j in range(nr + 1):
        r = Rs * (1 - j / nr) + .004
        ring = []
        for i in range(n):
            a = 2 * math.pi * i / n
            x, y = c.x + r * math.cos(a), c.y + r * math.sin(a)
            ring.append(Vector((x, y, height(x, y))))
        rings.append(ring)
    loft("sandbed", rings, sand)
    # the grains themselves, one mesh per colour
    tints = [((236, 219, 184), .46), ((206, 174, 124), .24), ((166, 128, 86), .14), ((247, 240, 224), .11), ((92, 70, 50), .05)]
    t = (1 + 5 ** .5) / 2
    ico = [Vector(v).normalized() for v in ((-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1))]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    total = 5000 if DRAFT else 34000
    for col, share in tints:
        verts, fs = [], []
        for _ in range(int(total * share)):
            r = (Rs - .012) * math.sqrt(random.random())
            a = random.random() * 2 * math.pi
            x, y = c.x + r * math.cos(a), c.y + r * math.sin(a)
            s = random.uniform(.0062, .0115) * (1.9 if random.random() < .012 else 1)
            z = height(x, y) + s * .35
            sx, sy, sz = s * random.uniform(.8, 1.35), s * random.uniform(.8, 1.35), s * random.uniform(.55, .9)
            base = len(verts)
            rot = random.random() * 6.28
            cr, sr = math.cos(rot), math.sin(rot)
            for v in ico:
                px, py = v.x * sx, v.y * sy
                verts.append((x + px * cr - py * sr, y + px * sr + py * cr, z + v.z * sz))
            fs.extend([(base + i, base + j_, base + k_) for i, j_, k_ in faces])
        me = bpy.data.meshes.new("grains")
        me.from_pydata(verts, [], fs)
        link("grains", me, principled("g", col, 0.6, coat=0.15, spec=0.4), False)
    # the rakes: a wooden grip, a steel head, four fine tines resting in the furrows
    wood = principled("handle", (104, 52, 26), 0.42, coat=0.35)
    peg = principled("peg", (212, 160, 92), 0.4, coat=0.3)
    steel = principled("rsteel", (188, 188, 184), 0.3, metal=1.0)

    def rod(p, q, r, mat, n=16):
        d = (q - p).normalized()
        u = d.orthogonal().normalized()
        v = d.cross(u)
        loft("rod", [[p + (u * math.cos(2 * math.pi * i / n) + v * math.sin(2 * math.pi * i / n)) * r for i in range(n)],
                     [q + (u * math.cos(2 * math.pi * i / n) + v * math.sin(2 * math.pi * i / n)) * r for i in range(n)]], mat, cap_top=True, cap_bottom=True, sharp=True)

    def rake(centre, ang, radius, length, tines):
        a = math.radians(ang)
        out = Vector((math.cos(a), math.sin(a), 0))
        mid = Vector((centre.x, centre.y, surf + .15)) + out * radius
        tang = Vector((math.sin(a), -math.cos(a), 0))
        head_half = SP * (tines - 1) / 2 + .10
        # a wooden head bar with pale tines, a bamboo-coloured stick
        rod(mid - out * head_half, mid + out * head_half, .068, wood)
        for s_ in (-1, 1):
            rod(mid + out * (s_ * head_half), mid + out * (s_ * (head_half + .035)), .078, steel)
        for i in range(tines):
            at = mid + out * (SP * (i - (tines - 1) / 2))
            foot = at - tang * .175 + Vector((0, 0, -.115))
            rod(at - tang * .02, foot, .036, peg, 12)
            lathe("toe", foot.x, foot.y, [(.039, foot.z - .012), (.036, foot.z + .01), (.019, foot.z + .03)], peg, n=16)
        grip = mid + tang * length + Vector((0, 0, .17))
        rod(mid, grip, .046, peg)
        rod(mid + (grip - mid) * .52, grip, .07, wood)
        rod(grip, grip + tang * .05 + Vector((0, 0, .008)), .08, steel)

    rake(c1, 196, .74, .72, 4)
    rake(c2, 112, .52, .62, 3)
    # a smooth river stone in the eye of each set of rings
    stone = glaze("stone", (96, 92, 88), (44, 42, 42), (190, 184, 170), rough=0.3, coat=0.4, fleck_scale=60, lumpy=0.01)
    for centre, rr, seed_ in ((c1, .125, 21), (c2, .10, 33)):
        lathe("stone", centre.x, centre.y, [(rr * .55, surf - .02), (rr, surf + .012), (rr * .98, surf + .045), (rr * .8, surf + .082),
                                            (rr * .5, surf + .104), (rr * .15, surf + .112)], stone, n=48, wob=0.16, seed=seed_)
    # the shallow glass dish round it all, on a glazed foot
    glass = bpy.data.materials.new("glass")
    glass.use_nodes = True
    nt = glass.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*lin((214, 240, 236)), 1)
    p.inputs["Transmission Weight"].default_value = 1.0
    p.inputs["Roughness"].default_value = 0.03
    p.inputs["IOR"].default_value = 1.48
    out = nt.nodes["Material Output"]
    mixn = nt.nodes.new("ShaderNodeMixShader")
    lp = nt.nodes.new("ShaderNodeLightPath")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (.93, .97, .96, 1)
    nt.links.new(lp.outputs["Is Shadow Ray"], mixn.inputs["Fac"])
    nt.links.new(p.outputs["BSDF"], mixn.inputs[1])
    nt.links.new(tr.outputs["BSDF"], mixn.inputs[2])
    nt.links.new(mixn.outputs["Shader"], out.inputs["Surface"])
    top = base_z + .24
    prof = [(Rs + .004, floor), (R - .02, floor), (R, floor + .04), (R + .004, top - .045), (R - .012, top - .008), (R - .04, top),
            (R - .068, top - .01), (R - .08, top - .045), (Rs + .016, surf + .02), (Rs + .004, floor)]
    lathe("dishglass", c.x, c.y, prof, glass, n=160, cap_top=False)


# ---- the two pages ---------------------------------------------------------------------------------------------------
SAND_GLAZE = dict(light=(206, 178, 136), dark=(166, 132, 92), fleck=(70, 42, 26))
desk()
if PAGE == "pedal":
    z = L.H_BOX
    slab("box", L.BOX, z, 0.48, 0.17, glaze("boxglaze", art="pedal", top_z=z, foot=0.15, rough=0.32, coat=0.45, **SAND_GLAZE), wob=0.026, seed=4)
    dish(z)
    kmat = glaze("tenmoku", (104, 62, 36), (46, 26, 17), (190, 150, 100), rough=0.2, coat=0.6, fleck_scale=38, lumpy=0.012)
    for i, (x, y) in enumerate(L.PKNOBS.values()):
        knob(x, y, L.PKNOB_D, z, kmat, 10 + i)
    footswitch(L.FOOT[0], L.FOOT[1], L.FOOT[2], z)
    lamp(L.LAMP[0], L.LAMP[1], z, LIT)
    # two bare steel jacks on the far edge
    st = principled("jack", (190, 190, 188), 0.3, metal=1.0)
    for px in (176, 408):
        cpt = W(px, L.BOX[1] + 2, .3)
        for y0, y1, r in ((-.05, .07, .11), (.07, .15, .085)):
            rings = [[Vector((cpt.x + r * math.cos(2 * math.pi * i / 32), cpt.y + yy, .3 + r * math.sin(2 * math.pi * i / 32))) for i in range(32)] for yy in (y0, y1)]
            loft("jack", rings, st, cap_top=True, cap_bottom=True, smooth=False)
    deck_rect = L.DECK
else:
    deck_rect = L.MORE_DECK

dz = L.H_DECK
deckglaze = glaze("deckglaze", art=PAGE, top_z=dz, rough=0.36, coat=0.38, fleck_scale=27, lumpy=0.02, **SAND_GLAZE)
slab("deck", deck_rect, dz, 0.28, 0.09, deckglaze, wob=0.012, seed=9)
if PAGE == "more":
    slab("notes", L.NOTES, dz, 0.28, 0.09, deckglaze, wob=0.012, seed=15)
kmat2 = glaze("tenmoku2", (104, 62, 36), (46, 26, 17), (190, 150, 100), rough=0.22, coat=0.55, fleck_scale=40, lumpy=0.01)
frame = glaze("rimglaze", (120, 78, 48), (70, 44, 28), (40, 24, 16), rough=0.22, coat=0.6, fleck_scale=50, lumpy=0.006)
dark = principled("screen", (30, 22, 18), 0.22, spec=0.2)
keyoff = principled("keyoff", (168, 168, 166), 0.34, metal=1.0)
keyon = principled("keyon", (170, 214, 232), 0.28, metal=0.2, coat=0.4)
if LIT:
    p = keyon.node_tree.nodes["Principled BSDF"]
    p.inputs["Emission Color"].default_value = (*lin((168, 222, 250)), 1)
    p.inputs["Emission Strength"].default_value = 0.55
for i, (n, (name_at, at, win, kind)) in enumerate(L.controls(PAGE).items()):
    if kind == "knob":
        knob(at[0], at[1], L.DKNOB_D, dz, kmat2, 30 + i)
        window(win[0], win[1], dz, frame, dark)
    else:
        key(at[0], at[1] + 10, dz, keyon if LIT else keyoff)

sc.render.filepath = os.path.join(OUT, "%s_%s.png" % (PAGE, "lit" if LIT else "base"))
bpy.ops.render.render(write_still=True)
print("GRAINZ RENDER OK")
