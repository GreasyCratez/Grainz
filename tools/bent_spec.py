"""bent_spec.py - Grainz's BENT page: what goes on its board (drawn by tools/bent_board.py, the family's shared board;
this file only says what is on this plugin's board).

The board is the grain store's workings: the tape memory, the grain counters and the clock. The bends:
  SHUFFLE  grains are read from the wrong place    SOUR    each grain out of tune
  DRAG     the grain clock drags                   STUCK   the same grain again and again
  HOLES    grains go missing                       HOWL    the feedback runs away
  INVERT   grains flipped upside down              BEND    the toggle that switches all of it in
Pollen yellow solder mask, dark brown print, a bumblebee in the copper, REV GC-231.

Q-Links in COLUMNS; bent_board.py stays byte-identical to the family's master (layout registered at run time).
MIT, (c) 2026 GreasyCratez.
"""
from PIL import Image, ImageDraw

import bent_board as bb

bb.MASKS["pollen"] = dict(sub=(212, 170, 52), pour=(232, 192, 66), hi=(242, 208, 92), hi2=(112, 72, 30), hatch=(150, 106, 36),
                          panel=(62, 38, 20), line=(66, 40, 20), dim=(100, 70, 36), edge=(126, 100, 54), bevel=(250, 232, 168))

_mascot = bb.mascot_mask


def _mascot_mask(kind, x, y, s=1.0):
    if kind != "bumblebee":
        return _mascot(kind, x, y, s)
    m = Image.new("L", (bb.W * bb.K, bb.H * bb.K), 0)
    d = ImageDraw.Draw(m)
    at = lambda px, py: (bb.P(x + px * s), bb.P(y + py * s))  # noqa: E731
    oval = lambda cx, cy, rx, ry, fill=255: d.ellipse([at(cx - rx, cy - ry), at(cx + rx, cy + ry)], fill=fill)  # noqa: E731
    line = lambda pts, w, fill=255: d.line([at(*p) for p in pts], fill=fill, width=int(bb.P(w * s)), joint="curve")  # noqa: E731
    for cx, cy, rx, ry in ((50, 40, 34, 27), (96, 34, 30, 31)):      # two wings, hollow with a vein
        oval(cx, cy, rx, ry)
        oval(cx, cy, rx - 4, ry - 4, 0)
        line([(cx, cy + ry - 2), (cx - 8, cy - ry / 3)], 2.5)
    oval(86, 92, 52, 38)                                      # abdomen
    for sx in (86, 112):                                      # stripes
        line([(sx, 56), (sx + 8, 92), (sx, 128)], 9, 0)
    oval(34, 86, 27, 27)                                      # head
    oval(26, 80, 7, 8, 0)                                     # eye
    oval(25, 81, 3, 4)
    d.arc([at(20, 82), at(44, 104)], 40, 130, fill=0, width=int(bb.P(3 * s)))
    line([(30, 62), (16, 42), (6, 40)], 4)                    # feelers
    oval(6, 40, 5, 5)
    line([(44, 61), (42, 40), (32, 30)], 4)
    oval(32, 30, 5, 5)
    d.polygon([at(134, 84), at(158, 94), at(134, 102)], fill=255)          # the sting
    for lx in (62, 86, 110):                                  # legs
        line([(lx, 126), (lx - 4, 142), (lx - 14, 146)], 4.5)
    return m, [], []


bb.mascot_mask = _mascot_mask

# ---- the two-column layout -----------------------------------------------------------------------------------------
COL_X = (40, 962)                 # left / right column of panels
ROW_Y = (44, 186, 328, 470)       # the four panels of a column, top to bottom


def _slot_box(row, col):
    """row 0 = the left column (spec "top"), row 1 = the right column (spec "bottom"); col = place, top to bottom."""
    return COL_X[row], ROW_Y[col], bb.SLOT_W, bb.SLOT_H


def _qlink_rects():
    return ["%d %d %d %d" % (x - 6, ROW_Y[0] - 6, bb.SLOT_W + 12, ROW_Y[3] + bb.SLOT_H - ROW_Y[0] + 12) for x in COL_X]


_layout = bb.control_layout


def _control_layout(ctl, row, col):
    out = _layout(ctl, row, col)
    for wd in out:
        if wd["kind"] == "bseg":                                  # the shared board's 40 px segments: finger size
            wd.update(y=wd["y"] - 4, h=48)
    return out


bb.control_layout = _control_layout
bb.slot_box = _slot_box
bb.qlink_rects = _qlink_rects
bb.SLOT_X = list(COL_X)


def qlink_columns(spec):
    """The two Q-Link banks as columns, top to bottom (parameter names)."""
    return [[c["param"] for c in spec["top"]], [c["param"] for c in spec["bottom"]]]


LPAD = bb.SLOT_W + 14
RPAD = -14


