"""Independent checks of the built library:  python tests/probe.py <part ...>   (parts: mix ripple kinds level clicks long mono bass cpu)"""
import os, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "briefs", "requests-2026-12-30b", "check"))
import vst
SR = 48000
DLL = os.path.join(HERE, "..", "build", "native", "grainz.dll")
I = {}
KINDS = ["Chorus", "Flanger", "Vibrato", "Pitch", "Tremolo", "Ring", "Drive", "Reverb"]
FAILS = []


def check(ok, text):
    print(("PASS " if ok else "FAIL ") + text)
    if not ok:
        FAILS.append(text)


def plug(**kw):
    p = vst.Plug(DLL)
    names = p.names()
    I.update({n: i for i, n in enumerate(names)})
    for k, v in kw.items():
        setp(p, k.replace("_", " "), v)
    return p


RANGE = {"Output": (-24, 12), "Pitch": (-24, 24), "Width": (0, 200)}
CH = {"Kind A": 8, "Kind B": 8, "Division": 9, "Scale": 6}


def setp(p, name, v):
    if name in CH:
        p.set(I[name], v / (CH[name] - 1))
    else:
        lo, hi = RANGE.get(name, (0, 100))
        if name in ("Freeze", "Engage", "Sync", "Bend"):
            lo, hi = 0, 1
        p.set(I[name], (v - lo) / (hi - lo))


def sine(f, sec, a=.25):
    t = np.arange(int(sec * SR)) / SR
    x = a * np.sin(2 * np.pi * f * t)
    return np.stack([x, x]).astype(np.float32)


def music(sec, seed=1):
    r = np.random.default_rng(seed)
    t = np.arange(int(sec * SR)) / SR
    x = np.zeros_like(t)
    for f in (220, 261.63, 329.63, 392):
        for h, a in ((1, .05), (2, .02), (3, .012), (5, .006)):
            x += a * np.sin(2 * np.pi * f * h * t)
    b = (t * 2) % 1
    x += .35 * np.sin(2 * np.pi * (60 + 80 * np.exp(-b * 30)) * b * .5) * np.exp(-b * 8) + .05 * r.standard_normal(len(t)) * np.exp(-((t * 4) % 1) * 14)
    return np.stack([x, x]).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))) + 1e-12)


def db(a):
    return 20 * np.log10(a + 1e-12)


def env(y, ms=5):
    k = int(SR * ms / 1000)
    n = len(y) // k
    return np.array([np.abs(y[i * k:(i + 1) * k]).max() for i in range(n)])


def mix0():
    for kind in range(8):
        p = plug(Kind_A=kind, Mix=0, Feedback=80, Bass_Keep=30, Scatter=50)
        x = music(1.0) + .3 * np.random.default_rng(2).standard_normal((2, SR)).astype(np.float32)
        y = p.run(x)
        check(np.array_equal(y, x[:, :y.shape[1]]), "mix 0 is the input bit for bit: %s" % KINDS[kind])
    p = plug(Engage=0, Output=6)
    x = music(1.0)
    p.run(x)
    y = p.run(x)
    check(np.array_equal(y, x[:, :y.shape[1]]), "bypass is the input bit for bit")


