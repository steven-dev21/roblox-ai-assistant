"""Realistic sound design pass for the Shadow Horde episode.
ElevenLabs supplies raw material; everything else (slicing, layering, variation,
distance, panning, reverb, compression) is done here in numpy."""
import json, wave, glob, os
import numpy as np

# --- asset loading: audio lives in video-studio/audio as FLAC, decoded with ffmpeg ---
import os as _os, sys as _sys, subprocess as _sp, glob as _glob
AUDIO = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', '..', 'audio')
EVENTS = _sys.argv[1] if len(_sys.argv) > 1 else 'events.json'
OUTWAV = _sys.argv[2] if len(_sys.argv) > 2 else 'final.wav'


def _decode(p):
    q = _os.path.join(AUDIO, p)
    if not _os.path.exists(q) and q.endswith('.wav'): q = q[:-4] + '.flac'
    raw = _sp.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', q, '-f', 'f32le', '-ac', '2', '-ar', '44100', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, '<f4').astype(float).reshape(-1, 2)


def rd(p, norm=True):
    a = _decode(p)
    return a / (np.max(np.abs(a)) + 1e-9) if norm else a


def aglob(pattern):
    hits = _glob.glob(_os.path.join(AUDIO, pattern.replace('.wav', '.flac')))
    return [_os.path.relpath(h, AUDIO) for h in hits]

SR = 44100
rng = np.random.default_rng(11)
ev = json.load(open(EVENTS))
DUR = ev['duration']; N = int(DUR * SR)
KO, POWER, FIGHT, BPM = ev['ko'], ev['power'], ev['fight'], ev['bpm']


# ---------------- io / dsp ----------------
def mono(x): return x.mean(1)


def fft_filter(x, lo=None, hi=None, slope=0.25):
    """Smooth spectral band filter (lo/hi in Hz). Works on (n,2)."""
    n = len(x); f = np.fft.rfftfreq(n, 1 / SR); m = np.ones_like(f)
    if hi: m *= 1 / (1 + (f / hi) ** (2 / slope * 0.5))
    if lo: m *= 1 / (1 + (lo / np.maximum(f, 1)) ** (2 / slope * 0.5))
    X = np.fft.rfft(x, axis=0) * m[:, None]
    return np.fft.irfft(X, n, axis=0)


def pitch(x, ratio):
    if abs(ratio - 1) < 1e-3: return x
    n = int(len(x) / ratio); idx = np.arange(n) * ratio
    return np.stack([np.interp(idx, np.arange(len(x)), x[:, c]) for c in range(2)], 1)


def pan_eq(x, p):  # equal-power pan, p in [-1, 1]
    a = (p + 1) * np.pi / 4
    m = mono(x)
    return np.stack([m * np.cos(a) * 1.41, m * np.sin(a) * 1.41], 1) * 0.5 + x * 0.5 * np.array([np.cos(a), np.sin(a)]) * 1.41


def env_follow(m, win):
    k = np.ones(win) / win
    return np.sqrt(np.convolve(m * m, k, 'same') + 1e-12)


def compress(x, thr_db=-18, ratio=3.0, win_ms=12, smooth_ms=60):
    e = env_follow(mono(x), int(SR * win_ms / 1000))
    lvl = 20 * np.log10(e + 1e-9)
    gr = np.minimum(0, (thr_db - lvl) * (1 - 1 / ratio))
    k = int(SR * smooth_ms / 1000); gr = np.convolve(gr, np.ones(k) / k, 'same')
    return x * (10 ** (gr / 20))[:, None]


