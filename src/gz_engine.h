// gz_engine.h - Grainz: every effect is a rule for making grains. See docs/DESIGN.md.
// MIT, (c) 2026 GreasyCratez.
#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace gz {

enum Kind { kChorus, kFlanger, kVibrato, kPitch, kTremolo, kRing, kDrive, kReverb, kKinds };
enum Scale { sFree, sOct, sFifth, sMajor, sMinor, sPenta, kScales };
constexpr int kStreams = 4, kPool = 112, kDivs = 9;
constexpr float kDivQ[kDivs] = {4.f, 2.f, 1.f, 0.75f, 0.5f, 1.f / 3.f, 0.25f, 1.f / 6.f, 0.125f};   // quarter notes
inline const char* divName(int i)
{
    static const char* const n[kDivs] = {"1/1", "1/2", "1/4", "1/8D", "1/8", "1/8T", "1/16", "1/16T", "1/32"};
    return n[std::max(0, std::min(kDivs - 1, i))];
}

inline float clampf(float x, float a, float b) { return x < a ? a : (x > b ? b : x); }
inline float lerpf(float a, float b, float t) { return a + (b - a) * t; }
inline float sizeMs(float v) { return 2.f * std::pow(125.f, clampf(v * .01f, 0, 1)); }                 // 2 .. 250 ms
inline float overlapOf(float v) { return 0.5f * std::pow(16.f, clampf(v * .01f, 0, 1)); }              // 0.5 .. 8 grains at once
inline float lfoHz(float v) { return 0.05f * std::pow(200.f, clampf(v * .01f, 0, 1)); }                // 0.05 .. 10 Hz
inline float tremHz(float v) { return 0.5f * std::pow(40.f, clampf(v * .01f, 0, 1)); }                 // 0.5 .. 20 Hz
inline float ringHz(float v) { return 20.f * std::pow(150.f, clampf(v * .01f, 0, 1)); }                // 20 .. 3000 Hz
inline float bassHz(float v) { return v <= 0 ? 0.f : 60.f * std::pow(500.f / 60.f, clampf((v - 1) / 99.f, 0, 1)); }

struct Settings
{
    int kindA = kChorus, kindB = kReverb, division = 2, pitch = 12, scale = sFree;
    float morph = 0, mix = .5f, depth = .5f, rate = 35, size = 56, density = 50, spread = .2f, scatter = 0, shape = .5f,
          feedback = 0, tone = .5f, bass = 0, reverse = 0, width = 1, level = 1;
    bool freeze = false, engage = true, sync = false, playing = false, ppqValid = false;
    double bpm = 120, ppq = 0;
    bool bend = false;
    float bShuffle = 0, bSour = 0, bDrag = 0, bStuck = 0, bHole = 0, bHowl = 0, bInvert = 0;
};

// ---------------------------------------------------------------------------------------------------------------------
struct Grain
{
    int64_t pos = 0, posR = 0;         // main tap: absolute read positions (left, right), 32.32 fixed point
    int64_t dpos = 0, dposR = 0;       // and their read rates
    int start = 0, left = 0;           // first sample of this run, samples still to live
    int slot = 0, shapeA = 1;
    float shapeB = 0;
    int64_t direct = 0;                // direct tap (flanger pair), reads at rate 1
    float age = 0, inv = 0;            // age in samples, 1 / length
    int len = 0, stream = 0;
    float gMain = 1, gDir = 0, gL = 1, gR = 1;
    float trem = 0;                     // 1 = its window is the volume, not a thing to level out
    float ring = 0, rc = 1, rs = 0, rrc = 1, rrs = 0;        // carrier: amount, state, rotation
    float drive = 0, comp = 1, x1L = 0, x1R = 0, F1L = 1, F1R = 1;
    float sign = 1;
    float cw = 1, sw = 0;               // carrier step
    bool lin = false;                   // slowly moving delay: the cheaper read
};

// what a kind asks of one newborn grain (before morphing)
struct Rule
{
    float period = 1000, len = 2000;            // samples
    float dL = 1, dR = 1;                       // delay of the main tap at the grain's middle, samples
    float slopeL = 0, slopeR = 0;               // change of that delay per sample (pitch = 1 - slope)
    float gMain = 1, gDir = 0;
    bool lin = false;
    float fbDelay = 2000, fbSelf = 0;           // where feedback goes round; internal feedback (reverb)
    float ring = 0, ringHz = 0, drive = 0, trem = 0, coh = 0, pan = 0, shape = .5f;
};

inline void mixRule(Rule& a, const Rule& b, float t)
{
    auto L = [&](float& x, float y) { x = lerpf(x, y, t); };
    auto G = [&](float& x, float y) { x = std::exp(lerpf(std::log(std::max(1.f, x)), std::log(std::max(1.f, y)), t)); };
    G(a.period, b.period); G(a.len, b.len); L(a.dL, b.dL); L(a.dR, b.dR); L(a.slopeL, b.slopeL); L(a.slopeR, b.slopeR);
    L(a.gMain, b.gMain); L(a.gDir, b.gDir); G(a.fbDelay, b.fbDelay); L(a.fbSelf, b.fbSelf); L(a.ring, b.ring);
    a.ringHz = a.ringHz <= 0 ? b.ringHz : b.ringHz <= 0 ? a.ringHz : lerpf(a.ringHz, b.ringHz, t);
    L(a.drive, b.drive); L(a.trem, b.trem); L(a.coh, b.coh); L(a.pan, b.pan); L(a.shape, b.shape);
}

class Engine
{
    static constexpr int kRun = 64;
    struct Pre { float x[2][kRun], lo[2][kRun], writeG[kRun], trem[kRun], comp[kRun]; uint32_t head[kRun]; int64_t headFix[kRun]; };
    struct F4 { typedef float V __attribute__((vector_size(16), may_alias)); };
    struct Acc { F4::V mix[4][kRun]; float sw[4][kRun], sw2[4][kRun], ts[2][kRun]; };     // mix: left, right, feedback left, right
    Acc acc_;
    float pwSeen_ = -1, norm_ = 1;

public:
    int spawned = 0;                            // for the tests
    int liveGrains() const { return live_; }
    float latencyMs = 0;                        // delay of the last grain of stream 0 (tests, notes)

