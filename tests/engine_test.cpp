// Checks of the bend page, sync, scale, reverse and the panel's edges. python tools/run_tests.py
#define GRAINZ_NO_ENTRY
#include "../src/Grainz.cpp"
#include <cstdio>
#include <functional>
static const int kSr = 48000;
static int fails = 0;
static void check(bool ok, const char* what, double v) { std::printf("  %s  %s (%.4g)\n", ok ? "PASS" : "FAIL", what, v); fails += !ok; }
using Out = std::vector<float>;
// 3 s of a two-tone pluck (or a steady tone) through the plugin, left channel then right.
static Out run(std::function<void(Grainz&)> set, bool steady = false, double bpm = 120)
{
    Grainz p; p.prepare(kSr, 128); set(p);
    Out out;
    uint32_t rs = 7;
    for (int at = 0; at < kSr * 3; at += 128) {
        float a[128], b[128];
        for (int i = 0; i < 128; i++) {
            const double t = double(at + i) / kSr;
            rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5;
            const double env = steady ? 1.0 : std::exp(-std::fmod(t, .5) * 6);
            a[i] = b[i] = float(env * (.3 * std::sin(6.283185307 * 220 * t) + (steady ? 0.0 : .1 * std::sin(6.283185307 * 1375 * t) + .03 * (double(rs & 0xffff) / 32768 - 1))));
        }
        const float* ip[] = {a, b}; float* op[] = {a, b};
        mpc::ProcessContext c; c.inputs = ip; c.outputs = op; c.numInputs = c.numOutputs = 2; c.numFrames = 128; c.sampleRate = kSr;
        c.transport.valid = c.transport.tempoValid = true; c.transport.bpm = bpm;
        p.process(c);
        out.insert(out.end(), a, a + 128);
    }
    return out;
}
static double diff(const Out& a, const Out& b) { double d = 0; for (size_t i = 0; i < a.size(); i++) d = std::max(d, double(std::fabs(a[i] - b[i]))); return d; }
static double peak(const Out& a) { double d = 0; for (float x : a) d = std::max(d, double(std::fabs(x))); return std::isfinite(d) ? d : 1e9; }
static double hz(const Out& a, double lo, double hi)          // the strongest frequency in the last second
{
    double best = 0, at = 0;
    for (double f = lo; f <= hi; f += .25) {
        double s = 0, c = 0;
        for (int i = 0; i < kSr; i += 1) { const double w = 6.283185307 * f * i / kSr, x = a[a.size() - kSr + size_t(i)]; s += x * std::sin(w); c += x * std::cos(w); }
        const double m = s * s + c * c;
        if (m > best) { best = m; at = f; }
    }
    return at;
}
int main()
{
    std::printf("bend\n");
    const char* names[7] = {"Shuffle", "Sour", "Drag", "Stuck", "Holes", "Howl", "Invert"};
    for (int kind : {gz::kChorus, gz::kPitch, gz::kReverb}) {
        auto base = [&](Grainz& p) { p.set(pKindA, float(kind)); };
        const Out stock = run(base);
        const Out off = run([&](Grainz& p) { base(p); for (int k = 0; k < 7; k++) p.set(bShuffle + k, 100); });
        char s[96]; std::snprintf(s, sizeof s, "Bend off, all seven bends at 100, is bit for bit stock (kind %d)", kind);
        check(diff(stock, off) == 0, s, diff(stock, off));
        const Out zero = run([&](Grainz& p) { base(p); p.set(bBend, 1); });
        std::snprintf(s, sizeof s, "Bend on, every bend at 0, is stock (kind %d)", kind);
        check(diff(stock, zero) == 0, s, diff(stock, zero));
        for (int k = 0; k < 7; k++) {
            const Out on = run([&](Grainz& p) { base(p); p.set(bBend, 1); p.set(bShuffle + k, 90); });
            std::snprintf(s, sizeof s, "%s does something, finite and under the ceiling (kind %d)", names[k], kind);
            check(diff(stock, on) > .01 && peak(on) < 1.0, s, diff(stock, on));
        }
    }
    std::printf("sync\n");
    for (double bpm : {90.0, 120.0, 150.0}) {
        const Out a = run([](Grainz& p) { p.set(pKindA, float(gz::kTremolo)); p.set(pSync, 1); p.set(pDiv, 2); p.set(pDepth, 100); p.set(pMix, 100); p.set(pSpread, 0); }, true, bpm);
        Out env(a.size()); double e = 0; for (size_t i = 0; i < a.size(); i++) { e += .002 * (std::fabs(a[i]) - e); env[i] = float(e); }
        double m = 0; for (size_t i = a.size() - kSr; i < a.size(); i++) m += env[i] / kSr; for (auto& x : env) x = float(x - m);
        const double got = hz(env, .5, 6);
        check(std::fabs(got - bpm / 60) < .3, "synced tremolo 1/4 runs at the tempo (Hz)", got);
    }
    std::printf("scale, reverse, width\n");
    {
        auto pitch = [](int scale, int semis) { return [=](Grainz& p) { p.set(pKindA, float(gz::kPitch)); p.set(pScale, float(scale)); p.set(pPitch, float(semis)); p.set(pDepth, 0); p.set(pMix, 100); p.set(pSpread, 0); }; };
        const double oct = hz(run(pitch(gz::sOct, 9), true), 150, 900);
        check(std::fabs(oct - 440) < 8, "Scale Octaves pulls +9 st to the octave (Hz)", oct);
        const Out fwd = run([](Grainz& p) { p.set(pMix, 100); });
        const Out rev = run([](Grainz& p) { p.set(pMix, 100); p.set(pReverse, 100); });
        check(diff(fwd, rev) > .02 && peak(rev) < 1.0, "Reverse 100 changes the chorus", diff(fwd, rev));
    }
    std::printf("%d failures\n", fails);
    return fails ? 1 : 0;
}