def make_ir(length=1.6, decay=0.42, seed=1):
    n = int(length * SR); t = np.arange(n) / SR; r = np.random.default_rng(seed)
    ir = np.zeros((n, 2))
    for c in range(2):
        noise = r.standard_normal(n)
        bright = noise * np.exp(-t / (decay * 0.5))
        dark = fft_filter(noise[:, None].repeat(2, 1), hi=2500)[:, 0] * np.exp(-t / decay)
        ir[:, c] = 0.4 * bright + dark
        for d, g in [(0.011, 0.7), (0.019, 0.5), (0.029, 0.45), (0.041, 0.35), (0.057, 0.3)]:  # early reflections
            ir[int((d + 0.003 * c) * SR), c] += g * (1 if r.random() > 0.5 else -1)
    ir[:int(0.004 * SR)] = 0
    return ir / np.sqrt((ir ** 2).sum(0).mean())


def convolve(x, ir):
    n = len(x) + len(ir); nf = 1 << (n - 1).bit_length()
    X = np.fft.rfft(x, nf, axis=0); I = np.fft.rfft(ir, nf, axis=0)
    return np.fft.irfft(X * I, nf, axis=0)[:len(x)]


def fade(v, fin=0.003, fout=0.02):
    v = v.copy(); a, b = int(fin * SR), int(fout * SR)
    if a and a < len(v): v[:a] *= np.linspace(0, 1, a)[:, None]
    if b and b < len(v): v[-b:] *= np.linspace(1, 0, b)[:, None]
    return v


# ---------------- buses ----------------
B = {k: np.zeros((N, 2)) for k in ['bed', 'sfx', 'vo', 'eff', 'send']}


def place(bus, sig, t, gain=1.0, length=None, fin=0.003, fout=0.02, pan=0.0, send=0.0, dist=0.0, var=0.0):
    v = sig if length is None else sig[:int(length * SR)]
    if var: v = pitch(v, 1 + rng.uniform(-var, var))
    if dist > 0: v = fft_filter(v, hi=lerp(16000, 2800, dist))
    v = fade(v, fin, fout)
    if pan: v = pan_eq(v, pan)
    i = int(t * SR)
    if i < 0: v = v[-i:]; i = 0
    j = min(N, i + len(v)); B[bus][i:j] += v[:j - i] * gain
    if send: B['send'][i:j] += v[:j - i] * gain * send


def lerp(a, b, u): return a + (b - a) * u


def loop(sig, length, xf=0.6):
    out = np.zeros((int(length * SR), 2)); x = int(xf * SR); pos = 0; ramp = np.linspace(0, 1, x)[:, None]
    while pos < len(out):
        s = sig.copy(); s[:x] *= ramp; s[-x:] *= ramp[::-1]
        j = min(len(out), pos + len(s)); out[pos:j] += s[:j - pos]; pos += len(s) - x
    return out


# ---------------- grunt slicing ----------------
def slice_takes(paths, min_len=0.09, max_len=0.95):
    clips = []
    for p in paths:
        x = rd(p); m = np.abs(mono(x))
        e = np.convolve(m, np.ones(441) / 441, 'same'); thr = e.max() * 0.07
        on = e > thr; i = 0; n = len(on)
        while i < n:
            if on[i]:
                j = i
                while j < n and (on[j] or (j + 2600 < n and on[j:j + 2600].any())): j += 1
                a, b = max(0, i - int(0.02 * SR)), min(n, j + int(0.06 * SR))
                if min_len <= (b - a) / SR <= max_len: clips.append(fade(x[a:b] / (np.max(np.abs(x[a:b])) + 1e-9), 0.004, 0.05))
                i = j
            else: i += 1
    return clips


G = {
    'rage': slice_takes(sorted(aglob('ep2b/rage_eff_*.wav')) + ['ep2/rage_grunt_0.wav', 'ep2/rage_grunt_1.wav', 'ep2/rage_grunt_2.wav']),
    'ego': slice_takes(sorted(aglob('ep2b/ego_eff_*.wav')) + sorted(aglob('ep2/ego_hyah_*.wav'))),
    'conf': slice_takes(sorted(aglob('ep2b/conf_eff_*.wav')) + sorted(aglob('ep2/conf_hah_*.wav'))),
    'inst': slice_takes(sorted(aglob('ep2/inst_hff_*.wav')), min_len=0.08),
}
PAIN = {
    'rage': slice_takes(sorted(aglob('ep2b/rage_pain_*.wav'))),
    'ego': slice_takes(sorted(aglob('ep2b/ego_pain_*.wav'))),
    'conf': slice_takes(sorted(aglob('ep2b/conf_pain_*.wav'))),
}
print({k: len(v) for k, v in G.items()}, {k: len(v) for k, v in PAIN.items()})
_last = {}