    Engine()
    {
        for (int c = 0; c < 2; c++) buf_[c].assign(kBuf, 0.f);
        for (int c = 0; c < 2; c++) wet_[c].assign(kBuf, 0.f);
        mono_.assign(kBuf, 0.f);
        for (int i = 0; i <= kWin; i++)
        {
            const float p = float(i) / kWin;
            const float edge = .15f;
            const float e = std::min(p, 1 - p);
            win_[0][i] = e >= edge ? 1.f : 0.5f - 0.5f * std::cos(3.14159265f * e / edge);
            win_[1][i] = 0.5f - 0.5f * std::cos(6.2831853f * p);
            const float att = .07f;
            win_[2][i] = p < att ? 0.5f - 0.5f * std::cos(3.14159265f * p / att) : struck((p - att) / (1 - att));
        }
        // how loud the soft clip is for a sine of peak u
        for (int i = 0; i <= kDrv; i++)
        {
            const float u = drvU(i);
            double s = 0;
            for (int n = 0; n < 64; n++) { const double x = u * std::sin(6.283185307 * (n + .5) / 64); const double y = x / std::sqrt(1 + x * x); s += y * y; }
            drv_[i] = float(std::sqrt(s / 64));
        }
    }

    void prepare(float rate) { rate_ = rate; restart_ = true; }
    void clear()
    {
        for (int c = 0; c < 2; c++) { std::fill(buf_[c].begin(), buf_[c].end(), 0.f); std::fill(wet_[c].begin(), wet_[c].end(), 0.f); }
        std::fill(mono_.begin(), mono_.end(), 0.f);
        live_ = 0;
        for (int i = 0; i < kPool; i++) free_[i] = i;
        head_ = wetHead_ = kBuf;               // positions stay positive
        for (int k = 0; k < kStreams; k++) { count_[k] = 0; sg_[k] = 0; coh_[k] = 0; lastPos_[k] = 0; lastPosR_[k] = 0; lastValid_[k] = false; stuckPos_[k] = -1; }
        lfo_ = 0; carrier_ = 0; env_ = 0; trem_ = 0; snap_ = true; writeG_ = 1; fbS_ = 0; fbUse_ = fbNow_ = 0; fbDel_ = fbAt_ = fbTo_ = 2000; fbX_ = 1; tremComp_ = compNow_ = 1; live_ = 0;
        for (int c = 0; c < 2; c++) { lo1_[c] = lo2_[c] = tl_[c] = dcx_[c] = dcy_[c] = damp_[c] = rumble_[c] = 0; }
    }

