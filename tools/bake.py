"""bake.py - paint the lettering, draw the desk, render both pages in Blender (one Blender at a time on this PC: the same
lock file the other skins use) and keep the results in tools/chassis/.    python tools/bake.py [--draft] [--page pedal]"""
import os
import subprocess
import sys
import tempfile
import time

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
BLENDER = os.environ.get("BLENDER") or r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
LOCK = os.path.join(tempfile.gettempdir(), "stomp3d-blender.lock")
ART = os.path.join(PROJ, "build", "art")
RAW = os.path.join(PROJ, "build", "render")
CH = os.path.join(HERE, "chassis")
DRAFT = "--draft" in sys.argv
PAGES = [sys.argv[sys.argv.index("--page") + 1]] if "--page" in sys.argv else ["pedal", "more"]


def lock():
    t0 = time.time()
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return
        except (FileExistsError, PermissionError):
            try:
                if time.time() - os.path.getmtime(LOCK) > 900:
                    os.remove(LOCK)
                    continue
            except OSError:
                pass
            if time.time() - t0 > 3600:
                sys.exit("bake: waited an hour for %s" % LOCK)
            time.sleep(3)


for d in (ART, RAW, CH):
    os.makedirs(d, exist_ok=True)
subprocess.check_call([sys.executable, os.path.join(HERE, "paint.py"), ART])
if not os.path.exists(os.path.join(ART, "desk_albedo.png")):
    subprocess.check_call([sys.executable, os.path.join(HERE, "desk_wood.py"), "--out", ART])
for page in PAGES:
    for lit in (False, True):
        lock()
        try:
            t0 = time.time()
            cmd = [BLENDER, "-b", "--python-exit-code", "3", "-P", os.path.join(HERE, "render.py"), "--", ART, RAW, "--page", page]
            cmd += (["--draft"] if DRAFT else []) + (["--lit"] if lit else [])
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        finally:
            if os.path.exists(LOCK):
                os.remove(LOCK)
        if r.returncode or "GRAINZ RENDER OK" not in r.stdout:
            sys.exit("bake: Blender failed\n" + (r.stdout + r.stderr)[-3500:])
        name = "%s_%s.png" % (page, "lit" if lit else "base")
        im = Image.open(os.path.join(RAW, name)).convert("RGB")
        if im.width != 1280:
            im = im.resize((1280, 628), Image.LANCZOS)
        if not DRAFT:
            im.save(os.path.join(CH, name), optimize=True)
        else:
            im.save(os.path.join(RAW, "draft_" + name))
        print("%s %.0f s" % (name, time.time() - t0), flush=True)
        if DRAFT:
            break