def pick(pool, key):
    k = len(pool); i = int(rng.integers(k))
    if k > 1 and _last.get(key) == i: i = (i + 1) % k
    _last[key] = i; return pool[i]


# ---------------- self-made layers ----------------
def sub_thump(f0=95, f1=42, d=0.16, amp=1.0):
    n = int(d * SR); t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t * 35)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.055) * amp
    return np.stack([s, s], 1)


def transient(d=0.012, lo=2500):
    n = int(d * SR); s = rng.standard_normal((n, 2)) * np.exp(-np.arange(n) / SR / 0.0025)[:, None]
    return fft_filter(s, lo=lo)


def synth_pant(n_breaths=6, rate=0.36, base=0.0):
    """Exhausted panting: alternating in/out breaths of formant-shaped noise."""
    out = np.zeros((int((n_breaths * rate + 0.4) * SR), 2))
    for k in range(n_breaths * 2):
        inhale = k % 2 == 1; d = rate * (0.42 if inhale else 0.58)
        n = int(d * SR); t = np.linspace(0, 1, n)
        envl = np.sin(np.pi * t ** (0.6 if not inhale else 1.2)) ** 1.5
        noise = rng.standard_normal((n, 2))
        x = fft_filter(noise, lo=500 if not inhale else 900, hi=2600 if not inhale else 4200)
        # vowel-ish resonance for exhales ("hah")
        if not inhale:
            vt = np.arange(n) / SR; vowel = 0.12 * np.sin(2 * np.pi * 125 * vt) * envl
            x[:, 0] += vowel; x[:, 1] += vowel
        x *= envl[:, None] * (0.5 if inhale else 1.0)
        i = int(k * rate / 2 * SR); out[i:i + n] += x[:len(out) - i]
    return out / (np.max(np.abs(out)) + 1e-9)


# ---------------- assets ----------------
def L(p): return rd(p)
S = {n: L(f'sfx/{n}.wav') for n in ['punch_heavy_1', 'punch_heavy_2', 'punch_heavy_3', 'punch_light_1', 'punch_light_2', 'swing_1', 'swing_2', 'stamp', 'whoosh_1', 'whoosh_2', 'boom', 'riser', 'win_hit', 'end_hit', 'tension_bed', 'crack', 'grind', 'crush', 'debris', 'shatter', 'power_up']}
for n in ['shadow_burst', 'shadow_screech', 'horde', 'swarm', 'body_hit', 'kick', 'fire_punch', 'fire_charge', 'fire_nova', 'sense', 'slowmo', 'giant_roar', 'giant_burst', 'portal']: S[n] = L(f'ep2/{n}.wav')
for n in ['punch_face_a', 'punch_face_b', 'punch_body_a', 'punch_body_b', 'kick_real', 'cloth_a', 'cloth_b', 'steps_fight', 'creature_run', 'shadow_die_a', 'shadow_die_b', 'room_tone']: S[n] = L(f'ep2b/{n}.wav')
REAL_PUNCH = ['punch_face_a', 'punch_face_b', 'punch_body_a', 'punch_body_b']


def focus(t):
    f = 'g'
    for ct, k in ev['cams']:
        if ct <= t: f = k
    return f


def persp(t, cell):
    """gain, distance (0 close .. 1 far), whether close-up"""
    f = focus(t)
    if f == cell: return 1.0, 0.0, True
    if f == 'g': return 0.42, 0.65, False
    if f == 'pair': return (0.7, 0.3, False) if cell in (2, 3) else (0, 1, False)
    return 0.0, 1.0, False