    void process(const Settings& knobs, const float* inL, const float* inR, float* outL, float* outR, int n)
    {
        if (restart_.exchange(false)) clear();
        const float sr = rate_;
        Settings s = knobs;
        if (snap_) { size_ = s.size; dens_ = s.density; }
        const float glide = 1 - std::exp(-float(n) / (.06f * sr));
        size_ += glide * (s.size - size_); dens_ += glide * (s.density - dens_);
        s.size = size_; s.density = dens_;
        const float k5 = 1 - std::exp(-1.f / (.005f * sr)), k20 = 1 - std::exp(-1.f / (.012f * sr)), k10 = 1 - std::exp(-1.f / (.007f * sr));
        float dry = s.engage ? (s.mix <= 0 ? 1.f : s.mix >= 1 ? 0.f : std::cos(s.mix * 1.5707963f)) : 1.f;
        float wetg = s.engage ? (s.mix <= 0 ? 0.f : std::sin(s.mix * 1.5707963f)) : 0.f;
        // A wet that still sounds like the dry adds up louder half way: take that out, kind by kind. Ends are untouched.
        static const float alike[kKinds] = {.6f, .4f, .2f, 0.f, .9f, .3f, .9f, .1f};
        const float rho = (1 - clampf(s.morph, 0, 1)) * alike[s.kindA] + clampf(s.morph, 0, 1) * alike[s.kindB];
        if (s.engage && s.mix > 0 && s.mix < 1) { const float k = 1.f / std::sqrt(1 + 2 * rho * dry * wetg); dry *= k; wetg *= k; }
        const float level = s.engage ? s.level : 1.f;
        // Chorus always leaves the deepest lows dry (its delayed voices would cancel them); Bass Keep can only raise that.
        const float inChorus = (1 - clampf(s.morph, 0, 1)) * (s.kindA == kChorus ? 1.f : 0.f) + clampf(s.morph, 0, 1) * (s.kindB == kChorus ? 1.f : 0.f);
        const float bf = std::max(bassHz(s.bass), 130.f * inChorus);
        const float bkT = 1 - std::exp(-6.2831853f * std::max(60.f, bf) / sr);
        const float baT = bf > 0 ? 1.f : 0.f;
        if (snap_) { bk_ = bkT; ba_ = baT; }
        // tone: one split at 900 Hz, the two halves tilted
        const float tk = 1 - std::exp(-6.2831853f * 900.f / sr);
        const float t = s.tone * 2 - 1;
        const float gLo = t > 0 ? std::pow(10.f, -t * 7.f / 20.f) : std::pow(10.f, -t * 2.f / 20.f);
        const float gHi = t > 0 ? std::pow(10.f, t * 6.f / 20.f) : std::pow(10.f, t * 24.f / 20.f);
        const double lfoStep = (s.sync ? s.bpm / 60.0 / kDivQ[s.division] : double(lfoHz(s.rate))) / sr;
        const double carStep = ringHz(s.rate) / sr;
        const float envK = 1 - std::exp(-1.f / (.05f * sr));
        const float ownPeriod = std::max(.4f, sizeMs(s.size) / overlapOf(s.density)) * sr * .001f;     // of the plain kinds
        const float dcR = 1 - 6.2831853f * 10.f / sr;
        const float hpK = 1 - std::exp(-6.2831853f * 40.f / sr);
        const float dampK = 1 - std::exp(-6.2831853f * 6500.f / sr);

        // stream targets
        float wA[kStreams], wB[kStreams];
        weights(s.kindA, s, wA);
        weights(s.kindB, s, wB);
        const float m = clampf(s.morph, 0, 1);
        if (snap_) { morph_ = m; dry_ = dry; wet_g_ = wetg; level_ = level; gLo_ = gLo; gHi_ = gHi; width_ = s.width; dry1_ = dry; wet1_ = wetg; level1_ = level; gLo1_ = gLo; gHi1_ = gHi; width1_ = s.width; fbNow_ = fbUse_; fbAt_ = fbTo_ = fbDel_; fbX_ = 1; compNow_ = tremComp_; }
        float target[kStreams];
        const float tremT = (s.kindA == kTremolo ? 1 - m : 0) + (s.kindB == kTremolo ? m : 0);
        const float revT = (s.kindA == kReverb ? 1 - m : 0) + (s.kindB == kReverb ? m : 0);
        float pw = 0;
        for (int k = 0; k < kStreams; k++)
        {
            target[k] = (1 - m) * wA[k] + m * wB[k];
            pw += target[k] * target[k];
        }
        const float trimT = (1 - m) * trim(s.kindA, s) + m * trim(s.kindB, s);
        if (snap_) { for (int k = 0; k < kStreams; k++) { sg_[k] = sg1_[k] = target[k]; coh_[k] = std::max(revT, s.scatter); } trem_ = tremT; pw_ = pw1_ = pw; trim_ = trim1_ = trimT; depth_ = s.depth; snap_ = false; }

        // Work in short runs: first the tape, the clocks and the newborn grains sample by sample, then each grain over the
        // whole run (one tight loop per grain), then the streams and the output sample by sample again. With feedback a run
        // is never longer than the feedback delay, so the sound is the same as doing everything one sample at a time.
        Pre pre;
        for (int base = 0; base < n;)
        {
            int len = std::min(kRun, n - base);
            for (int j = 0; j < len; j++)
            {
                const int i = base + j;
                if (j > 0 && (fbNow_ > 0.0004f || fbUse_ > 0.0004f) && float(j) >= std::min(std::min(fbAt_, fbTo_), fbDel_) - 4.f) { len = j; break; }
                const float xl = inL[i], xr = inR[i];
                trem_ += k20 * (tremT - trem_);

                // ---- write: lows stay out of the grain buffer, freeze stops the tape
                float lo[2] = {0, 0}, hi[2] = {xl, xr};
                bk_ += k5 * (bkT - bk_);
                ba_ += k20 * (baT - ba_);
                for (int c = 0; c < 2; c++)
                {
                    lo1_[c] += bk_ * (hi[c] - lo1_[c]);
                    const float once = hi[c] - lo1_[c];
                    lo2_[c] += bk_ * (once - lo2_[c]);
                    if (ba_ > 1e-4f)
                    {
                        lo[c] = ba_ * (hi[c] - (once - lo2_[c]));
                        hi[c] -= lo[c];
                    }
                }
                const float was = writeG_;
                writeG_ = clampf(writeG_ + (s.freeze ? -1.f : 1.f) / (.01f * sr), 0, 1);
                if (writeG_ <= 0 && was > 0)                // the tape just stopped: lay the next few samples past its end
                    for (int c = 0; c < 2; c++)
                        for (int j = 1; j <= 8; j++) buf_[c][size_t((head_ + j) & kMask)] = buf_[c][size_t((head_ - kFreezeTape + j) & kMask)];
                fbNow_ += k5 * (fbUse_ - fbNow_);
                // small moves of the feedback point glide (the flanger's sweep); a jump is crossfaded, never swept through
                if (fbX_ >= 1 && std::fabs(fbDel_ - fbAt_) > .004f * sr) { fbTo_ = fbDel_; fbX_ = 0; }
                if (fbX_ < 1) { fbX_ += 1.f / (.04f * sr); if (fbX_ >= 1) fbAt_ = fbTo_; }
                else fbAt_ += k5 * .5f * (fbDel_ - fbAt_);
                if (writeG_ > 0)
                {
                    ++head_;
                    const int w = int(head_ & kMask);
                    for (int c = 0; c < 2; c++)
                    {
                        float f = 0;
                        if (fbNow_ > 0.0005f)
                        {
                            f = read(wet_[c], double(wetHead_ + 1 + j) - fbAt_);
                            if (fbX_ < 1) f = lerpf(f, read(wet_[c], double(wetHead_ + 1 + j) - fbTo_), fbX_);
                            damp_[c] += dampK * (f - damp_[c]);
                            rumble_[c] += hpK * (damp_[c] - rumble_[c]);
                            f = (damp_[c] - rumble_[c]) * fbNow_;
                            f = f / std::sqrt(1 + f * f * .444f);           // bounded at 1.5
                        }
                        const float v = hi[c] + f;
                        const float old = buf_[c][size_t((head_ - kFreezeTape) & kMask)];
                        buf_[c][size_t(w)] = writeG_ >= 1 ? v : lerpf(old, v, writeG_);
                    }
                    mono_[size_t(w)] = .5f * (buf_[0][size_t(w)] + buf_[1][size_t(w)]);
                }
                env_ += envK * (.5f * (hi[0] * hi[0] + hi[1] * hi[1]) - env_);

                // ---- clocks
                lfo_ += lfoStep;
                lfo_ -= std::floor(lfo_);
                carrier_ += carStep;
                carrier_ -= std::floor(carrier_);
                for (int k = 0; k < kStreams; k++)
                {
                    if (target[k] <= 0.001f) { count_[k] = 0; continue; }
                    count_[k] -= 1;
                    if (count_[k] > 2 * ownPeriod && trem_ < .5f) count_[k] = 2 * ownPeriod;
                    if (count_[k] <= 0)
                    {
                        const int before = live_;
                        count_[k] += spawn(s, k, wA[k], wB[k], m, i);
                        if (live_ > before) grain_[before].start = j;
                    }
                }
                pre.x[0][j] = xl; pre.x[1][j] = xr; pre.lo[0][j] = lo[0]; pre.lo[1][j] = lo[1];
                pre.head[j] = uint32_t(head_ & kMask); pre.headFix[j] = int64_t(uint64_t(head_) << 32);
                pre.writeG[j] = writeG_; pre.trem[j] = trem_; pre.comp[j] = tremComp_;
            }

            // ---- the grains
            for (int k = 0; k < kStreams; k++)
            {
                std::memset(acc_.mix[k], 0, size_t(len) * sizeof(F4::V));
                std::memset(acc_.sw[k], 0, size_t(len) * sizeof(float));
                std::memset(acc_.sw2[k], 0, size_t(len) * sizeof(float));
            }
            for (int c = 0; c < 2; c++) std::memset(acc_.ts[c], 0, size_t(len) * sizeof(float));
            for (int gi = 0; gi < live_; gi++)
            {
                Grain& g = grain_[gi];
                const int from = g.start;
                g.start = 0;
                const int to = std::min(len, from + g.left);
                render(g, pre, from, to);
                g.left -= to - from;
                if (g.left <= 0)                                           // order does not matter
                {
                    const int done = g.slot;
                    grain_[gi--] = grain_[--live_];
                    free_[live_] = done;
                }
            }

            for (int j = 0; j < len; j++)
            {
                const int i = base + j;
                const float xl = pre.x[0][j], xr = pre.x[1][j];
                const float lo[2] = {pre.lo[0][j], pre.lo[1][j]};
                morph_ += k5 * (m - morph_);
                trim1_ += k10 * (trimT - trim1_); trim_ += k10 * (trim1_ - trim_);      // two stages: no corner when the kind changes
                pw1_ += k10 * (pw - pw1_); pw_ += k10 * (pw1_ - pw_);
                depth_ += k20 * (s.depth - depth_);

                // ---- streams to wet
                compNow_ += k20 * (pre.comp[j] - compNow_);
                float wl = 0, wr = 0, fl = 0, fr = 0;
                if (pw_ != pwSeen_) { pwSeen_ = pw_; norm_ = 1.f / std::sqrt(std::max(.25f, pw_)); }
                const float norm = norm_;
                for (int k = 0; k < kStreams; k++)
                {
                    sg1_[k] += k10 * (target[k] - sg1_[k]); sg_[k] += k10 * (sg1_[k] - sg_[k]);
                    if (sg_[k] < 1e-4f) continue;
                    const float coh = coh_[k] += k20 * (std::max(revT, s.scatter) - coh_[k]);
                    float d = coh > 0 ? lerpf(acc_.sw[k][j], std::sqrt(acc_.sw2[k][j]) * 1.1f, coh) : acc_.sw[k][j];
                    if (d < .6f) d = .3f + d * d * (1.f / 1.2f);          // a rounded floor: no corner when the grains thin out
                    const float inv = 1.f / d;
                    float l = acc_.mix[k][j][0] * inv, r = acc_.mix[k][j][1] * inv;
                    float el = acc_.mix[k][j][2] * inv, er = acc_.mix[k][j][3] * inv;
                    if (k == 0 && pre.trem[j] > 1e-4f)
                    {
                        // tremolo: the windows are the volume; what is between them is the dry floor
                        const float floor = 1 - depth_;
                        const size_t h = pre.head[j];
                        const float fl0 = pre.writeG[j] * buf_[0][h] + (1 - pre.writeG[j]) * l, fl1 = pre.writeG[j] * buf_[1][h] + (1 - pre.writeG[j]) * r;
                        const float tl = (floor * fl0 + depth_ * acc_.ts[0][j]) * compNow_;
                        const float tr = (floor * fl1 + depth_ * acc_.ts[1][j]) * compNow_;
                        l = lerpf(l, tl, pre.trem[j]); r = lerpf(r, tr, pre.trem[j]);
                        el = lerpf(el, (floor * fl0 + depth_ * acc_.ts[0][j]) * compNow_, pre.trem[j]); er = lerpf(er, (floor * fl1 + depth_ * acc_.ts[1][j]) * compNow_, pre.trem[j]);
                    }
                    wl += l * sg_[k]; wr += r * sg_[k];
                    fl += el * sg_[k]; fr += er * sg_[k];
                }
                wl *= norm; wr *= norm; fl *= norm; fr *= norm;
                const int hw = int(++wetHead_ & kMask);         // its own clock: it never stops, so it never has a seam
                wet_[0][size_t(hw)] = fl; wet_[1][size_t(hw)] = fr;

                // ---- output side
                float o[2] = {wl * trim_, wr * trim_};
                for (int c = 0; c < 2; c++)
                {
                    const float y = o[c] - dcx_[c] + dcR * dcy_[c];
                    dcx_[c] = o[c]; dcy_[c] = y;
                    tl_[c] += tk * (y - tl_[c]);
                    o[c] = tl_[c] * gLo_ + (y - tl_[c]) * gHi_;
                }
                gLo1_ += k5 * (gLo - gLo1_); gHi1_ += k5 * (gHi - gHi1_); width1_ += k5 * (s.width - width1_);
                gLo_ += k5 * (gLo1_ - gLo_); gHi_ += k5 * (gHi1_ - gHi_); width_ += k5 * (width1_ - width_);
                const float mid = .5f * (o[0] + o[1]), side = .5f * (o[0] - o[1]) * width_;
                o[0] = ceiling(mid + side); o[1] = ceiling(mid - side);
                dry1_ += k5 * (dry - dry1_); wet1_ += k5 * (wetg - wet1_); level1_ += k5 * (level - level1_);
                dry_ += k5 * (dry1_ - dry_); wet_g_ += k5 * (wet1_ - wet_g_); level_ += k5 * (level1_ - level_);
                if (std::fabs(dry - dry_) < 1e-4f) dry_ = dry;
                if (std::fabs(wetg - wet_g_) < 1e-4f) wet_g_ = wetg;
                if (std::fabs(level - level_) < 1e-4f) level_ = level;
                if (wet_g_ == 0.f && dry_ == 1.f) { outL[i] = xl * level_; outR[i] = xr * level_; continue; }
                // the dry sound is never touched; only what the wet piles on top of it is rounded off below full scale
                auto sum2 = [](float d, float w) {
                    const float y = d + w, a = std::fabs(y), th = std::max(.9f, std::fabs(d));
                    if (a <= th) return y;
                    const float room = std::max(.005f, .985f - th);
                    const float z = th + room * std::tanh((a - th) / room);
                    return y < 0 ? -z : z;
                };
                outL[i] = sum2(xl * dry_, (o[0] + lo[0]) * wet_g_) * level_;
                outR[i] = sum2(xr * dry_, (o[1] + lo[1]) * wet_g_) * level_;
            }
            base += len;
        }
    }

private:
    static constexpr int kBuf = 1 << 18, kMask = kBuf - 1, kWin = 512, kDrv = 64;
    static constexpr int kFreezeTape = 1 << 16;

