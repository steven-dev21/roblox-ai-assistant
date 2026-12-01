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
NOVA, GIANT = ev['nova'], ev['giant']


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
S = {n: L(f'sfx/{n}.wav') for n in ['punch_heavy_1', 'punch_heavy_2', 'punch_heavy_3', 'punch_light_1', 'punch_light_2', 'swing_1', 'swing_2', 'stamp', 'whoosh_1', 'whoosh_2', 'boom', 'riser', 'win_hit', 'end_hit', 'tension_bed']}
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


# ---------------- beds ----------------
tens = loop(S['tension_bed'], NOVA + 0.1); tens *= np.linspace(0.55, 1.0, len(tens))[:, None]
place('bed', tens, 0, 0.36, fout=0.08)
place('bed', loop(S['horde'], NOVA), 0, 0.22, fout=0.05)
place('bed', loop(S['creature_run'], NOVA), 0, 0.2, fout=0.05)
place('bed', loop(S['room_tone'], DUR), 0, 0.16)
place('sfx', S['portal'], 0.0, 0.55, send=0.3); place('sfx', S['boom'], 0.0, 0.7, send=0.2)
for i, (ct, k) in enumerate(ev['cams']):
    if ct == 0: continue
    place('sfx', S['whoosh_1' if i % 2 else 'whoosh_2'], ct - 0.18, 0.38, pan=0.3 if i % 2 else -0.3, var=0.04)
# fight footsteps under each close-up
for i, (ct, k) in enumerate(ev['cams']):
    if isinstance(k, int):
        nxt = ev['cams'][i + 1][0] if i + 1 < len(ev['cams']) else DUR
        place('sfx', loop(S['steps_fight'], nxt - ct), ct, 0.22, fin=0.2, fout=0.25, send=0.15)

# ---------------- hits ----------------
dialog = [(1.8, 4.9), (6.0, 8.5), (11.0, 13.0), (13.0, 14.4), (16.2, 17.3), (22.95, 24.1), (24.9, 26.05), (27.05, 28.0), (9.4, 9.85), (14.65, 15.05)]
def talking(t): return any(a - 0.1 < t < b + 0.05 for a, b in dialog)

for k, a in enumerate(ev['acts']):
    t, cell, st = a['t'], a['cell'], a['style']
    g, dist, close = persp(t, cell)
    if a['big']:
        P = screen_pan(t, cell, a['x'])
        for n, gg in [('punch_body_b', 1.0), ('punch_heavy_1', 0.8), ('boom', 0.8), ('giant_burst', 0.85)]: place('sfx', S[n], t, gg, pan=P, send=0.35)
        place('sfx', sub_thump(110, 38, 0.35, 1.0), t, 0.9)
        continue
    if g == 0: continue
    P = screen_pan(t, cell, a['x'])
    send = 0.12 + 0.35 * dist
    if a['kind'] == 'flinch':
        place('sfx', S['body_hit'], t, 0.8 * g, pan=P, send=send, dist=dist, var=0.06)
        place('sfx', S['punch_body_a'], t, 0.5 * g, pan=P, dist=dist, var=0.06)
        place('sfx', S['shadow_screech'], t - 0.15, 0.3 * g, pan=-P, send=send, dist=dist, var=0.08)
        if st in PAIN and PAIN[st] and not talking(t):
            place('eff', pick(PAIN[st], st + 'p'), t + 0.03, 0.85 * g, pan=P * 0.4, send=send * 0.6, dist=dist, var=0.03)
        continue
    s = min(a['s'], 1.2)
    # layered impact: realistic foley + legacy heavy hit + self-made sub & transient
    if a['kind'] == 'kick':
        place('sfx', S['kick_real'], t - 0.02, 0.85 * g, pan=P, send=send, dist=dist, var=0.05)
        place('sfx', S['kick'], t - 0.03, 0.35 * g, pan=P, dist=dist, var=0.05)
    else:
        place('sfx', S[REAL_PUNCH[k % 4]], t - 0.008, (0.55 + 0.35 * s) * g, pan=P, send=send, dist=dist, var=0.06)
        if s > 0.85 or st == 'rage': place('sfx', S[['punch_heavy_1', 'punch_heavy_2', 'punch_heavy_3'][k % 3]], t - 0.01, 0.35 * g, pan=P, dist=dist, var=0.06)
    if close:
        place('sfx', sub_thump(90 + 20 * s, 42, 0.16, 1), t, 0.55 * s)
        place('sfx', transient(), t - 0.002, 0.25 * s, pan=P)
        place('sfx', S['cloth_a' if k % 2 else 'cloth_b'], t - 0.13, 0.45, pan=P * 0.5, var=0.08)
        place('sfx', S['swing_1' if k % 2 else 'swing_2'], t - 0.14, 0.15, length=0.2, pan=P * 0.5, var=0.08)
    if st == 'rage': place('sfx', S['fire_punch'], t - 0.02, 0.5 * g, pan=P, send=send, dist=dist, var=0.05)
    if a['kill']:
        place('sfx', S['shadow_die_a' if k % 2 else 'shadow_die_b'], t + 0.04, 0.45 * g, pan=P * 1.2, send=send + 0.1, dist=dist, var=0.1)
        place('sfx', S['shadow_burst'], t + 0.03, 0.25 * g, pan=P * 1.2, dist=dist, var=0.08)
    # effort grunts: most close-up hits, some background ones
    pool = G.get(st, [])
    if pool and not talking(t):
        chance = 0.75 if close else 0.25
        if (rng.random() < chance) and (st != 'inst' or rng.random() < 0.6):
            place('eff', pick(pool, st), t - 0.07 - rng.uniform(0, 0.03), (0.75 if close else 0.5) * g, pan=P * 0.35, send=send * 0.5, dist=dist, var=0.035)