def screen_pan(t, cell, x):
    f = focus(t)
    if f == cell: return float(np.clip((x - 250) * 2.16 / 540, -0.85, 0.85))
    col = -0.5 if cell in (0, 2) else 0.5
    return float(np.clip(col + (x - 250) / 1000, -0.9, 0.9))


from pedalboard import Pedalboard, Compressor, Distortion, Reverb, LowpassFilter, HighpassFilter, Chorus, Limiter, Gain, Delay
def pb(x, board): return board(x.T.astype(np.float32), SR).T.astype(float)
def rev(x): return x[::-1].copy()
def pan_of(x): return float(np.clip((x - 510) / 380, -0.8, 0.8))
def mono2(s): return np.stack([s, s], 1)

# =====================================================================
#  PHONK TRACK (synthesized, processed with Spotify's Pedalboard)
# =====================================================================
beat = 60 / BPM; st16 = beat / 4; N_ = N
def kick(t):
    f = 48 + 112 * np.exp(-t * 40); s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7)
    s[:200] += np.linspace(1, 0, 200) * 0.6; return np.tanh(s * 1.8)
def clap(n):
    t = np.arange(n) / SR; x = np.zeros(n)
    for o in (0, 0.011, 0.022): i = int(o * SR); x[i:] += rng.standard_normal(n - i) * np.exp(-(t[:n - i]) * (60 if o < 0.02 else 18))
    return fft_filter(mono2(x), lo=900, hi=4500)[:, 0]
def hat(n, open_=False):
    t = np.arange(n) / SR; return fft_filter(mono2(rng.standard_normal(n)), lo=7000)[:, 0] * np.exp(-t * (14 if open_ else 70))
def cowbell(f, n):
    t = np.arange(n) / SR
    s = np.sign(np.sin(2 * np.pi * f * t)) + 0.8 * np.sign(np.sin(2 * np.pi * f * 1.48 * t))
    s = fft_filter(mono2(s), lo=f * 0.9, hi=f * 4)[:, 0]
    return s * np.exp(-t * 9)
def bass808(f, n):
    t = np.arange(n) / SR; ff = f * (1 + 0.6 * np.exp(-t * 30))
    s = np.sin(2 * np.pi * np.cumsum(ff) / SR) * np.minimum(1, t / 0.004) * np.exp(-t * 1.6)
    return np.tanh(s * 2.2)
def pad(freqs, n):
    t = np.arange(n) / SR; s = np.zeros(n)
    for f in freqs:
        for d in (-0.006, 0, 0.006): s += ((t * f * (1 + d)) % 1 - 0.5)
    return fft_filter(mono2(s / (len(freqs) * 3)), hi=900)[:, 0]
def mtof(m): return 440 * 2 ** ((m - 69) / 12)

stems = {k: np.zeros(N_) for k in ['drums', 'bass', 'bell', 'pad']}
def put(stem, sig, t, g=1.0):
    i = int(t * SR); j = min(N_, i + len(sig))
    if 0 <= i < N_: stems[stem][i:j] += sig[:j - i] * g