    static constexpr float kFrac = 1.f / 4294967296.f;
    static float lin4(const float* b, int64_t pos)
    {
        const uint32_t i = uint32_t(uint64_t(pos) >> 32);
        const float f = float(uint32_t(pos)) * kFrac, a = b[i & kMask];
        return a + f * (b[(i + 1) & kMask] - a);
    }
    static float cub(const float* b, int64_t pos)
    {
        const uint32_t i = uint32_t(uint64_t(pos) >> 32), lf = uint32_t(pos);
        if (lf == 0) return b[i & kMask];
        const float f = float(lf) * kFrac;
        const uint32_t at = (i - 1) & kMask;
        F4::V y;
        if (at <= uint32_t(kMask - 3)) std::memcpy(&y, b + at, sizeof y);
        else { const F4::V e = {b[at], b[i & kMask], b[(i + 1) & kMask], b[(i + 2) & kMask]}; y = e; }
        // Catmull-Rom as one weight per sample
        const F4::V c3 = {-.5f, 1.5f, -1.5f, .5f}, c2 = {1.f, -2.5f, 2.f, -.5f}, c1 = {-.5f, 0.f, .5f, 0.f}, c0 = {0.f, 1.f, 0.f, 0.f};
        const F4::V v = (((c3 * f + c2) * f + c1) * f + c0) * y;
        return (v[0] + v[1]) + (v[2] + v[3]);
    }
    static int64_t fix(double p) { return int64_t(p * 4294967296.0); }
    // never read past the head: a grain that outruns the tape (freeze) is moved back, once and for good
    static void behind(int64_t& p, int64_t h) { while (p > h) p -= int64_t(uint64_t(kFreezeTape) << 32); }

