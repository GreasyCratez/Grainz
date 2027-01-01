"""layout.py - every position of the touch pages, in screen pixels (1280 x 628). Shared by paint.py, render.py (Blender)
and make_skin.py. No imports. The camera is orthographic and tilted TILT degrees, so a part whose TOP is at screen (x, y)
is simply placed under that pixel: nothing has to be measured after the render."""
W, H = 1280, 628
TILT = 14.0
H_BOX, H_DECK = 0.55, 0.28          # thickness in scene units (1 unit = 100 px)

# ---- PEDAL page: the clay box on the left --------------------------------------------------------------------------
BOX = (24, 16, 536, 588)            # top face: x, y, w, h
DISH = (292, 305, 182, 168)         # centre x, y, outer radius of the glass lip, radius of the sand
PKNOB_D = 84
PKNOBS = {"Kind A": (92, 86), "Kind B": (492, 86), "Morph": (92, 500), "Mix": (492, 500)}
PLABELS = {"Kind A": (92, 152), "Kind B": (492, 152), "Morph": (92, 568), "Mix": (492, 568)}
NAME_AT, SUB_AT = (292, 66), (292, 106)
LAMP = (292, 502)
FOOT = (292, 543, 58)               # footswitch: x, y, diameter
FOOT_LABEL = (292, 590)
MARK_AT, REV_AT = (188, 543), (397, 543)

# ---- the deck: four Q-Link columns ----------------------------------------------------------------------------------
DECK = (590, 16, 666, 588)
COLS = (683, 843, 1003, 1163)
ROW_TOP, ROW_PITCH = 22, 144
DKNOB_D = 66
NAME_DY, KNOB_DY, WIN_DY = 19, 68, 120        # from the row's top: name, knob top, value window centre
WIN = (134, 32)
KEY = (118, 54)
DECK_COLS = [["Kind A", "Kind B", "Morph", "Mix"], ["Depth", "Rate", "Size", "Density"],
             ["Spread", "Scatter", "Shape", "Feedback"], ["Tone", "Bass Keep", "Freeze", "Output"]]
KEYS = ("Freeze", "Engage", "Sync")


def cell(c, r, cols=COLS):
    """(name position, knob or key top centre, window centre) of column c, row r."""
    y = ROW_TOP + r * ROW_PITCH
    return (cols[c], y + NAME_DY), (cols[c], y + KNOB_DY), (cols[c], y + WIN_DY)


# ---- MORE page -------------------------------------------------------------------------------------------------------
MORE_DECK = (24, 16, 380, 588)
MORE_COLS = (120, 308)
MORE_LAYOUT = [["Engage", "Sync", "Division", "Reverse"], ["Pitch", "Scale", "Width"]]
NOTES = (424, 16, 832, 588)


def controls(page):
    """name -> (name position, part position, window position, kind) for a page."""
    cols, xs = (DECK_COLS, COLS) if page == "pedal" else (MORE_LAYOUT, MORE_COLS)
    out = {}
    for c, col in enumerate(cols):
        for r, n in enumerate(col):
            a, b, w = cell(c, r, xs)
            out[n] = (a, b, w, "key" if n in KEYS else "knob")
    return out
