#!/usr/bin/env python3
"""Grainz skin: writes the Plugin Skins folder (TUI.json, Q-Links.json, every PNG) plus screen previews.

  PEDAL  the clay box with its dish of raked grain, and the deck: four Q-Link columns
  MORE   Engage, Sync, Division, Reverse / Pitch, Scale, Width, and what the knobs do in each kind
  BENT   the circuit-bent board (tools/bent_board.py + tools/bent_spec.py)

The clay, glass, sand, knobs and keys are rendered once by tools/bake.py (Blender) into tools/chassis/; this file only
composes them, so a build needs no Blender. Positions: tools/layout.py.
Usage: make_skin.py <build/params.json> <out skins dir> [--preview <dir>]
MIT, (c) 2026 GreasyCratez.
"""
import argparse
import json
import math
import os
import shutil
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.environ.get("MPC_SDK") or os.path.join(HERE, "..", "..", ".."), "tools"))
from gen_ui import (Obj, obj, dump_json, entry, component_definition, action, button_data, knob_filmstrip_data,  # noqa: E402
                    knob_overlay_data, overlay_component)
import bent_board  # noqa: E402
import bent_spec   # noqa: E402
import layout as L  # noqa: E402

FONT = os.path.join(HERE, "fonts", "BarlowSemiCondensed-SemiBold.ttf")
CH = os.path.join(HERE, "chassis")
VALUE = (248, 234, 202)          # cream on the dark glazed windows
BGC = "ff3a281c"
ON_OFF = {"Freeze": ("HELD", "HOLD"), "Engage": ("ON", "BYPASS"), "Sync": ("SYNCED", "FREE")}
PAGES = ("pedal", "more")

PARAMS, P, DEF = [], {}, {}


def load(path):
    d = json.load(open(path, encoding="utf-8"))
    for i, p in enumerate(d["params"]):
        PARAMS.append(p)
        P[p["name"]] = i
        DEF[p["name"]] = (p["default"], p["display"])


def H(name):
    return "Parameter %d" % P[name]


def base(page, lit=False):
    return Image.open(os.path.join(CH, "%s_%s.png" % (page, "lit" if lit else "base"))).convert("RGB")


# ---- parts -----------------------------------------------------------------------------------------------------------
def pointer_strip(d, frames=127):
    """A line of cream slip inlaid in the knob's glaze, turning; foreshortened like the knob top."""
    S = 4
    r = d / 2.0
    ct = math.cos(math.radians(L.TILT))
    out = Image.new("RGBA", (d, d * frames))
    for i in range(frames):
        a = math.radians(-135 + 270 * i / (frames - 1))
        dx, dy = math.sin(a), -math.cos(a) * ct
        at = lambda k: ((r + dx * r * k) * S, (r + dy * r * k) * S)  # noqa: E731
        im = Image.new("RGBA", (d * S, d * S), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        w = max(4.5, d * 0.085) * S
        for off, col in (((1.2 * S, 1.6 * S), (20, 10, 5, 170)), ((0, 0), (244, 228, 192, 255))):
            p0, p1 = at(0.20), at(0.74)
            p0, p1 = (p0[0] + off[0], p0[1] + off[1]), (p1[0] + off[0], p1[1] + off[1])
            dr.line([p0, p1], fill=col, width=int(w))
            for x, y in (p0, p1):
                dr.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=col)
        out.paste(im.resize((d, d), Image.LANCZOS), (0, d * i))
    return out


def key_box(at):
    cx, cy = at[0], at[1] + 10
    w = L.KEY[0] + 16
    top = at[1] - L.KNOB_DY + 5                          # from under the row's top: the name is part of the touch box
    return [cx - w // 2, top, w, cy + L.KEY[1] // 2 + 8 - top]


def key_picture(page, at, word, lit):
    x, y, w, h = key_box(at)
    im = base(page, lit).crop((x, y, x + w, y + h)).convert("RGB")
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 26)
    tx, ty = w / 2, at[1] + 10 - y + (2 if lit else 0)
    d.text((tx, ty + 1), word, font=f, fill=(236, 240, 242), anchor="mm")
    d.text((tx, ty), word, font=f, fill=(22, 30, 36), anchor="mm")
    return im