    // one grain over samples from..to of this run, added into its stream. Everything that moves is kept in locals.
    template <bool LIN, bool EXTRA>
    void renderAs(Grain& g, const Pre& pre, int from, int to)
    {
        const float* const bl = buf_[0].data();
        const float* const br = buf_[1].data();
        const float* const wt = gwin_[g.slot];
        const float inv = g.inv * kWin, gm = g.gMain * g.sign;
        const float plain = 1 - g.trem, pl = g.gL * plain, pr = g.gR * plain, tl = g.gL * g.trem, tr = g.gR * g.trem;
        F4::V* const mix = acc_.mix[g.stream];
        float* const sw = acc_.sw[g.stream];
        float* const sw2 = acc_.sw2[g.stream];
        int64_t pos = g.pos, posR = g.posR, direct = g.direct;
        const int64_t dpos = g.dpos, dposR = g.dposR;
        float age = g.age;
        const bool drive = EXTRA && g.drive > 0, ring = EXTRA && g.ring > 0, dir = EXTRA && g.gDir > 0, trem = EXTRA && g.trem > 0;
        for (int j = from; j < to; j++)
        {
            const float wf = age * inv;
            const int wi = int(wf);
            const float fr = wf - float(wi);
            const float w = wt[wi] + fr * (wt[wi + 1] - wt[wi]);
            const int64_t h = pre.headFix[j];
            behind(pos, h); behind(posR, h);
            float l, r;
            if (LIN) { l = lin4(bl, pos); r = lin4(br, posR); }
            else { l = cub(bl, pos); r = cub(br, posR); }
            if (drive)
            {
                l = shaped(l * g.drive, g.x1L, g.F1L) * g.comp;
                r = shaped(r * g.drive, g.x1R, g.F1R) * g.comp;
            }
            if (ring)
            {
                l *= 1 - g.ring + g.ring * 1.414f * g.rs;
                r *= 1 - g.ring + g.ring * 1.414f * g.rrs;
                const float c = g.rc * g.cw - g.rs * g.sw;
                g.rs = g.rs * g.cw + g.rc * g.sw;
                g.rc = c;
                const float c2 = g.rrc * g.cw - g.rrs * g.sw;
                g.rrs = g.rrs * g.cw + g.rrc * g.sw;
                g.rrc = c2;
            }
            const float gw = gm * w;
            float yl = l * gw, yr = r * gw;
            const float dryl = yl, dryr = yr;
            if (dir)
            {
                behind(direct, h);
                yl += cub(bl, direct) * g.gDir * w;
                yr += cub(br, direct) * g.gDir * w;
                direct += int64_t(1) << 32;
            }
            const F4::V add = {yl * pl, yr * pr, dryl, dryr};
            mix[j] += add;
            if (trem) { acc_.ts[0][j] += yl * tl; acc_.ts[1][j] += yr * tr; }     // only stream 0 ever makes tremolo grains
            sw[j] += w * plain;
            sw2[j] += w * w * plain;
            pos += dpos;
            posR += dposR;
            age += 1;
        }
        g.pos = pos; g.posR = posR; g.direct = direct; g.age = age;
    }
    void render(Grain& g, const Pre& pre, int from, int to)
    {
        const bool extra = g.drive > 0 || g.ring > 0 || g.gDir > 0 || g.trem > 0;
        if (g.lin) { if (extra) renderAs<true, true>(g, pre, from, to); else renderAs<true, false>(g, pre, from, to); }
        else { if (extra) renderAs<false, true>(g, pre, from, to); else renderAs<false, false>(g, pre, from, to); }
    }

    static float struck(float u) { const float v = (1 - u) * (1 - u); return v * v * (1 + 4 * u); }   // flat at the top and at the end
    static float drvU(int i) { return 0.01f * std::pow(10000.f, float(i) / kDrv); }
    float drvRms(float u) const
    {
        const float x = clampf(std::log10(std::max(u, .01f) / .01f) / 4.f * kDrv, 0, kDrv - .001f);
        const int i = int(x);
        return lerpf(drv_[i], drv_[i + 1], x - i);
    }
    // soft clip x / sqrt(1 + x^2) with first-order antiderivative anti-aliasing
    static float shaped(float x, float& x1, float& F1)
    {
        const float F = std::sqrt(1 + x * x);
        const float d = x - x1;
        float y;
        if (std::fabs(d) > 1e-3f) y = (F - F1) / d;
        else { const float mx = .5f * (x + x1); y = mx / std::sqrt(1 + mx * mx); }
        x1 = x; F1 = F;
        return y;
    }
    static float ceiling(float x)
    {
        const float a = std::fabs(x);
        if (a <= .8f) return x;
        const float y = .8f + .19f * std::tanh((a - .8f) / .19f);
        return x < 0 ? -y : y;
    }
    static float read(const std::vector<float>& b, double pos)
    {
        const int64_t i = int64_t(pos);
        const float f = float(pos - double(i));
        const size_t i1 = size_t(i & kMask);
        if (f == 0.f) return b[i1];
        const float y0 = b[size_t((i - 1) & kMask)], y1 = b[i1], y2 = b[size_t((i + 1) & kMask)], y3 = b[size_t((i + 2) & kMask)];
        const float c1 = .5f * (y2 - y0), c2 = y0 - 2.5f * y1 + 2 * y2 - .5f * y3, c3 = .5f * (y3 - y0) + 1.5f * (y1 - y2);
        return ((c3 * f + c2) * f + c1) * f + y1;
    }
    float rnd() { seed_ = seed_ * 1664525u + 1013904223u; return float(seed_ >> 8) * (1.f / 16777216.f); }
    float rnd2() { return rnd() * 2 - 1; }

    static void weights(int kind, const Settings& s, float* w)
    {
        for (int k = 0; k < kStreams; k++) w[k] = 0;
        if (kind == kChorus) w[0] = w[1] = w[2] = 1;
        else if (kind == kReverb) w[0] = w[1] = w[2] = w[3] = 1;
        else if (kind == kPitch) { w[0] = 1; w[1] = s.depth; }
        else w[0] = 1;
    }
    // level match, measured with tests/level.cpp so that no kind jumps out
    static float trim(int kind, const Settings& s)
    {
        // feedback builds level up, most of all on the flanger's resonances
        const float f = s.feedback;
        switch (kind)
        {
        case kChorus: return .92f * (1 - .15f * f);
        case kFlanger: return .84f * (1 - .55f * f * f);
        case kVibrato: return 1.0f * (1 - .2f * f * f);
        case kPitch: return 1.07f * (1 - .2f * f * f);
        case kTremolo: return 1.0f * (1 - .2f * f * f);
        case kRing: return 1.33f * (1 - .2f * f * f);
        case kDrive: return 1.12f * (1 - .3f * f);
        case kReverb: return 0.95f * (1 - .25f * f * f);
        }
        return 1.0f;
    }