def lpad(k):
    return (COL_X[0] + LPAD, ROW_Y[k] + bb.SLOT_H + 14)


def rpad(k):
    return (COL_X[1] + RPAD, ROW_Y[k] - 14)


# ---- the parts -----------------------------------------------------------------------------------------------------
def parts(d, lyr):
    _ = lyr
    d.rounded_rectangle([bb.P(486), bb.P(556), bb.P(954), bb.P(587)], radius=bb.P(10), fill=(62, 38, 20, 255))   # a dark plate under the white rev line
    for i, x in enumerate((468, 556, 644, 732)):                                    # the grain store
        bb.dip(d, x, 116, 8, 70, 40, ("RAM", "%d" % (i + 1)), socket=False, print_size=13)
    for xy, t in (((600, 162), "GRAIN STORE"), ((446, 74), "out of tune"), ((478, 512), "wrong place"), ((800, 512), "drags!"), ((862, 290), "holes")):
        bb.silk_text(d, xy, t, 17, fill=(66, 40, 20, 255), bold=True, anchor="mm")
    for k in range(46):                                                             # grains spilled along the board
        px = 448 + (k * 97) % 396
        py = 196 + (k * 53) % 40
        r = 2.0 + (k % 3) * .8
        d.ellipse([bb.P(px - r), bb.P(py - r), bb.P(px + r), bb.P(py + r)], fill=(96, 64, 30, 255))
    bb.dip(d, 478, 470, 8, 80, 34, ("COUNT",), socket=False, print_size=13)
    bb.dip(d, 800, 470, 8, 80, 34, ("CLOCK",), socket=False, print_size=13)
    bb.trimpot(d, 806, 260, 28, 65)
    bb.ceramic(d, 472, 300, 13, "1n")
    bb.glass_diode(d, 470, 380, (206, 110, 44), (30, 30, 30))
    bb.film_box(d, 788, 350, 50, 26, "HOWL")


SPEC = dict(
    mask="pollen",
    title="GRAINZ",
    rev="REV GC-231",
    mascot=("bumblebee", 556, 258, 1.05),
    seed=231,
    top=[
        dict(kind="knob", param="Shuffle", name="Shuffle", pad_dx=LPAD, to=(440, 470), path=[lpad(0), (384, lpad(0)[1]), (384, 450), (404, 470), (440, 470)]),
        dict(kind="knob", param="Sour", name="Sour", pad_dx=LPAD, to=(433, 116), path=[lpad(1), (366, lpad(1)[1]), (366, 132), (382, 116), (433, 116)]),
        dict(kind="knob", param="Drag", name="Drag", pad_dx=LPAD, to=(459, 300), path=[lpad(2), (366, lpad(2)[1]), (402, 300), (459, 300)]),
        dict(kind="knob", param="Stuck", name="Stuck", pad_dx=LPAD, to=(452, 380), path=[lpad(3), (366, lpad(3)[1]), (400, 380), (452, 380)]),
    ],
    bottom=[
        dict(kind="knob", param="Holes", name="Holes", pad_dx=RPAD, to=(806, 246), path=[rpad(0), (906, rpad(0)[1]), (906, 230), (890, 246), (806, 246)]),
        dict(kind="knob", param="Howl", name="Howl", pad_dx=RPAD, to=(838, 470), path=[rpad(1), (936, rpad(1)[1]), (936, 454), (920, 470), (838, 470)]),
        dict(kind="knob", param="Invert", name="Invert", pad_dx=RPAD, to=(813, 350), path=[rpad(2), (920, rpad(2)[1]), (890, 350), (813, 350)]),
        dict(kind="toggle", param="Bend", name="BEND"),
    ],
    traces=[
        [(504, 116), (522, 116)], [(592, 116), (610, 116)], [(680, 116), (698, 116)],
        [(518, 470), (760, 470)],
        [(486, 300), (540, 300), (560, 320)],
        [(792, 260), (760, 260), (730, 290)],
        [(762, 350), (720, 350)],
    ],
    vias=[(560, 320), (730, 290)],
    parts=parts,
    tape=[],
    wires=[((524, 486), (620, 540), (720, 420), (788, 366), (150, 60, 40))],
    leads=[],
    glue=[],
    kapton=[],
    sticker=(706, 50, 5),
    notes=[],
    arrows=[],
    skulls=[(650, 514, 11)],
    stars=[(560, 52), (930, 560)],
    tag=(744, 512),
    legend=(574, 566),
)

PRODUCT = "Grainz"
TABS = ["PEDAL", "MORE", "BENT"]
ACTIVE = 2
DEMO = {"Shuffle": (0.35, "35 %"), "Sour": (0.5, "50 %"), "Drag": (0.15, "15 %"), "Stuck": (0.0, "0 %"),
        "Holes": (0.6, "60 %"), "Howl": (0.45, "45 %"), "Invert": (0.2, "20 %"), "Bend": (1, "")}