ROOTS = [36, 32, 34, 31]                       # C, Ab, Bb, G  (808 roots)
MEL = [72, None, 75, None, 79, None, 77, 75, 72, None, 75, None, 67, None, 70, None]
KICKS = [0, 3, 6, 10, 11]
start = FIGHT - 16 * st16                       # one bar of intro before the drop
bar = 0; t0 = start
while t0 < DUR:
    root = ROOTS[bar % 4]; tr = root - 36
    for s16 in range(16):
        t = t0 + s16 * st16
        if s16 in KICKS: put('drums', kick(np.arange(int(0.35 * SR)) / SR), t, 0.9)
        if s16 in (4, 12): put('drums', clap(int(0.25 * SR)), t, 0.55)
        if s16 % 2 == 0: put('drums', hat(int(0.06 * SR)), t, 0.18)
        if bar % 2 == 1 and s16 >= 14: put('drums', hat(int(0.04 * SR)), t + st16 / 2, 0.14)
        if s16 == 14 and bar % 4 == 3: put('drums', hat(int(0.2 * SR), True), t, 0.15)
        n = MEL[s16]
        if n is not None: put('bell', cowbell(mtof(n + tr), int(0.3 * SR)), t, 0.32)
        if s16 in (0, 6, 10): put('bass', bass808(mtof(root - 12 + (12 if s16 == 10 and bar % 2 else 0)), int(0.42 * SR)), t, 0.75)
    put('pad', pad([mtof(root + 24), mtof(root + 27), mtof(root + 31)], int(16 * st16 * SR)), t0, 0.35)
    bar += 1; t0 += 16 * st16

def env(segs, fade=0.05):
    e = np.zeros(N_); 
    for a, b in segs:
        i, j = int(a * SR), min(N_, int(b * SR)); e[i:j] = 1
    k = max(1, int(fade * SR)); return np.convolve(e, np.ones(k) / k, 'same')
E = {'drums': env([(FIGHT, 13.45), (POWER, 18.2), (KO, 22.0)]),
     'bass': env([(FIGHT, 13.45), (14.25, 18.2), (KO, 22.0)]),
     'bell': env([(FIGHT - 16 * st16, 13.45), (14.25, 18.2), (KO, DUR - 0.5)], 0.2),
     'pad': env([(0, FIGHT + 0.3), (13.45, POWER + 0.2), (18.2, KO), (22.0, DUR)], 0.4)}
# intro bell is filtered, opens up at the drop
for k in stems: stems[k] *= E[k]
intro = int(FIGHT * SR); stems['bell'][:intro] = fft_filter(mono2(stems['bell'][:intro]), hi=900)[:, 0] * 0.8
drums = pb(mono2(stems['drums']), Pedalboard([Compressor(threshold_db=-14, ratio=4, attack_ms=3, release_ms=80), Distortion(drive_db=4), Gain(gain_db=-2)]))
bass = pb(mono2(stems['bass']), Pedalboard([Distortion(drive_db=10), LowpassFilter(cutoff_frequency_hz=1800), Compressor(threshold_db=-12, ratio=3)]))
bell = pb(mono2(stems['bell']), Pedalboard([Distortion(drive_db=14), HighpassFilter(cutoff_frequency_hz=300), Chorus(rate_hz=0.8, depth=0.15, mix=0.3), Delay(delay_seconds=beat * 0.75, feedback=0.25, mix=0.18), Reverb(room_size=0.55, wet_level=0.22, dry_level=0.85)]))
padw = pb(mono2(stems['pad']), Pedalboard([Chorus(rate_hz=0.3, depth=0.4, mix=0.5), Reverb(room_size=0.85, wet_level=0.4, dry_level=0.7)]))
music = drums * 0.8 + bass * 0.7 + bell * 0.55 + padw * 0.5
# tape-stop into each slow-motion moment
def tape_stop(x, ts, L=0.5):
    i = int(ts * SR); n = int(L * SR)
    rate = np.linspace(1, 0, n) ** 1.5; pos = i + np.cumsum(rate)
    seg = np.stack([np.interp(pos, np.arange(len(x)), x[:, c]) for c in range(2)], 1) * np.linspace(1, 0, n)[:, None] ** 0.5
    x[i:i + n] = seg; return x
for ts in (13.45, 18.2): music = tape_stop(music, ts)
music = pb(music, Pedalboard([HighpassFilter(cutoff_frequency_hz=28), Compressor(threshold_db=-10, ratio=2.5), Limiter(threshold_db=-2)]))
place('bed', music, 0, 0.55)