    static int snapSemi(int st, int scale)
    {
        if (scale == sFree) return st;
        static const int sets[kScales][8] = {{0}, {0, -1}, {0, 7, -1}, {0, 2, 4, 5, 7, 9, 11, -1}, {0, 2, 3, 5, 7, 8, 10, -1}, {0, 2, 4, 7, 9, -1}};
        int best = st, bd = 1000;
        for (int o = -36; o <= 36; o += 12)
            for (int i = 0; i < 8 && sets[scale][i] >= 0; i++)
            {
                const int c = o + sets[scale][i], d = std::abs(c - st);
                if (d < bd) { bd = d; best = c; }
            }
        return best;
    }

    // ---- the rules ----------------------------------------------------------------------------------------------------
    Rule rule(const Settings& s, int kind, int k)
    {
        const float sr = rate_, ms = sr * .001f;
        Rule r;
        const float L = std::max(2.f, sizeMs(s.size)) * ms;
        const float O = overlapOf(s.density);
        r.len = L;
        r.period = std::max(.4f * ms, L / O);
        r.fbDelay = std::max(5.f * ms, L);
        r.shape = s.shape;
        const double hz = s.sync ? s.bpm / 60.0 / kDivQ[s.division] : double(lfoHz(s.rate));
        const float depth = s.depth;
        auto lfoAt = [&](double off) { return lfo_ + off + hz * (r.len * .5) / sr; };
        const float tw = float(6.283185307 * hz / sr);                 // radians per sample
        const float scat = s.scatter * (20.f * ms + 2.f * L);
        const float sOff = scat * rnd();
        switch (kind)
        {
        case kChorus:
        {
            static const float base[3] = {7.f, 11.5f, 17.f};
            const int v = k % 3;
            const float A = depth * 3.2f * ms;
            const float cents = (v - 1) * s.spread * 22.f;
            const float det = 1.f - std::pow(2.f, cents / 1200.f);
            const double ph = lfoAt(v / 3.0 + (v == 1 ? .04 : 0.0));
            const float a = float(6.283185307 * ph), b = a + 1.6f * s.width * (.4f + s.spread);
            r.dL = base[v] * ms + A * std::sin(a) + sOff; r.dR = base[v] * ms + A * std::sin(b) + sOff;
            r.slopeL = A * tw * std::cos(a) + det; r.slopeR = A * tw * std::cos(b) + det;
            r.pan = float(v - 1) * .5f * s.width;
            r.lin = true;
            break;
        }
        case kFlanger:
        {
            const double ph = lfoAt(0);
            auto sweep = [&](double p, float& d, float& slope) {
                const float a = float(6.283185307 * p);
                const float u = .5f - .5f * std::cos(a);
                const float base = .18f * ms;
                const float e = std::pow(45.f, depth * u);
                d = base * e + sOff;
                slope = base * e * std::log(45.f) * depth * .5f * std::sin(a) * tw;
            };
            sweep(ph, r.dL, r.slopeL);
            sweep(ph + .25 * s.spread * s.width, r.dR, r.slopeR);
            r.gMain = .72f; r.gDir = .72f;
            r.fbDelay = std::max(1.f, .5f * (r.dL + r.dR));
            break;
        }
        case kVibrato:
        {
            const float A = depth * depth * 6.f * ms;
            const float a = float(6.283185307 * lfoAt(0)), b = a + 2.2f * s.spread * s.width;
            r.dL = A + ms + A * std::sin(a) + sOff; r.dR = A + ms + A * std::sin(b) + sOff;
            r.slopeL = A * tw * std::cos(a); r.slopeR = A * tw * std::cos(b);
            break;
        }
        case kPitch:
        {
            int st = s.pitch;
            if (k == 1) st = -st;
            if (s.spread > 0 && s.scale != sFree) st += int(std::lround(rnd2() * s.spread * 12.f));
            st = std::max(-24, std::min(24, snapSemi(st, s.scale)));
            float cents = s.scale == sFree ? rnd2() * s.spread * s.spread * 60.f : 0.f;
            const float rate = std::pow(2.f, (st * 100.f + cents) / 1200.f);
            r.period = std::max(.4f * ms, r.len / std::max(2.f, O));      // two taps at least
            r.slopeL = r.slopeR = 1 - rate;
            const float need = std::max(0.f, rate - 1) * r.len;
            r.dL = r.dR = 1.5f * ms + need * .5f + std::max(0.f, 1 - rate) * r.len * .5f + sOff;
            if (k == 1) r.pan = .35f * s.width;
            else if (depth > 0) r.pan = -.35f * s.width * depth;
            break;
        }
        case kTremolo:
        {
            const double q = s.sync ? kDivQ[s.division] : 0;
            double per = s.sync ? 60.0 / s.bpm * q * sr : sr / tremHz(s.rate);
            if (s.sync && s.playing && s.ppqValid)
            {
                const double pos = (s.ppq + offset_ * s.bpm / 60.0 / sr) / q;
                double to = (std::floor(pos) + 1 - pos) * q * 60.0 / s.bpm * sr;
                if (to < .5 * per) to += per;
                per = to;
            }
            r.period = float(per);
            const float duty = .3f + .7f * std::min(1.f, s.density * .02f);
            const float over = 1.f + std::max(0.f, s.density - 50) * .012f;
            r.len = float(per) * duty * over;
            r.dL = r.dR = s.scatter * rnd() * (L + 100.f * ms);
            if (s.scatter > 0) r.period *= 1 + s.scatter * .5f * rnd2();
            r.trem = 1;
            r.fbDelay = std::max(5.f * ms, float(per));
            r.pan = s.spread * s.width * .6f * ((tremSide_ ^= 1) ? 1.f : -1.f);
            break;
        }
        case kRing:
        {
            const float f = ringHz(s.rate) * std::pow(2.f, s.spread * rnd2() * 1.5f);
            r.ringHz = clampf(f, 10.f, .42f * sr);
            r.ring = depth;
            r.dL = r.dR = sOff;
            r.pan = s.spread * s.width * rnd2() * .5f;
            break;
        }
        case kDrive:
        {
            const float a = float(6.283185307 * lfoAt(0));
            const float oct = s.spread * (2.4f * rnd2() + .8f * std::sin(a));
            r.drive = std::pow(10.f, depth * 34.f / 20.f) * std::pow(2.f, oct);
            r.dL = r.dR = sOff;
            r.pan = s.spread * s.width * rnd2() * .4f;
            break;
        }
        default:   // kReverb
        {
            r.period = std::max(.4f * ms, L / std::max(4.f, std::min(5.f, O)));
            r.lin = true;
            const float span = (45.f + 620.f * depth) * ms;
            const float base = 15.f * ms;
            r.dL = base + span * rnd() * (.25f + .75f * (k + 1) / 4.f) + sOff;
            r.dR = base + span * rnd() * (.25f + .75f * (4 - k) / 4.f) + sOff;
            const float wob = rnd2() * (.001f + s.spread * .012f) * (.3f + lfoHz(s.rate) * .15f);
            r.slopeL = wob; r.slopeR = -wob;
            r.fbSelf = .52f + .42f * depth;
            r.fbDelay = 31.f * ms;
            r.pan = (k & 1 ? .6f : -.6f) * s.width;
            r.coh = 1;
            break;
        }
        }
        return r;
    }

