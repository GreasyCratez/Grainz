// Grainz - chorus, flanger, vibrato, pitch, tremolo, ring, drive and reverb, all made of grains (gz_engine.h).
//
// in -> (lows held back) -> grain buffer <- Feedback (the effect hears itself one grain later)
//    -> a grain is made by the rule of Kind A, Kind B or a blend of both rules (Morph) -> Tone, Width -> Mix, Output
//
// This file is the front panel: parameters, value texts, programs and the clock.
// MIT, (c) 2026 GreasyCratez.
#include "mpc_plugin.h"
#include "gc_preset_report.h"
#include "gz_engine.h"

#include <cstdio>
#include <initializer_list>
#include <utility>

namespace {
// Order and ids are permanent once released.
enum P { pLevel, pKindA, pKindB, pMorph, pMix, pDepth, pRate, pSize, pDensity, pSpread, pScatter, pShape, pFeedback, pTone,
         pBass, pFreeze, pOn, pSync, pDiv, pPitch, pScale, pReverse, pWidth,
         bShuffle, bSour, bDrag, bStuck, bHole, bHowl, bInvert, bBend, kCount };
const char* const kKindNames[gz::kKinds] = {"Chorus", "Flanger", "Vibrato", "Pitch", "Tremolo", "Ring", "Drive", "Reverb"};
const char* const kScaleNames[gz::kScales] = {"Free", "Octaves", "Fifths", "Major", "Minor", "Penta"};
}

class Grainz : public mpc::Plugin
{
    static mpc::PluginInfo infoForHost()
    {
        mpc::PluginInfo i;
        i.name = "Grainz"; i.vendor = "GreasyCratez";
        i.uniqueId = MPC_FOURCC('G', 'n', 'f', 'x');
        i.version = 1000; i.isInstrument = false;
        i.numInputs = i.numOutputs = 2; i.tailSamples = 44100 * 20;
        return i;
    }

public:
    gz::Engine engine;                     // public: the tests look at what it did
    gz::Settings last;

    Grainz() : mpc::Plugin(infoForHost())
    {
        const std::vector<std::string> kinds(kKindNames, kKindNames + gz::kKinds);
        std::vector<std::string> divs, scales(kScaleNames, kScaleNames + gz::kScales);
        for (int i = 0; i < gz::kDivs; i++) divs.push_back(gz::divName(i));
        addParam(mpc::floatParam("level", "Output", -24, 12, 0, "", 1));             // harmless when the host nudges it
        addParam(mpc::choiceParam("kind_a", "Kind A", kinds, gz::kChorus));
        addParam(mpc::choiceParam("kind_b", "Kind B", kinds, gz::kReverb));
        addParam(mpc::floatParam("morph", "Morph", 0, 100, 0, "", 1));
        addParam(mpc::floatParam("mix", "Mix", 0, 100, 50, "", 1));
        addParam(mpc::floatParam("depth", "Depth", 0, 100, 50, "", 1));
        addParam(mpc::floatParam("rate", "Rate", 0, 100, 35, "", 1));
        addParam(mpc::floatParam("size", "Size", 0, 100, 56, "", 1));
        addParam(mpc::floatParam("density", "Density", 0, 100, 50, "", 1));
        addParam(mpc::floatParam("spread", "Spread", 0, 100, 20, "", 1));
        addParam(mpc::floatParam("scatter", "Scatter", 0, 100, 0, "", 1));
        addParam(mpc::floatParam("shape", "Shape", 0, 100, 50, "", 1));
        addParam(mpc::floatParam("feedback", "Feedback", 0, 100, 0, "", 1));
        addParam(mpc::floatParam("tone", "Tone", 0, 100, 50, "", 1));
        addParam(mpc::floatParam("bass", "Bass Keep", 0, 100, 0, "", 1));
        addParam(mpc::boolParam("freeze", "Freeze", false));
        addParam(mpc::boolParam("on", "Engage", true));
        addParam(mpc::boolParam("sync", "Sync", false));
        addParam(mpc::choiceParam("division", "Division", divs, 2));
        addParam(mpc::intParam("pitch", "Pitch", -24, 24, 12, ""));
        addParam(mpc::choiceParam("scale", "Scale", scales, gz::sFree));
        addParam(mpc::floatParam("reverse", "Reverse", 0, 100, 0, "", 1));
        addParam(mpc::floatParam("width", "Width", 0, 200, 100, "", 0));
        static const char* const kBid[7] = {"b_shuffle", "b_sour", "b_drag", "b_stuck", "b_hole", "b_howl", "b_invert"};
        static const char* const kBn[7] = {"Shuffle", "Sour", "Drag", "Stuck", "Holes", "Howl", "Invert"};
        for (int k = 0; k < 7; k++) addParam(mpc::intParam(kBid[k], kBn[k], 0, 100, 0, ""));
        addParam(mpc::boolParam("b_bend", "Bend", false));
        programs();
    }