# =====================================================================
#  WEATHER + DESIGNED SOUNDS
# =====================================================================
def rain_bed(length):
    n = int(length * SR); x = fft_filter(rng.standard_normal((n, 2)), lo=400, hi=9000) * 0.25
    for _ in range(int(length * 90)):
        i = int(rng.uniform(0, length) * SR); L = int(0.008 * SR)
        x[i:i + L] += rng.standard_normal((min(L, n - i), 2)) * np.exp(-np.arange(min(L, n - i)) / (0.0015 * SR))[:, None] * rng.uniform(0.2, 0.8)
    return pb(x, Pedalboard([LowpassFilter(cutoff_frequency_hz=7000), Reverb(room_size=0.9, wet_level=0.3, dry_level=0.8)]))
def thunder(d=3.0, big=1.0):
    n = int(d * SR); t = np.arange(n) / SR
    crack = rng.standard_normal(n) * np.exp(-t * 25)
    rumble = fft_filter(mono2(rng.standard_normal(n)), hi=160)[:, 0] * np.exp(-t * 1.1) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t)) * 4
    x = mono2(crack * 0.6 + rumble * big)
    return pb(x, Pedalboard([Reverb(room_size=0.95, wet_level=0.45, dry_level=0.7), Compressor(threshold_db=-12, ratio=3)]))
def shing(f=2400, d=0.8):
    n = int(d * SR); t = np.arange(n) / SR
    s = sum(a * np.sin(2 * np.pi * f * r * t) for a, r in [(1, 1), (0.5, 1.51), (0.35, 2.33), (0.2, 3.7)]) * np.exp(-t * 5)
    sw = fft_filter(mono2(rng.standard_normal(n)), lo=3000)[:, 0] * np.exp(-t * 30)
    return pb(mono2(s * 0.5 + sw * 0.5), Pedalboard([Reverb(room_size=0.6, wet_level=0.35)]))
def designed_whoosh(d=0.35, f0=600, f1=3500):
    n = int(d * SR); t = np.arange(n) / SR; x = rng.standard_normal(n); out = np.zeros(n)
    for k in range(8):
        a, b = k * n // 8, (k + 1) * n // 8; lo = f0 + (f1 - f0) * k / 7
        out[a:b] = fft_filter(mono2(x), lo=lo, hi=lo * 2)[a:b, 0]
    return mono2(out * np.sin(np.pi * t / d) ** 2)
def glove_slap():
    n = int(0.08 * SR); t = np.arange(n) / SR
    return fft_filter(mono2(rng.standard_normal(n)), lo=1200, hi=6000) * np.exp(-t * 80)[:, None]
def heartbeat(length, bpm_=70):
    out = np.zeros((int(length * SR), 2)); per = 60 / bpm_
    for k in range(int(length / per) + 1):
        for o, g in ((0, 1), (0.22, 0.7)):
            th = sub_thump(60, 38, 0.2) * g; i = int((k * per + o) * SR)
            if i < len(out): out[i:i + len(th)] += th[:len(out) - i]
    return out
def rev_swell(d=1.2):
    n = int(d * SR); t = np.arange(n) / SR
    x = fft_filter(mono2(rng.standard_normal(n)), lo=4000) * np.exp(-t * 3)[:, None]
    return rev(pb(x, Pedalboard([Reverb(room_size=0.9, wet_level=0.6)])))

place('bed', rain_bed(DUR), 0, 0.2, fin=0.5, fout=0.5)
place('bed', loop(S['room_tone'], DUR), 0, 0.08)
for b in ev['bolts']: place('sfx', thunder(3.0, 1.2 if abs(b - KO) < 0.1 else 0.8), b + 0.05, 0.7, send=0.2)

# intro
place('sfx', designed_whoosh(0.6, 300, 2500), 1.0, 0.5); place('sfx', S['stamp'], 1.32, 0.7, send=0.2); place('sfx', S['boom'], 1.55, 0.8, send=0.3); place('sfx', sub_thump(70, 30, 0.6), 1.55, 0.8)
place('sfx', rev_swell(1.0), FIGHT - 1.0, 0.5)
place('sfx', S['stamp'], FIGHT, 0.9, send=0.3); place('sfx', S['boom'], FIGHT, 0.6, send=0.3)