    // a new grain for stream k; returns the samples until the next one
    float spawn(const Settings& s, int k, float wa, float wb, float m, int offset)
    {
        offset_ = offset;
        const float sr = rate_, ms = sr * .001f;
        const float ga = (1 - m) * wa, gb = m * wb;
        const float t = gb / std::max(1e-6f, ga + gb);
        Rule r;
        if (t <= .0001f) r = rule(s, s.kindA, k);
        else if (t >= .9999f) r = rule(s, s.kindB, k);
        else { r = rule(s, s.kindA, k); const Rule b = rule(s, s.kindB, k); mixRule(r, b, t); }

        float period = r.period;
        if (s.scatter > 0) period *= std::max(.15f, 1 + s.scatter * 1.4f * rnd2());
        if (k == 0) period = std::max(.4f * ms, period);

        // feedback is the effect hearing itself: one figure for the whole cloud
        if (k == 0)
        {
            float fb = r.fbSelf + s.feedback * (.95f - r.fbSelf);
            if (s.bend) fb += s.bHowl * .35f;
            fbUse_ = clampf(fb, 0, .98f) * (r.trem > .5f ? .85f : 1.f);
            fbDel_ = std::max(2.f, r.fbDelay);
        }

        if (live_ >= kPool) return period;
        Grain* g = &grain_[live_];
        *g = Grain();
        g->slot = free_[live_];

        const int len = std::max(int(1.6f * ms), int(r.len + .5f));
        bool reverse = s.reverse > 0 && rnd() < s.reverse && r.trem < .5f;
        float dL = r.dL, dR = r.dR, slL = r.slopeL, slR = r.slopeR;
        float sign = 1;
        if (r.coh > .5f && rnd() < .5f * r.coh) sign = -1;
        if (s.bend)
        {
            if (s.bShuffle > 0 && rnd() < s.bShuffle) { const float j = rnd() * 400.f * ms; dL += j; dR += j; }
            if (s.bSour > 0) { const float d = rnd2() * s.bSour * .06f; slL += d; slR += d * .6f; }
            if (s.bDrag > 0) { const float d = s.bDrag * (.12f + .25f * rnd()); slL += d; slR += d; }
            if (s.bInvert > 0 && rnd() < s.bInvert * .7f) { reverse = true; sign = -sign; }
        }
        // read positions at birth: delay is given at the grain's middle
        const float half = .5f * len;
        float d0L, d0R;
        double rateL, rateR;
        if (reverse)
        {
            rateL = -(1.0 - slL); rateR = -(1.0 - slR);
            d0L = std::max(2.f, dL); d0R = std::max(2.f, dR);
            rateL = std::min(rateL, -.25); rateR = std::min(rateR, -.25);
        }
        else
        {
            rateL = 1.0 - slL; rateR = 1.0 - slR;
            d0L = dL - slL * half; d0R = dR - slR * half;
            // a grain may never overtake the tape
            auto fit = [&](float d0, double rate) {
                const float need = float(std::max(0.0, rate - 1.0)) * len;
                if (need > 0 && d0 < need + 3) return need + 3;
                if (rate == 1.0 && d0 < 2) return std::floor(std::max(0.f, d0));   // between samples this close it would read unwritten tape
                if (rate == 1.0) return std::max(0.f, std::floor(d0 + .5f) >= 0 && std::fabs(d0 - std::floor(d0 + .5f)) < .001f ? std::floor(d0 + .5f) : d0);
                return std::max(3.f, d0);
            };
            d0L = fit(d0L, rateL); d0R = fit(d0R, rateR);
        }
        const double head = double(head_);
        if (writeG_ < 1)
        {
            // frozen: draw from the last moments held on the tape, each grain a fresh spot
            const float region = std::min(float(kFreezeTape - 8), std::max(220.f * ms, 2.f * len));
            const float extra = float(std::max(0.0, std::max(rateL, rateR))) * len + rnd() * region * (1 - writeG_);
            d0L += extra; d0R += extra;
        }
        d0L = std::min(d0L, float(kBuf - 70000)); d0R = std::min(d0R, float(kBuf - 70000));

        // pitch: line the new grain up with the one before, or steady notes go out of tune
        const bool align = !reverse && std::fabs(slL) > .02f && r.drive <= 0 && r.coh < .5f && writeG_ >= 1 && lastValid_[k] && s.scatter < .35f
                           && (s.kindA == kPitch || s.kindB == kPitch);
        if (align)
        {
            const double prev = lastPos_[k] + lastRate_[k] * double(sampleCount() - lastBorn_[k]);
            const float off = bestOffset(head - d0L, prev, int(std::min(22.f * ms, len * .8f)));
            d0L += off; d0R += off;
        }
        if (s.bend && s.bStuck > 0)
        {
            if (stuckPos_[k] > 0 && rnd() < s.bStuck && head - stuckPos_[k] < kBuf / 2) { d0L = d0R = float(head - stuckPos_[k]); }
            else stuckPos_[k] = head - d0L;
        }

        g->pos = fix(head - d0L); g->posR = fix(head - d0R);
        g->dpos = fix(rateL); g->dposR = fix(rateR);
        g->direct = fix(head - (s.scatter > 0 ? std::floor(s.scatter * rnd() * 30.f * ms) : 0.f));
        if (writeG_ < 1) g->direct = fix(head - std::floor(rnd() * 200.f * ms + len));
        lastPos_[k] = head - d0L; lastRate_[k] = rateL; lastBorn_[k] = sampleCount(); lastValid_[k] = true;
        if (k == 0) latencyMs = dL / ms;
        g->len = len; g->left = len; g->age = .5f; g->inv = 1.f / float(len); g->stream = k;
        // window: flat top .. Hann .. struck
        const float sh = clampf(r.shape, 0, 1) * 2;
        g->shapeA = sh >= 1 ? 1 : 0;
        g->shapeB = sh >= 1 ? sh - 1 : sh;
        g->gMain = r.gMain; g->gDir = r.gDir; g->sign = sign;
        {
            const float* const wa = win_[g->shapeA];
            const float* const wb = win_[g->shapeA + 1];
            float* const wt = gwin_[g->slot];
            for (int i = 0; i < kWin + 2; i++) wt[i] = wa[i] + g->shapeB * (wb[i] - wa[i]);
        }
        g->trem = k == 0 ? r.trem : 0;
        if (s.bend && s.bHole > 0 && rnd() < s.bHole * .8f) g->gMain = g->gDir = 0;
        const float pan = clampf(r.pan + (s.scatter > 0 ? s.scatter * s.width * rnd2() * .7f : 0.f), -1, 1);
        g->gL = std::min(1.35f, 1 - pan * .6f); g->gR = std::min(1.35f, 1 + pan * .6f);
        g->ring = r.ring;
        if (r.ring > 0)
        {
            const float f = r.ringHz;
            const float w = 6.2831853f * f / sr;
            g->cw = std::cos(w); g->sw = std::sin(w);
            // spread 0: every grain stays on one common carrier; spread up: its own phase
            const float ph = 6.2831853f * (float(carrier_) + s.spread * rnd());
            g->rc = std::cos(ph); g->rs = std::sin(ph);
            const float ph2 = ph + 1.5707963f * std::min(1.f, s.width) * s.spread;
            g->rrc = std::cos(ph2); g->rrs = std::sin(ph2);
        }
        g->drive = r.drive;
        if (r.drive > 0)
        {
            const float rms = std::sqrt(std::max(1e-6f, env_));
            const float u = clampf(rms * 1.414f * r.drive, .01f, 100.f);
            g->comp = clampf(rms / drvRms(u), 0.f, 1.f / r.drive * 1.2f + .9f);
            g->x1L = g->drive * read(buf_[0], double(g->pos) / 4294967296.0); g->F1L = std::sqrt(1 + g->x1L * g->x1L);
            g->x1R = g->drive * read(buf_[1], double(g->posR) / 4294967296.0); g->F1R = std::sqrt(1 + g->x1R * g->x1R);
        }
        if (k == 0 && r.trem > 0)
        {
            // make up the level the dips take away
            const float mw = g->shapeA == 0 ? lerpf(.9f, .5f, g->shapeB) : lerpf(.5f, .26f, g->shapeB);
            const float mw2 = g->shapeA == 0 ? lerpf(.86f, .375f, g->shapeB) : lerpf(.375f, .17f, g->shapeB);
            const float duty = clampf(len / std::max(1.f, r.period), 0, 1);
            const float d = s.depth, e1 = mw * duty, e2 = mw2 * duty;
            const float msq = (1 - d) * (1 - d) + 2 * d * (1 - d) * e1 + d * d * e2;
            tremComp_ = clampf(std::pow(std::max(.08f, msq), -.35f), 1.f, 1.6f);
        }
        g->lin = r.lin;
        live_++;
        spawned++;
        return period;
    }