    void prepare(double rate, int) override { engine.prepare(float(rate > 0 ? rate : 44100)); }
    // reset() is deliberately not overridden: the framework calls it after every preset pick.

    // which kind the panel is mostly playing, for the words in the value windows
    int leadKind() const { return getInt(get(pMorph) > 50 ? pKindB : pKindA); }

    bool formatValue(int i, float v, std::string& out) override
    {
        char s[32];
        const int n = int(std::floor(v + .5f));
        switch (i)
        {
        case pLevel: std::snprintf(s, sizeof s, v > .04f ? "+%.1f dB" : v < -.04f ? "%.1f dB" : "0.0 dB", double(v)); break;
        case pMorph:
            if (n <= 0) std::snprintf(s, sizeof s, "All A"); else if (n >= 100) std::snprintf(s, sizeof s, "All B");
            else std::snprintf(s, sizeof s, "%d %%", n);
            break;
        case pRate:
        {
            const int k = leadKind();
            if (getInt(pSync) && k != gz::kRing) std::snprintf(s, sizeof s, "%s", gz::divName(getInt(pDiv)));
            else if (k == gz::kRing) std::snprintf(s, sizeof s, "%.0f Hz", double(gz::ringHz(v)));
            else if (k == gz::kTremolo) std::snprintf(s, sizeof s, "%.1f Hz", double(gz::tremHz(v)));
            else std::snprintf(s, sizeof s, "%.2f Hz", double(gz::lfoHz(v)));
            break;
        }
        case pSize:
        {
            const float ms = gz::sizeMs(v);
            std::snprintf(s, sizeof s, ms < 10 ? "%.1f ms" : "%.0f ms", double(ms));
            break;
        }
        case pDensity: std::snprintf(s, sizeof s, "x %.1f", double(gz::overlapOf(v))); break;
        case pShape:
            std::snprintf(s, sizeof s, "%s", n < 20 ? "Square" : n < 40 ? "Firm" : n <= 60 ? "Round" : n <= 80 ? "Sharp" : "Struck");
            break;
        case pTone:
            if (n == 50) std::snprintf(s, sizeof s, "Flat");
            else std::snprintf(s, sizeof s, n < 50 ? "Dark %d" : "Bright %d", std::abs(n - 50) * 2);
            break;
        case pBass:
            if (v <= 0) std::snprintf(s, sizeof s, "Off"); else std::snprintf(s, sizeof s, "%.0f Hz", double(gz::bassHz(v)));
            break;
        case pPitch: std::snprintf(s, sizeof s, n > 0 ? "+%d st" : "%d st", n); break;
        case pKindA: case pKindB: case pDiv: case pScale: case pFreeze: case pOn: case pSync: case bBend: return false;
        default: std::snprintf(s, sizeof s, "%d %%", n);
        }
        out = s;
        return true;
    }

