"""paint.py - the lettering pressed into the clay: for each page a colour layer (RGBA) and a height map (dark = pressed in),
both at 2x screen size, written to <out>. render.py lays them on the glazed tops.    python tools/paint.py <out dir>"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gc_mark      # noqa: E402
import layout as L  # noqa: E402

S = 2
BOLD = os.path.join(HERE, "fonts", "BarlowSemiCondensed-SemiBold.ttf")
NAME = os.path.join(HERE, "fonts", "Montserrat-SemiBold.ttf")
INK = (52, 31, 18)              # iron stain rubbed into the pressed letters
SOFT = (74, 48, 30)


class Sheet:
    def __init__(self):
        self.mask = Image.new("L", (L.W * S, L.H * S), 0)       # where clay is pressed in
        self.col = Image.new("RGBA", (L.W * S, L.H * S), (0, 0, 0, 0))

    def text(self, xy, s, size, font=BOLD, colour=INK, track=1.5, anchor="m", bold=0):
        f = ImageFont.truetype(font, int(size * S))
        ws = [f.getlength(c) for c in s]
        tot = sum(ws) + track * S * (len(s) - 1)
        x = xy[0] * S - (tot / 2 if anchor == "m" else 0)
        box = f.getbbox("H")
        y = xy[1] * S - (box[1] + box[3]) / 2
        md, cd = ImageDraw.Draw(self.mask), ImageDraw.Draw(self.col)
        for c, w in zip(s, ws):
            md.text((x, y), c, font=f, fill=255, stroke_width=int(bold * S), stroke_fill=255)
            cd.text((x, y), c, font=f, fill=colour + (255,), stroke_width=int(bold * S), stroke_fill=colour + (255,))
            x += w + track * S
        return tot / S

    def stamp(self, xy, width, colour=INK):
        m = gc_mark.mask(width * S)
        at = (int(xy[0] * S - m.width / 2), int(xy[1] * S - m.height / 2))
        self.mask.paste(255, at, m)
        self.col.paste(colour + (255,), at, m)

    def line(self, pts, width=2.0, colour=SOFT):
        p = [(x * S, y * S) for x, y in pts]
        ImageDraw.Draw(self.mask).line(p, fill=255, width=int(width * S), joint="curve")
        ImageDraw.Draw(self.col).line(p, fill=colour + (200,), width=int(width * S), joint="curve")

    def save(self, out, name):
        # the height map: pressed letters have soft shoulders, and the glaze lifts a little round them
        inner = self.mask.filter(ImageFilter.GaussianBlur(1.1 * S))
        lip = self.mask.filter(ImageFilter.GaussianBlur(3.0 * S))
        h = Image.eval(inner, lambda v: 128 - int(v * .42))
        from PIL import ImageChops
        h = ImageChops.add(h, Image.eval(lip, lambda v: int(v * .10)))
        self.col.save(os.path.join(out, name + "_col.png"))
        h.save(os.path.join(out, name + "_height.png"))


def pedal():
    p = Sheet()
    p.text(L.NAME_AT, "GRAINZ", 52, NAME, track=9, bold=0.4)
    p.text(L.SUB_AT, "ALL OF IT MADE OF GRAINS", 17, colour=SOFT, track=1.6)
    for n, at in L.PLABELS.items():
        p.text(at, n.upper(), 24, track=2.4)
    p.text(L.FOOT_LABEL, "FREEZE", 20, track=5)
    p.stamp(L.MARK_AT, 104)
    p.text(L.REV_AT, "GC-231", 22, track=3)
    for sx in (-1, 1):                                   # two thrown rings either side of the name
        x = 292 + sx * 122
        p.line([(x, 66), (x + sx * 24, 66)], 2.4)
    # deck names
    for n, (at, _, _, kind) in L.controls("pedal").items():
        p.text(at, n.upper(), 23, track=1.6, bold=0.45)
    for x in (763, 923, 1083):
        p.line([(x, 34), (x, 588)], 2.2)
    return p


NOTES = [("CHORUS", "three voices of grains. Spread detunes them"),
         ("FLANGER", "grain pairs, the gap sweeps. Feedback bites"),
         ("VIBRATO", "each grain holds one pitch. Big size = steps"),
         ("PITCH", "Pitch and Scale here. Depth adds a mirror voice"),
         ("TREMOLO", "one grain a beat. Density = duty, Shape = wave"),
         ("RING", "Rate is the carrier. Spread: one per grain"),
         ("OVERDRIVE", "each grain driven. Spread makes it flutter"),
         ("REVERB", "Depth is the size of the room of grains")]


def more():
    p = Sheet()
    for n, (at, _, _, kind) in L.controls("more").items():
        p.text(at, n.upper(), 23, track=1.6, bold=0.45)
    x, y, w, h = L.NOTES
    p.text((x + w / 2, y + 44), "WHAT THE KNOBS DO IN EACH KIND", 27, NAME, track=2)
    p.line([(x + 40, y + 74), (x + w - 40, y + 74)], 2)
    for i, (k, t) in enumerate(NOTES):
        yy = y + 106 + i * 50
        p.text((x + 44, yy), k, 24, track=2, anchor="l", bold=0.4)
        p.text((x + 196, yy), t, 24, colour=INK, track=0.6, anchor="l")
    p.line([(x + 40, y + h - 84), (x + w - 40, y + h - 84)], 2)
    p.text((x + w / 2, y + h - 54), "SMALL SIZE, NO SCATTER = THE CLEAN EFFECT. BIG AND SCATTERED = IT FALLS APART.", 20, track=0.8)
    p.stamp((x + w / 2, y + h - 22), 70)
    return p


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    pedal().save(out, "pedal")
    more().save(out, "more")