def lamp_box():
    x, y = L.LAMP
    return [x - 22, y - 22, 44, 44]


def lamp_strip():
    x, y, w, h = lamp_box()
    off, on = base("pedal").crop((x, y, x + w, y + h)), base("pedal", True).crop((x, y, x + w, y + h))
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse([10, 10, w - 10, h - 10], fill=(40, 90, 130))
    on = ImageChops.screen(on, glow.filter(ImageFilter.GaussianBlur(6)))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse([3, 3, w - 3, h - 3], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(2))
    out = Image.new("RGBA", (w, h * 2))
    for i, f in enumerate((off, on)):
        f = f.convert("RGBA")
        f.putalpha(mask)
        out.paste(f, (0, h * i))
    return out


# ---- TUI --------------------------------------------------------------------------------------------------------------
def label(height=25.0):
    return obj(("version", 1), ("textStyle", obj(("version", 1),
               ("font", obj(("version", 1), ("name", "Titillium Web"), ("style", "SemiBold"), ("height", height))),
               ("colour", "ff%02x%02x%02x" % VALUE), ("justification", "horizontallyCentred verticallyCentred"), ("case", "Original"))),
               ("type", "Value"), ("handleName", "Data"))


def focus(w, h):
    return entry("focus", "Focus", obj(("version", 1), ("backgroundColour", "18ffffff"), ("outlineColour", "ffffffff"),
                                       ("backgroundInset", 2.0), ("outlineThickness", 1.0)), "0 0 %d %d" % (w, h), "No", "Show", "WhenFocussed")


ACTS = [action("Mouse Down", "Q-Link", "Data", ""), action("Double Click", "Show Overlay", "Data", "knob overlay"),
        action("Enter Pressed", "Show Overlay", "Data", "knob overlay")]
R = "%d %d %d %d"