    void process(mpc::ProcessContext& ctx) override
    {
        const int n = ctx.numFrames;
        if (n <= 0 || ctx.numOutputs < 1 || !ctx.outputs) return;
        gz::Settings s;
        auto pc = [&](int i) { return gz::clampf(get(i) * .01f, 0, 1); };
        s.level = get(pLevel) == 0.f ? 1.f : std::pow(10.f, get(pLevel) * .05f);
        s.kindA = getInt(pKindA); s.kindB = getInt(pKindB);
        s.morph = pc(pMorph); s.mix = pc(pMix); s.depth = pc(pDepth);
        s.rate = get(pRate); s.size = get(pSize); s.density = get(pDensity);
        s.spread = pc(pSpread); s.scatter = pc(pScatter); s.shape = pc(pShape); s.feedback = pc(pFeedback);
        s.tone = pc(pTone); s.bass = get(pBass); s.freeze = get(pFreeze) > .5f; s.engage = get(pOn) > .5f;
        s.sync = get(pSync) > .5f; s.division = getInt(pDiv); s.pitch = getInt(pPitch); s.scale = getInt(pScale);
        s.reverse = pc(pReverse); s.width = gz::clampf(get(pWidth) * .01f, 0, 2);
        const auto& t = ctx.transport;
        const bool tempo = t.valid && t.tempoValid && t.bpm >= 20 && t.bpm <= 400;
        s.bpm = tempo ? t.bpm : 120.0;
        s.playing = tempo && t.playing; s.ppqValid = tempo && t.ppqValid; s.ppq = t.ppqPos;
        s.bend = get(bBend) > .5f;
        if (s.bend)
        {
            s.bShuffle = pc(bShuffle); s.bSour = pc(bSour); s.bDrag = pc(bDrag); s.bStuck = pc(bStuck);
            s.bHole = pc(bHole); s.bHowl = pc(bHowl); s.bInvert = pc(bInvert);
        }
        last = s;

        // In-place buffers are fine: every frame is read before it is written.
        const float* in[2] = {nullptr, nullptr};
        for (int c = 0; c < 2; c++) if (ctx.inputs && ctx.numInputs > 0) in[c] = ctx.inputs[std::min(c, ctx.numInputs - 1)];
        float zero[64] = {}, spare[64];
        for (int at = 0; at < n;)
        {
            const int k = std::min(n - at, 64);
            gz::Settings part = s;
            part.ppq = s.ppq + at * s.bpm / 60.0 / (ctx.sampleRate > 0 ? ctx.sampleRate : 44100.0);
            engine.process(part, in[0] ? in[0] + at : zero, in[1] ? in[1] + at : zero, ctx.outputs[0] + at,
                           ctx.numOutputs > 1 && ctx.outputs[1] ? ctx.outputs[1] + at : spare, k);
            at += k;
        }
    }

private:
    using Set = std::initializer_list<std::pair<int, float>>;
    void prog(const char* name, Set set)
    {
        std::vector<float> v((size_t)kCount, 0.f);
        for (int i = 0; i < kCount; i++) v[(size_t)i] = param(i).toPlain(getNormalised(i));
        for (auto& p : set) v[(size_t)p.first] = p.second;
        addProgram(name, v);
    }
    static float sz(float ms) { return 100.f * std::log(ms / 2.f) / std::log(125.f); }     // Size knob for a length in ms
    void programs()
    {
        using namespace gz;
        auto K = [](int k) { return float(k); };
        // program 0 works with the six Knob FX controls alone
        prog("Init", {});
        // chorus
        prog("Warm Glaze", {{pBass, 30}, {pKindA, K(kChorus)}, {pDepth, 55}, {pRate, 30}, {pSize, sz(35)}, {pTone, 44}});
        prog("Sand Choir", {{pLevel, -1}, {pKindA, K(kChorus)}, {pDepth, 75}, {pRate, 42}, {pSize, sz(60)}, {pSpread, 45}, {pWidth, 160}, {pBass, 25}});
        prog("Twelve Strings", {{pBass, 35}, {pKindA, K(kChorus)}, {pDepth, 30}, {pRate, 55}, {pSize, sz(20)}, {pSpread, 55}, {pTone, 62}});
        // flanger
        prog("Rake Sweep", {{pKindA, K(kFlanger)}, {pDepth, 70}, {pRate, 22}, {pFeedback, 55}, {pMix, 100}, {pSize, sz(20)}});
        prog("Jet Furrow", {{pKindA, K(kFlanger)}, {pDepth, 90}, {pRate, 12}, {pFeedback, 82}, {pMix, 100}, {pSpread, 50}, {pSize, sz(15)}});
        prog("Stone Ring", {{pLevel, -1.5f}, {pKindA, K(kFlanger)}, {pDepth, 20}, {pRate, 35}, {pFeedback, 88}, {pMix, 80}, {pSize, sz(10)}});
        // vibrato
        prog("Potter Wheel", {{pKindA, K(kVibrato)}, {pDepth, 38}, {pRate, 88}, {pMix, 100}, {pSize, sz(25)}, {pSpread, 0}});
        prog("Seasick Kiln", {{pKindA, K(kVibrato)}, {pDepth, 65}, {pRate, 55}, {pMix, 100}, {pSize, sz(30)}, {pSpread, 35}});
        prog("Step Pottery", {{pKindA, K(kVibrato)}, {pDepth, 60}, {pRate, 76}, {pMix, 100}, {pSize, sz(140)}, {pDensity, 50}});
        // pitch
        prog("Octave Up", {{pKindA, K(kPitch)}, {pPitch, 12}, {pDepth, 0}, {pSize, sz(45)}, {pSpread, 5}});
        prog("Under Floor", {{pKindA, K(kPitch)}, {pPitch, -12}, {pDepth, 0}, {pSize, sz(70)}, {pSpread, 5}});
        prog("Fifth Brother", {{pKindA, K(kPitch)}, {pPitch, 7}, {pDepth, 55}, {pSize, sz(50)}, {pMix, 45}});
        prog("Penta Dust", {{pKindA, K(kPitch)}, {pScale, K(sPenta)}, {pPitch, 7}, {pSpread, 70}, {pDepth, 40}, {pSize, sz(110)}, {pScatter, 20}, {pFeedback, 35}});
        prog("Rising Steps", {{pKindA, K(kPitch)}, {pPitch, 5}, {pDepth, 0}, {pSize, sz(160)}, {pFeedback, 68}, {pMix, 45}});
        // tremolo
        prog("Slow Breath", {{pKindA, K(kTremolo)}, {pDepth, 75}, {pRate, 45}, {pMix, 100}, {pSpread, 0}});
        prog("Square Chop", {{pKindA, K(kTremolo)}, {pDepth, 100}, {pSync, 1}, {pDiv, 6}, {pShape, 0}, {pDensity, 38}, {pMix, 100}, {pSpread, 0}});
        prog("Struck Pulse", {{pKindA, K(kTremolo)}, {pDepth, 95}, {pSync, 1}, {pDiv, 4}, {pShape, 100}, {pMix, 100}, {pSpread, 0}});
        prog("Ping Pot", {{pKindA, K(kTremolo)}, {pDepth, 90}, {pSync, 1}, {pDiv, 4}, {pSpread, 100}, {pMix, 100}, {pWidth, 150}});
        // ring
        prog("Temple Bowl", {{pKindA, K(kRing)}, {pDepth, 60}, {pRate, 62}, {pSpread, 0}, {pMix, 55}});
        prog("Low Growl", {{pKindA, K(kRing)}, {pDepth, 80}, {pRate, 24}, {pSpread, 8}, {pMix, 60}, {pTone, 40}});
        prog("Glass Insects", {{pKindA, K(kRing)}, {pDepth, 85}, {pRate, 74}, {pSpread, 85}, {pSize, sz(30)}, {pScatter, 35}, {pMix, 55}});
        // drive
        prog("Fired Clay", {{pKindA, K(kDrive)}, {pDepth, 55}, {pMix, 100}, {pSpread, 15}, {pTone, 42}});
        prog("Flutter Grit", {{pKindA, K(kDrive)}, {pDepth, 75}, {pMix, 100}, {pSpread, 70}, {pSize, sz(12)}, {pRate, 70}});
        prog("Cracked Crock", {{pKindA, K(kDrive)}, {pDepth, 90}, {pMix, 85}, {pSpread, 90}, {pSize, sz(80)}, {pScatter, 30}, {pTone, 38}, {pBass, 30}});
        // reverb
        prog("Dry Well", {{pKindA, K(kReverb)}, {pDepth, 25}, {pSize, sz(45)}, {pDensity, 70}, {pMix, 30}});
        prog("Dune Hall", {{pKindA, K(kReverb)}, {pDepth, 65}, {pSize, sz(90)}, {pDensity, 75}, {pMix, 40}, {pSpread, 25}});
        prog("Endless Beach", {{pLevel, -1.5f}, {pKindA, K(kReverb)}, {pDepth, 95}, {pSize, sz(200)}, {pDensity, 75}, {pMix, 50}, {pFeedback, 55}, {pTone, 42}, {pBass, 20}});
        // blends
        prog("Chorus Into Cloud", {{pKindA, K(kChorus)}, {pKindB, K(kReverb)}, {pMorph, 45}, {pDepth, 60}, {pSize, sz(70)}, {pDensity, 65}, {pMix, 45}});
        prog("Wobble Drive", {{pKindA, K(kVibrato)}, {pKindB, K(kDrive)}, {pMorph, 55}, {pDepth, 50}, {pRate, 70}, {pMix, 85}});
        prog("Metal Tide", {{pKindA, K(kFlanger)}, {pKindB, K(kRing)}, {pMorph, 40}, {pDepth, 65}, {pRate, 40}, {pFeedback, 50}, {pMix, 80}});
        prog("Pulsing Octave", {{pKindA, K(kPitch)}, {pKindB, K(kTremolo)}, {pMorph, 50}, {pDepth, 55}, {pSync, 1}, {pDiv, 4}, {pMix, 55}});
        // falling apart
        prog("Spilled Jar", {{pKindA, K(kChorus)}, {pSize, sz(160)}, {pScatter, 75}, {pDensity, 30}, {pReverse, 35}, {pSpread, 60}, {pFeedback, 30}});
        prog("Backwards Sand", {{pKindA, K(kPitch)}, {pPitch, 0}, {pDepth, 0}, {pReverse, 100}, {pSize, sz(220)}, {pSpread, 0}, {pMix, 55}});
        prog("Hourglass", {{pKindA, K(kPitch)}, {pPitch, -5}, {pKindB, K(kReverb)}, {pMorph, 60}, {pScatter, 50}, {pSize, sz(180)}, {pDensity, 40}, {pFeedback, 45}});
        // bent
        prog("Bent: Dropped Pot", {{bBend, 1}, {bShuffle, 80}, {bHole, 45}, {pSize, sz(60)}, {pDepth, 60}});
        prog("Bent: Sour Clay", {{pBass, 30}, {bBend, 1}, {bSour, 75}, {bDrag, 30}, {pDepth, 40}});
        prog("Bent: Stuck Grain", {{bBend, 1}, {bStuck, 85}, {pSize, sz(90)}, {pDensity, 40}, {pMix, 70}});
        prog("Bent: Howling Kiln", {{pLevel, -3}, {bBend, 1}, {bHowl, 75}, {bInvert, 50}, {pKindA, K(kReverb)}, {pDepth, 60}, {pMix, 45}});
    }
};
#ifndef GRAINZ_NO_ENTRY
GC_PLUGIN_ENTRY(Grainz)
#endif