def ripple():
    """Vibrato at depth 0 = one stream of grains all reading the same delay: the output is the sine itself if the window sum is flat."""
    worst = 0
    for size in (0, 15, 30, 45, 56, 70, 85, 100):
        for dens in (44, 50, 62, 75, 87, 100):          # below x1.7 the gaps are the point (sparse grains)
            p = plug(Kind_A=2, Depth=0, Mix=100, Size=size, Density=dens, Spread=0)
            y = p.run(sine(1000, 1.5))[0][SR // 2:]
            e = env(y, 2)
            r = db(e.max()) - db(e.min())
            worst = max(worst, r)
    check(worst < .15, "window-sum ripple, every size x density from x1.7 up (vibrato depth 0): worst %.3f dB" % worst)
    for kind in (0, 3, 6, 5):
        res = []
        for size in (0, 30, 56, 100):
            p = plug(Kind_A=kind, Depth=0, Mix=100, Size=size, Density=50, Spread=0, Pitch=0)
            y = p.run(sine(1000, 1.5))[0][SR // 2:]
            e = env(y, 2)
            res.append(db(e.max()) - db(e.min()))
        check(max(res) < .3, "clean setting has no grain buzz: %-8s ripple %.3f dB over four sizes" % (KINDS[kind], max(res)))


def spectrum(y):
    w = np.hanning(len(y))
    return np.abs(np.fft.rfft(y * w)) / (w.sum() / 2), np.fft.rfftfreq(len(y), 1 / SR)


def kinds():
    # Vibrato: pitch swings by the set cents at the set rate
    for size in (0, 30, 45):
        p = plug(Kind_A=2, Depth=50, Rate=88, Mix=100, Size=size, Spread=0)
        y = p.run(sine(1000, 3))[0][SR:]
        z = np.flatnonzero((y[:-1] < 0) & (y[1:] >= 0))
        zc = z + y[z] / (y[z] - y[z + 1])
        f = SR / np.diff(zc)
        c = 1200 * np.log2(f / 1000)
        hz = .05 * 200 ** .88
        A = .25 * 6e-3
        want = 1200 * np.log2(1 + 2 * np.pi * hz * A)
        got = (np.percentile(c, 99) - np.percentile(c, 1)) / 2
        smooth = np.percentile(np.abs(np.diff(c)), 99)
        print("     vibrato size %3d: +-%.1f ct (curve %.1f ct), 99%% cycle step %.1f ct" % (size, got, want, smooth))
        check(abs(got - want) < .25 * want, "vibrato depth follows the curve at size %d" % size)
    # Pitch: every interval within a few cents on a steady note
    worst = 0
    for st in (-24, -12, -7, -5, -1, 1, 3, 7, 12, 19, 24):
        for f0 in (147, 220, 440):
            p = plug(Kind_A=3, Pitch=st, Depth=0, Mix=100, Size=65, Spread=0)
            y = p.run(sine(f0, 3))[0][SR:]
            S, fr = spectrum(y)
            k = int(np.argmax(S))
            a, b, c = np.log(S[k - 1] + 1e-12), np.log(S[k] + 1e-12), np.log(S[k + 1] + 1e-12)
            fm = (k + .5 * (a - c) / (a - 2 * b + c)) * (fr[1] - fr[0])
            ct = 1200 * np.log2(fm / (f0 * 2 ** (st / 12)))
            worst = max(worst, abs(ct))
            if abs(ct) > 8:
                print("     pitch %+d st at %d Hz: %.1f ct (main line %.1f Hz)" % (st, f0, ct, fm))
    check(worst < 12, "pitch shift, main line within 12 cents, -24..+24 on 147/220/440 Hz: worst %.1f ct" % worst)
    # Tremolo: classic sine/raised-cosine tremolo = 1 - depth + depth * hann(phase)
    p = plug(Kind_A=4, Depth=100, Rate=45, Mix=100, Spread=0)
    y = p.run(sine(1000, 4))[0][SR:]
    e = env(y, 2)
    hz = .5 * 40 ** .45
    E = np.abs(np.fft.rfft(e - e.mean()))
    got = np.argmax(E) / (len(e) * .002)
    check(abs(got - hz) < .2 and e.min() < .03 * e.max(), "tremolo: %.2f Hz (set %.2f), floor %.1f dB at full depth" % (got, hz, db(e.min() / e.max())))
    h2 = E[int(round(2 * hz * len(e) * .002))] / E[np.argmax(E)]
    check(h2 < .12, "tremolo at round shape is a sine swell (second harmonic of the volume %.0f %%)" % (100 * h2))
    p = plug(Kind_A=4, Depth=0, Mix=100, Spread=0)
    y = p.run(sine(1000, 2))[0][SR:]
    check(db(env(y).max() / env(y).min()) < .1, "tremolo depth 0 is flat")
    # Ring: sum and difference only
    p = plug(Kind_A=5, Depth=100, Rate=62, Mix=100, Spread=0)
    y = p.run(sine(1000, 3))[0][SR:]
    S, fr = spectrum(y)
    car = 20 * 150 ** .62
    lines = [abs(1000 - car), 1000 + car]
    inl = lambda f: S[np.abs(fr - f) < 4].max()
    rest = S.copy()
    for f in lines:
        rest[np.abs(fr - f) < 8] = 0
    check(db(rest.max()) - db(min(inl(lines[0]), inl(lines[1]))) < -45, "ring mod: %.0f and %.0f Hz, everything else %.0f dB under" % (lines[0], lines[1], db(rest.max() / min(inl(lines[0]), inl(lines[1])))))
    # Flanger: notches move
    noise = (np.random.default_rng(3).standard_normal(SR * 4) * .1).astype(np.float32)
    p = plug(Kind_A=1, Depth=70, Rate=30, Mix=100, Spread=0, Feedback=0)
    y = p.run(np.stack([noise, noise]))[0]
    fr = np.fft.rfftfreq(2048, 1 / SR)
    cents = []
    for s in range(SR, len(y) - 2048, SR // 10):
        Y = np.abs(np.fft.rfft(y[s:s + 2048] * np.hanning(2048)))
        X = np.abs(np.fft.rfft(noise[s:s + 2048] * np.hanning(2048)))
        H = np.convolve(Y / (X + 1e-9), np.ones(3) / 3, "same")
        band = (fr > 300) & (fr < 6000)
        cents.append(db(np.percentile(H[band], 95)) - db(np.percentile(H[band], 5)))
    check(np.median(cents) > 8, "flanger: comb %.0f dB deep (median)" % np.median(cents))
    # Chorus: side bands / detune and stereo
    p = plug(Kind_A=0, Depth=60, Rate=45, Mix=100)
    y = p.run(sine(1000, 4))[:, SR:]
    S, fr = spectrum(y[0])
    width = fr[S > S.max() * .03]
    corr = np.corrcoef(y[0], y[1])[0, 1]
    check(width.max() - width.min() > 6 and corr < .95, "chorus: spectrum %.0f..%.0f Hz round 1 kHz, left/right correlation %.2f" % (width.min(), width.max(), corr))
    e = env(y[0], 20)
    check(e.min() > .03, "chorus never drops out (lowest 20 ms peak %.3f)" % e.min())
    # Drive: harmonics grow with depth, level stays
    for d in (0, 30, 60, 100):
        p = plug(Kind_A=6, Depth=d, Mix=100, Spread=0)
        x = sine(220, 2, .2)
        y = p.run(x)[0][SR:]
        S, fr = spectrum(y)
        fund = S[np.abs(fr - 220) < 4].max()
        h = np.sqrt(sum(S[np.abs(fr - 220 * k) < 4].max() ** 2 for k in range(2, 40)))
        al = S.copy()
        for k in range(1, 109):
            al[np.abs(fr - 220 * k) < 6] = 0
        print("     drive %3d: level %+.1f dB, harmonics %.0f %%, worst non-harmonic line %.0f dB" % (d, db(rms(y) / rms(x[0])), 100 * h / fund, db(al.max() / fund)))
    # Reverb: a burst rings on and dies
    for d in (25, 65, 95):
        p = plug(Kind_A=7, Depth=d, Mix=100, Size=60, Density=75)
        x = np.zeros((2, SR * 8), np.float32)
        x[:, :SR // 4] = music(.25)
        y = p.run(x)
        e = [db(rms(y[:, i * SR // 4:(i + 1) * SR // 4])) for i in range(32)]
        t60 = next((i / 4 for i in range(2, 32) if e[i] < e[1] - 40), 9)
        print("     reverb depth %d: 40 dB down after %.2f s, at 8 s %.0f dB" % (d, t60, e[-1] - e[1]))
        check(e[-1] < e[1] - 20, "reverb depth %d dies away" % d)


def level():
    x = music(6)
    rows = []
    for kind in range(8):
        p = plug(Kind_A=kind, Mix=100)
        y = p.run(x)[:, SR:]
        rows.append(db(rms(y) / rms(x[:, SR:])))
        print("     %-8s wet %+.1f dB, peak %.2f" % (KINDS[kind], rows[-1], np.abs(y).max()))
    check(max(rows) - min(rows) < 2.5, "no level jump between kinds: wet spread %.1f dB" % (max(rows) - min(rows)))
    lo, hi = 99, -99
    for a in range(8):
        for b in range(a + 1, 8):
            p = plug(Kind_A=a, Kind_B=b, Morph=50, Mix=100)
            v = db(rms(p.run(x)[:, SR:]) / rms(x[:, SR:]))
            lo, hi = min(lo, v), max(hi, v)
    check(lo > -5 and hi < 4, "every pair at Morph 50: wet %+.1f .. %+.1f dB" % (lo, hi))
    p = plug()
    names = []
    out = []
    for k in range(p.x.a if False else 64):
        n = p.progname(k)
        if not n or n in names:
            break
        names.append(n)
        q = plug()
        q.prog(k)
        y = q.run(x)[:, SR:]
        out.append((db(rms(y) / rms(x[:, SR:])), float(np.abs(y).max()), n, k))
    for v in sorted(out):
        if v[0] < -3.5 or v[0] > 3:
            print("     program %2d %-22s %+.1f dB, peak %.2f" % (v[3], v[2], v[0], v[1]))
    check(min(o[0] for o in out) > -5 and max(o[0] for o in out) < 4, "%d programs: %+.1f .. %+.1f dB of the input, highest peak %.2f" % (len(out), min(o[0] for o in out), max(o[0] for o in out), max(o[1] for o in out)))


def lone_step(y, skip=2000):
    d2 = np.abs(np.diff(y, 2))
    from numpy.lib.stride_tricks import sliding_window_view as sv
    worst, at = 0, 0
    big = np.flatnonzero(d2 > .0006)
    for i in big:
        if i < skip:
            continue
        a, b = max(0, i - 220), min(len(d2), i + 220)
        med = np.median(d2[a:b]) + 1e-5
        if d2[i] / med > worst:
            worst, at = d2[i] / med, i
    return worst, at


def clicks():
    """Step every control on one unbroken quiet sine; compare each 2nd difference with the median round it (handbook)."""
    steps = {"Morph": (0, 100, 40), "Mix": (0, 100, 50), "Depth": (0, 100, 50), "Rate": (10, 80, 35), "Size": (0, 100, 56), "Density": (10, 100, 50),
             "Spread": (0, 100, 20), "Scatter": (0, 60, 0), "Shape": (0, 100, 50), "Feedback": (0, 80, 0), "Tone": (0, 100, 50), "Bass Keep": (0, 80, 0),
             "Freeze": (0, 1, 0), "Engage": (1, 0, 1), "Reverse": (0, 100, 0), "Width": (0, 200, 100), "Output": (-12, 6, 0), "Pitch": (-12, 7, 12),
             "Kind A": None, "Kind B": None}
    worst_all = {}
    for kind in range(8):
        bad = []
        for name, st in steps.items():
            base = dict(Kind_A=kind, Kind_B=(kind + 3) % 8, Mix=60, Spread=20)
            p = plug(**base)
            x = sine(220, 13 * 11008 / SR, .1)
            y = np.zeros_like(x)
            n = 11008
            seq = [0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0]
            for j in range(len(seq)):
                a, b = j * n, min(x.shape[1], (j + 1) * n)
                if a >= b:
                    break
                if j > 1:
                    if st is None:
                        setp(p, name, (kind + j) % 8 if j % 2 else kind)
                    else:
                        setp(p, name, st[seq[j]])
                y[:, a:b] = p.run(x[:, a:b])[:, :b - a]
            w, at = lone_step(y[0], 15000)
            # a step only counts if it is far above what the same settings do standing still (clipped corners, sidebands)
            if w > 6 and st is not None:
                held = 0
                for v in st:
                    q = plug(**base)
                    setp(q, name, v)
                    held = max(held, lone_step(q.run(x)[0], 15000)[0])
                if w <= max(6, 1.25 * held):
                    print("     %s %s: %.0fx moving, %.0fx held still" % (KINDS[kind], name, w, held))
                    w = 0
            if w > 6:
                bad.append("%s %.0fx at %.2f s" % (name, w, at / SR))
            worst_all[kind] = max(worst_all.get(kind, 0), w)
        still = lone_step(plug(Kind_A=kind, Mix=60, Spread=20).run(sine(220, 3, .1))[0], 15000)[0]
        check(not bad, "clicks %-8s: worst %.1fx (standing still %.1fx) %s" % (KINDS[kind], worst_all[kind], still, "; ".join(bad)))


def long():
    x = music(4)
    # freeze for 60 s
    for kind in (0, 3, 7, 4):
        p = plug(Kind_A=kind, Mix=100, Depth=60)
        p.run(music(3))
        setp(p, "Freeze", 1)
        z = np.zeros((2, SR), np.float32)
        lv = []
        pk = 0
        for s in range(60):
            y = p.run(z)
            lv.append(db(rms(y)))
            pk = max(pk, float(np.abs(y).max()))
        check(min(lv[1:]) > -50 and max(lv) - min(lv[1:]) < 9 and np.isfinite(pk) and pk < 1.4,
              "freeze 60 s %-8s: %.1f .. %.1f dB, peak %.2f" % (KINDS[kind], min(lv[1:]), max(lv[1:]), pk))
    for kind in range(8):
        p = plug(Kind_A=kind, Mix=100, Feedback=100, Depth=100, Size=70, Density=100, Tone=100, Spread=100, Bend=1, Howl=100)
        loud = .9 * np.sign(sine(220, 1, 1))
        pk, ok = 0, True
        for s in range(60):
            y = p.run(loud if s < 10 else np.zeros_like(loud))
            ok &= bool(np.isfinite(y).all())
            pk = max(pk, float(np.abs(y).max()))
        check(ok and pk < 1.6, "feedback 100 %% + howl, %-8s 60 s: finite, peak %.2f, last second %.0f dB" % (KINDS[kind], pk, db(rms(y))))
    # every control at both ends
    r = np.random.default_rng(5)
    p = plug()
    ok, pk = True, 0
    for it in range(300):
        for i, n in enumerate(p.names()):
            if n == "Output":
                continue
            p.set(i, float(r.choice([0.0, 1.0, r.random()])))
        y = p.run(x[:, :4096] * 2)
        ok &= bool(np.isfinite(y).all())
        pk = max(pk, float(np.abs(y).max()))
    check(ok and pk < 2.5, "300 random panels on a hot input: finite, peak %.2f (dry at +6 dB over is %.2f)" % (pk, float(np.abs(x[:, :4096] * 2).max())))


def mono():
    x = music(5)
    for kind in range(8):
        p = plug(Kind_A=kind, Mix=50)
        y = p.run(x)[:, SR:]
        lr = db(rms(y[0]) / rms(y[1]))
        m = db(rms(.5 * (y[0] + y[1])) / rms(y))
        check(m > -2.5 and abs(lr) < 1.0, "mono sum %-8s %+.1f dB, left/right %+.2f dB" % (KINDS[kind], m, lr))


def bass():
    for kind in range(8):
        x = sine(55, 3, .3)
        p = plug(Kind_A=kind, Mix=100, Bass_Keep=80, Depth=80)
        y = p.run(x)[:, SR:]
        d = y - x[:, SR:y.shape[1] + SR] if False else y - x[:, SR:SR + y.shape[1]]
        check(db(rms(d) / rms(x)) < -10, "bass keep at 80: 55 Hz stays, %-8s difference %.0f dB" % (KINDS[kind], db(rms(d) / rms(x))))


def cpu():
    x = music(10)
    worst = 0
    for kind in range(8):
        for extra in (dict(), dict(Density=100, Size=100, Feedback=60)):
            best = 99
            for _ in range(3):
                p = plug(Kind_A=kind, Kind_B=7, Morph=0, **extra)
                t = time.perf_counter()
                p.run(x)
                best = min(best, time.perf_counter() - t)
            pc = 100 * best / 10
            worst = max(worst, pc)
            if pc > 1.5 or not extra:
                print("     CPU %-8s %s %.2f %%" % (KINDS[kind], "max" if extra else "def", pc))
    pc = 99
    for _ in range(3):
        p = plug(Kind_A=0, Kind_B=7, Morph=50, Density=100, Size=100, Feedback=50)
        t = time.perf_counter(); p.run(x); pc = min(pc, 10 * (time.perf_counter() - t))
    worst = max(worst, pc)
    check(worst < 3, "CPU at 48 kHz, 128 frames, worst %.2f %% of one PC core (budget 3)" % worst)


for part in sys.argv[1:] or ["mix", "ripple", "kinds", "level"]:
    {"mix": mix0, "ripple": ripple, "kinds": kinds, "level": level, "clicks": clicks, "long": long, "mono": mono, "bass": bass, "cpu": cpu}[part]()
print("%d failures" % len(FAILS))