def widgets(page):
    """Every live part of a page: dicts with kind knob / key / foot / lamp."""
    out = []
    if page == "pedal":
        for n, (x, y) in L.PKNOBS.items():
            d = L.PKNOB_D
            out.append(dict(kind="knob", param=n, id="face " + n, cell=[x - d // 2, y - d // 2, d, d], knob=[0, 0, d, d], value=None, d=d))
        fx, fy, fd = L.FOOT
        out.append(dict(kind="foot", param="Freeze", id="footswitch", box=[fx - 36, fy - 34, 72, 68]))
        out.append(dict(kind="lamp", param="Freeze", id="freeze lamp", box=lamp_box()))
    for n, (name_at, at, win, kind) in L.controls(page).items():
        if kind == "key":
            out.append(dict(kind="key", param=n, id=page + " " + n, box=key_box(at), at=at))
        else:
            d = L.DKNOB_D
            x0, y0 = at[0] - 70, at[1] - L.KNOB_DY + 5
            cell = [x0, y0, 140, win[1] + 20 - y0]
            out.append(dict(kind="knob", param=n, id=page + " " + n, cell=cell, knob=[70 - d // 2, at[1] - d // 2 - y0, d, d],
                            value=[70 - L.WIN[0] // 2, win[1] - 16 - y0, L.WIN[0], 32], d=d))
    return out


def qcolumns(page):
    return L.DECK_COLS if page == "pedal" else L.MORE_LAYOUT


def qrects(page):
    if page == "pedal":
        return ["%d 20 154 578" % (x - 77) for x in L.COLS]
    # each frame ends under its column's last control
    return ["%d 20 154 %d" % (x - 77, len(col) * L.ROW_PITCH + 2) for x, col in zip(L.MORE_COLS, L.MORE_LAYOUT)]


def kids(ws, defs, page):
    out = []
    order = {"lamp": 0, "knob": 1, "key": 2, "foot": 3}
    for w in sorted(ws, key=lambda v: order[v["kind"]]):
        remap = [("Data", H(w["param"]))]
        data = obj(("version", 1), ("handleName", "Data"))
        if w["kind"] == "knob":
            cw, ch = w["cell"][2:]
            name = "cell %d %d" % (cw, ch)
            if name not in defs:
                k = [focus(cw, ch), entry("knob", "Knob", knob_filmstrip_data("ptr_%d.png" % w["d"], 127), R % tuple(w["knob"]), "No", "Show", "Always")]
                if w["value"]:
                    k.append(entry("value", "Label", label(), R % tuple(w["value"]), "No", "Show", "Always"))
                defs[name] = component_definition(ACTS, k, "00000000")
            out.append(entry(w["id"], name, data, R % tuple(w["cell"]), "Yes", "Hide", "Always", remap=remap))
        elif w["kind"] == "key":
            stem = "key_%s" % w["param"].lower()
            out.append(entry(w["id"], "Button", button_data(stem + "_on.png", stem + "_off.png", 1, 1), R % tuple(w["box"]), "No", "Hide", "Always", remap=remap))
        elif w["kind"] == "foot":
            out.append(entry(w["id"], "Button", button_data("clear.png", "clear.png", 1, 1), R % tuple(w["box"]), "No", "Hide", "Always", remap=remap))
        else:
            out.append(entry(w["id"], "Image", obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"), ("image", "lamp.png"), ("numFrames", 2),
                             ("handleName", "Data")), R % tuple(w["box"]), "No", "Hide", "Always", remap=remap))
    return out


def build_tui():
    defs, tabs = {}, []

    def tab(name, i, children, bg, q):
        return obj(("version", 1), ("tabName", name), ("fnKeyIndex", i), ("fnKeySubIndex", 0),
                   ("componentDefinition", component_definition([], children, BGC, bg_image=bg)), ("qlinkBoundsData", q))
    names = []
    for i, page in enumerate(PAGES):
        ws = widgets(page)
        names += [w["id"] for w in ws]
        tabs.append(tab(page.upper(), i, kids(ws, defs, page), "bg_%s.png" % page, qrects(page)))
    bdefs, bchildren, brects = bent_board.tui_page(bent_spec.SPEC, H)
    defs.update(bdefs)
    tabs.append(tab("BENT", 2, bchildren, "bg_bent.png", brects))
    defs["knob overlay"] = overlay_component("KnobOverlay", knob_overlay_data(False), BGC)
    if len(names) != len(set(names)):
        sys.exit("make_skin: a control name is used twice")
    repl = []
    for p in PARAMS:
        if p.get("kind") == "choice":
            repl.append(obj(("key", H(p["name"])), ("value", list(p["choices"]))))
        elif p.get("kind") in ("bool", "toggle") or p["name"] in ON_OFF:
            repl.append(obj(("key", H(p["name"])), ("value", ["Off", "On"])))
    pd = obj(("version", 1),
             ("componentDefinitions", obj(("version", 2), ("importFiles", []),
                                          ("localComponentDefinitions", [obj(("key", k), ("value", v)) for k, v in defs.items()]))),
             ("replacementStrings", repl), ("info", obj(("version", 1), ("type", "CompleteDescription"))), ("tabs", tabs))
    return obj(("pageData", pd))


def build_qlinks():
    def qmap(cols):
        m = {}
        for c, params in enumerate(cols):
            for r, p in enumerate(params):
                m[13 + c - 4 * r] = P[p]
        return Obj(("Q-Link %d" % q, m.get(q, -1)) for q in range(1, 17))

    entries = [obj(("Tab", i + 1), ("SubTab", 1), ("Bank Direction", "Column"), ("Q-Links", qmap(c)))
               for i, c in enumerate((L.DECK_COLS, L.MORE_LAYOUT, bent_spec.qlink_columns(bent_spec.SPEC)))]
    return obj(("version", 4), ("info", obj(("version", 1), ("type", "CompleteDescription"))),
               ("Screen Mode Q-Links", obj(("version", 4), ("map", entries))), ("Program Mode Q-Links", qmap(L.DECK_COLS)))


# ---- preview ----------------------------------------------------------------------------------------------------------
def preview(page, assets, state, rects=False):
    """state: {param: (normalised, text)} over the defaults."""
    val = lambda n: state.get(n, DEF[n])  # noqa: E731
    im = assets["bg_%s.png" % page].convert("RGBA")
    f = ImageFont.truetype(FONT, 25)
    for w in widgets(page):
        v, text = val(w["param"])
        if w["kind"] == "knob":
            x, y = w["cell"][:2]
            d = w["d"]
            i = int(round(v * 126))
            im.alpha_composite(assets["ptr_%d.png" % d].crop((0, i * d, d, (i + 1) * d)), (x + w["knob"][0], y + w["knob"][1]))
            if w["value"]:
                a, b, c, e = w["value"]
                ImageDraw.Draw(im).text((x + a + c / 2, y + b + e / 2), text, font=f, fill=VALUE + (255,), anchor="mm")
        elif w["kind"] == "key":
            im.alpha_composite(assets["key_%s_%s.png" % (w["param"].lower(), "on" if v >= .5 else "off")].convert("RGBA"), tuple(w["box"][:2]))
        elif w["kind"] == "lamp":
            x, y, cw, ch = w["box"]
            i = 1 if v >= .5 else 0
            im.alpha_composite(assets["lamp.png"].crop((0, i * ch, cw, (i + 1) * ch)), (x, y))
    if rects:
        for q in qrects(page):
            x, y, w_, h = map(int, q.split())
            ImageDraw.Draw(im).rounded_rectangle([x, y, x + w_, y + h], radius=10, outline=(255, 120, 26, 255), width=3)
    return im


DEMO = {"Kind A": (0.0, "Chorus"), "Kind B": (1.0, "Reverb"), "Morph": (0.3, "30 %"), "Mix": (0.5, "50 %"),
        "Depth": (0.62, "62 %"), "Rate": (0.35, "0.74 Hz"), "Size": (0.56, "64 ms"), "Density": (0.5, "x 2.0"),
        "Spread": (0.4, "40 %"), "Scatter": (0.22, "22 %"), "Shape": (0.5, "Round"), "Feedback": (0.3, "30 %"),
        "Tone": (0.5, "Flat"), "Bass Keep": (0.35, "120 Hz"), "Output": (0.667, "0.0 dB")}
DEMO2 = dict(DEMO, **{"Kind A": (0.4286, "Pitch"), "Kind B": (0.714, "Overdrive"), "Freeze": (1.0, "On"), "Sync": (1.0, "On"),
                      "Engage": (1.0, "On")})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("params")
    ap.add_argument("out")
    ap.add_argument("--preview")
    a = ap.parse_args()
    load(a.params)
    if os.path.isdir(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)
    assets = {}

    def save(name, im):
        assets[name] = im
        im.save(os.path.join(a.out, name), optimize=True)

    save("clear.png", Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    for page in PAGES:
        save("bg_%s.png" % page, base(page))
        for w in widgets(page):
            if w["kind"] == "key":
                on, off = ON_OFF[w["param"]]
                stem = "key_%s" % w["param"].lower()
                save(stem + "_on.png", key_picture(page, w["at"], on, True))
                save(stem + "_off.png", key_picture(page, w["at"], off, False))
    save("ptr_%d.png" % L.PKNOB_D, pointer_strip(L.PKNOB_D))
    save("ptr_%d.png" % L.DKNOB_D, pointer_strip(L.DKNOB_D))
    save("lamp.png", lamp_strip())
    save("bg_bent.png", bent_board.render_page(bent_spec.SPEC))
    for n, im in bent_board.make_assets(bent_spec.SPEC).items():
        save(n, im)
    for name, data in (("TUI.json", build_tui()), ("Q-Links.json", build_qlinks())):
        with open(os.path.join(a.out, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(dump_json(data) + "\n")

    if a.preview:
        if os.path.isdir(a.preview):
            shutil.rmtree(a.preview)
        os.makedirs(a.preview)
        shots = [("PEDAL (clean)", preview("pedal", assets, DEMO)), ("PEDAL (Q-Links)", preview("pedal", assets, DEMO, True)),
                 ("PEDAL (frozen)", preview("pedal", assets, DEMO2)), ("MORE", preview("more", assets, DEMO2)),
                 ("MORE (Q-Links)", preview("more", assets, DEMO2, True)),
                 ("BENT", bent_board.page_with_widgets(assets["bg_bent.png"], bent_spec.SPEC, assets, bent_spec.DEMO))]
        for name, im in shots:
            im.convert("RGB").save(os.path.join(a.preview, "Grainz - %s.png" % name))
    total = sum(os.path.getsize(os.path.join(a.out, n)) for n in os.listdir(a.out))
    print("make_skin: %d files, %.1f KB" % (len(os.listdir(a.out)), total / 1024))


if __name__ == "__main__":
    main()