# fight
SPOKEN = [(4.3, 6.0), (6.05, 8.55), (18.25, 19.45)]
def talking(t): return any(a - 0.1 < t < b + 0.05 for a, b in SPOKEN)
VO = {'I': 'inst', 'C': 'conf'}
for k, a in enumerate(ev['acts']):
    t, by, out, mv = a['t'], a['by'], a['out'], a['move']; P = pan_of(a['x'])
    att, dfn = VO[by], VO['C' if by == 'I' else 'I']
    slow = a['slow']
    wh = designed_whoosh(0.28 if not slow else 0.7, 700 if mv not in ('kick', 'spinkick', 'sweep') else 400, 3800)
    place('sfx', wh, t - (0.2 if not slow else 0.5), 0.45 if mv in ('hook', 'haymaker', 'spinkick') else 0.3, pan=P * 0.6)
    if mv == 'spinkick': place('sfx', designed_whoosh(0.3, 400, 2000), t - 0.32, 0.35, pan=-P)
    if out == 'slip':
        place('sfx', designed_whoosh(0.25, 1500, 5000), t - 0.05, 0.35, pan=P); continue
    if out == 'block':
        place('sfx', S['punch_light_1' if k % 2 else 'punch_light_2'], t, 0.6, pan=P, var=0.06); place('sfx', sub_thump(110, 60, 0.08), t, 0.4)
        if by == 'C': place('sfx', glove_slap(), t, 0.4, pan=P)
        continue
    if out == 'parry':
        place('sfx', shing(2200 + 300 * (k % 3), 0.9), t, 0.55, pan=P, send=0.2); place('sfx', S['punch_light_1'], t, 0.5, pan=P); continue
    hit = S['kick_real'] if mv in ('kick', 'spinkick', 'sweep') else S[REAL_PUNCH[k % 4]]
    place('sfx', hit, t - 0.008, 0.9, pan=P, send=0.12, var=0.05)
    place('sfx', S[['punch_heavy_1', 'punch_heavy_2', 'punch_heavy_3'][k % 3]], t - 0.01, 0.4 if out == 'hit' else 0.75, pan=P, var=0.05)
    place('sfx', sub_thump(95, 42, 0.18), t, 0.55 if out == 'hit' else 0.95); place('sfx', transient(), t, 0.3, pan=P)
    if by == 'C': place('sfx', glove_slap(), t, 0.5, pan=P)
    if by == 'C' and t > POWER: place('sfx', S['fire_punch'], t - 0.02, 0.35, pan=P)
    if out == 'launch': place('sfx', rev(S['whoosh_2']), t, 0.5, pan=P); place('sfx', S['body_hit'], t + 0.02, 0.6)
    if out == 'trip': place('sfx', designed_whoosh(0.3, 300, 1500), t - 0.1, 0.5); place('sfx', S['body_hit'], t + 0.05, 0.6)
    if slow: place('sfx', S['boom'], t, 0.25, send=0.3)
    pain = PAIN.get(dfn) or []
    if dfn == 'inst' and G.get('inst'): pain = [pitch(x, 0.9) for x in G['inst']]
    if pain and not talking(t) and rng.random() < 0.7: place('eff', pick(pain, dfn + 'p'), t + 0.03, 0.8, pan=-P * 0.3, send=0.06, var=0.03)
for k, a in enumerate(ev['acts']):
    att = VO[a['by']]
    if a['out'] in ('slip',) or talking(a['t']): continue
    if G.get(att) and rng.random() < (0.75 if att == 'conf' else 0.55): place('eff', pick(G[att], att), a['t'] - 0.08, 0.75, pan=pan_of(a['x']) * 0.3, send=0.06, var=0.03)