for s in ev['senses']:
    if focus(s) == 3: place('sfx', S['sense'], s, 0.3, send=0.2)
for sw in ev['swarm']:
    g = max(persp(sw['start'], sw['cell'])[0], 0.6)
    place('sfx', S['swarm'], sw['start'] - 0.1, 0.8 * g, send=0.25); place('sfx', S['shadow_screech'], sw['start'], 0.4 * g, send=0.3, var=0.06)
for o in ev['outs']:
    place('sfx', S['swarm'], o['t'] - 0.3, 0.7, send=0.25); place('sfx', S['boom'], o['t'], 0.5, send=0.2); place('sfx', sub_thump(70, 35, 0.4), o['t'], 0.6)
    place('sfx', S['stamp'], o['t'] + 0.15, 0.6, send=0.15)

place('sfx', S['giant_roar'], 22.55, 0.8, send=0.4)
place('sfx', S['slowmo'], GIANT - 0.55, 0.7, fout=0.05, send=0.3)
place('sfx', S['riser'], NOVA - len(S['riser']) / SR + 0.05, 0.45, fout=0.05)
place('sfx', S['fire_charge'], NOVA - 2.45, 0.75, fout=0.05, send=0.2)
place('sfx', S['fire_nova'], NOVA, 1.0, send=0.4); place('sfx', S['boom'], NOVA, 0.8, send=0.3); place('sfx', sub_thump(80, 30, 0.8, 1), NOVA, 0.9)
place('sfx', S['win_hit'], 28.75, 0.72, send=0.25)
place('sfx', S['end_hit'], 31.9, 0.6, send=0.3)

# ---------------- voices ----------------
def V(n, d='ep2'): return rd(f'{d}/{n}.wav')
lines = [('ego1', 1.8, 0.9, None, .03), ('ego_crush', 9.4, 0.85, 0.45, .02), ('inst1', 6.0, 0.95, None, .03), ('inst2', 22.95, 0.95, None, .03),
         ('conf1', 11.0, 0.9, None, .03), ('conf2', 13.0, 0.9, None, .03), ('conf_crush', 14.65, 0.85, 0.4, .02),
         ('rage1', 16.2, 0.95, None, .03), ('rage_come', 24.9, 0.9, None, .03), ('rage_enough', 27.05, 1.0, None, .05), ('narr1', 29.3, 0.9, None, .03)]
for n, t, g, ln, fo in lines: place('vo', fft_filter(V(n), lo=80), t, g, ln, fout=fo, send=0.06)
place('vo', fft_filter(V('narr2', 'vo3'), lo=80), 32.3, 0.9, send=0.05)
# breathing layers
place('eff', V('inst_breath'), 21.1, 0.45, 1.8, fout=0.4, send=0.08)
rb = sorted(aglob('ep2b/rage_breath_*.wav'))
if rb: place('eff', rd(rb[0]), 26.05, 0.5, 1.0, fin=0.05, fout=0.25, send=0.08)
place('eff', synth_pant(5, 0.34), 14.42, 0.32, fout=0.1, send=0.1)     # Confidence, exhausted, right before the swarm
place('eff', synth_pant(4, 0.42), 30.0, 0.12, fin=0.2, fout=0.4, send=0.15)  # winners catching breath under the narration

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
mix = np.tanh(mix * 1.05) / np.tanh(1.05) * 0.97
with wave.open(OUTWAV, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(mix, -1, 1) * 32767).astype('<i2').tobytes())
print('ok')
