"""params.py - the parameter list for the skin, read from the plugin's own dump (build/params.json, written by the SDK build)."""
import json
import os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "params.json")
with open(PATH, encoding="utf-8") as f:
    PARAMS = json.load(f)["params"]
NAMES = [p["name"] for p in PARAMS]
CHOICES = {p["name"]: p["choices"] for p in PARAMS if p["kind"] == "choice"}
BOOLS = [p["name"] for p in PARAMS if p["kind"] == "bool"]
DEFAULTS = {p["name"]: p["default"] for p in PARAMS}
TEXTS = {p["name"]: p["display"] for p in PARAMS}

# Q-Link columns, top to bottom, page by page (BENT's are in bent_spec)
PEDAL = [["Time", "Feedback", "Balance", "Reverse"], ["Voice", "Character", "Vowel", "Glide"], ["Grind", "Decay", "Macro", "Mix"]]
MORE = [["Ping Pong", "Pre-delay", "Grain Amt", "Fluct Range"], ["Mod", "Ramp", "Wet Level", "Duck"], ["Low Cut", "High Cut", "Width"]]
KEYS = [["Engage", "Macro Hold", "Tails", "Freeze"], ["Mix Mode", "Pre Half", "Grains", "Auto Vowel"], ["Fluctuate", "Sync"]]
MACRO = [["M Mix", "M Balance", "M Time", "M Feedback"], ["M Voice", "M Vowel", "M Mod", "M Grind"],
         ["M Character", "M Decay", "M Low Cut", "M High Cut"], ["Flip Rev", "Flip Grain", "Flip Auto", "Flip Fluct"]]