for a in ev['acts']:
    if a['by'] == 'C' and a['out'] in ('slip', 'parry'): place('sfx', S['sense'], a['t'] - 0.32, 0.25, send=0.2)
for f, segs in ev['dashes'].items():
    for a, b in segs: place('sfx', designed_whoosh(0.35, 400, 3000), a - 0.05, 0.5, pan=-0.3 if f == 'I' else 0.3); place('sfx', S['steps_fight'], a, 0.3, length=b - a + 0.2, fout=0.1)
for t in ev['landings']: place('sfx', S['punch_body_b'], t, 0.7, send=0.2); place('sfx', sub_thump(65, 30, 0.45), t, 0.7); place('sfx', rain_bed(0.6), t, 0.4)

# slow motion + comeback + finish
for a, b, r in ev['slow']:
    place('sfx', S['slowmo'], a - 0.05, 0.6, send=0.3); place('sfx', heartbeat(b - a + 0.4, 60), a, 0.55)
place('sfx', S['power_up'], POWER - 0.9, 0.6, fout=0.05); place('sfx', S['boom'], POWER, 0.6, send=0.3); place('sfx', shing(1600, 1.2), POWER, 0.4, send=0.3)
place('sfx', heartbeat(19.0 - 18.25, 80), 18.25, 0.5)
place('sfx', rev_swell(1.4), KO - 1.4, 0.55)
for n_, g in [('punch_heavy_1', 1.0), ('kick_real', 0.9), ('boom', 0.9)]: place('sfx', S[n_], KO, g, send=0.35)
place('sfx', sub_thump(85, 26, 1.0, 1), KO, 1.0); place('sfx', S['stamp'], KO + 0.12, 0.8, send=0.3)
place('sfx', S['win_hit'], 21.0, 0.6, send=0.3)
place('sfx', designed_whoosh(0.5, 300, 3000), 21.9, 0.45); place('sfx', S['stamp'], 22.5, 0.6, send=0.2)
place('sfx', S['boom'], 25.4, 0.7, send=0.3); place('sfx', S['stamp'], 25.45, 0.6); place('sfx', S['end_hit'], 25.4, 0.5, send=0.3)

def V(n, d='ep2'): return rd(f'{d}/{n}.wav')
place('vo', V('conf1'), 4.3, 0.95, send=0.06)
place('vo', V('inst1'), 6.05, 0.95, send=0.06)
place('vo', V('inst2'), 18.25, 1.0, send=0.08)
place('vo', V('conf_crush'), KO + 0.03, 0.85, 0.35, fout=0.05, send=0.08)
place('eff', V('inst_breath'), 17.3, 0.35, 0.9, fout=0.3, send=0.06)

# ---------------- bus processing + master ----------------
sfx = compress(B['sfx'], -16, 3.0, 8, 50)
eff = compress(B['eff'], -20, 3.5, 10, 60)
vo = compress(B['vo'], -20, 3.0, 10, 80)
rev = convolve(B['send'] + 0.06 * B['vo'], make_ir()) * 0.32
voice_env = env_follow(mono(vo + eff * 0.5), 2205)
duck = 1 - 0.5 * np.clip(voice_env * 6, 0, 1)
k = 4410; duck = np.convolve(duck, np.ones(k) / k, 'same')
mix = B['bed'] * duck[:, None] * 0.85 + sfx * (0.6 + 0.4 * duck)[:, None] + rev + eff * 1.0 + vo * 1.15
end = np.ones(N); end[-int(0.3 * SR):] = np.linspace(1, 0, int(0.3 * SR)); mix *= end[:, None]
mix /= np.percentile(np.abs(mix), 99.97) + 1e-9
mix = pb(mix, Pedalboard([Compressor(threshold_db=-12, ratio=2.2, attack_ms=10, release_ms=120), Limiter(threshold_db=-1.0)]))
with wave.open(OUTWAV, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(mix, -1, 1) * 32767).astype('<i2').tobytes())
print('ok')