    // the delay offset (0..span) whose stretch looks most like what the previous grain is reading
    float bestOffset(double base, double prev, int span) const
    {
        if (span < 32) return 0;
        constexpr int N = 96, step = 3;
        const int64_t head = head_;
        const int64_t b = int64_t(base), p = int64_t(std::min(prev, double(head - 2)));
        float ref[N];
        for (int j = 0; j < N; j++) ref[j] = mono_[size_t((p - j * step) & kMask)];
        float best = -1e30f;
        int at = 0;
        auto score = [&](int o) {
            float c = 0, e = 1e-9f;
            for (int j = 0; j < N; j++) { const float v = mono_[size_t((b - o - j * step) & kMask)]; c += v * ref[j]; e += v * v; }
            return c / std::sqrt(e);
        };
        for (int o = 0; o < span; o += 4) { const float v = score(o); if (v > best) { best = v; at = o; } }
        const int from = std::max(0, at - 3), to = at + 3;
        for (int o = from; o <= to; o++) { const float v = score(o); if (v > best) { best = v; at = o; } }
        // keep the fraction the previous grain was at
        return float(at) - float(prev - std::floor(prev)) * 1.f;
    }

    int64_t sampleCount() const { return head_; }

    float rate_ = 44100;
    std::vector<float> buf_[2], wet_[2], mono_;
    Grain grain_[kPool];
    int live_ = 0, free_[kPool] = {};
    float win_[3][kWin + 2] = {};
    float gwin_[kPool][kWin + 2] = {};      // each grain its own window, blended once at birth
    float drv_[kDrv + 2] = {};
    int64_t head_ = kBuf, wetHead_ = kBuf;
    float count_[kStreams] = {}, sg_[kStreams] = {}, coh_[kStreams] = {};
    double lastPos_[kStreams] = {}, lastPosR_[kStreams] = {}, lastRate_[kStreams] = {}, stuckPos_[kStreams] = {};
    int64_t lastBorn_[kStreams] = {};
    bool lastValid_[kStreams] = {};
    double lfo_ = 0, carrier_ = 0;
    float size_ = 56, dens_ = 50;
    float env_ = 0, trem_ = 0, depth_ = .5f, trim_ = 1, pw_ = 1, morph_ = 0, writeG_ = 1, fbS_ = 0, tremComp_ = 1;
    float sg1_[kStreams] = {}, pw1_ = 1, trim1_ = 1;
    float fbUse_ = 0, fbDel_ = 2000, fbNow_ = 0, fbAt_ = 2000, fbTo_ = 2000, fbX_ = 1, bk_ = 0, ba_ = 0, compNow_ = 1;
    float dry1_ = 1, wet1_ = 0, level1_ = 1, gLo1_ = 1, gHi1_ = 1, width1_ = 1;
    float dry_ = 1, wet_g_ = 0, level_ = 1, gLo_ = 1, gHi_ = 1, width_ = 1;
    float lo1_[2] = {}, lo2_[2] = {}, tl_[2] = {}, dcx_[2] = {}, dcy_[2] = {}, damp_[2] = {}, rumble_[2] = {};
    bool snap_ = true;
    std::atomic<bool> restart_{false};
    int offset_ = 0, tremSide_ = 0;
    uint32_t seed_ = 22222;
};

}  // namespace gz
