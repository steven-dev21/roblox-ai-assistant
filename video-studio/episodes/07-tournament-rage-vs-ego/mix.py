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
KO, CHARGE, POWER = ev['ko'], ev['charge'], ev['power']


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


def rev(x): return x[::-1].copy()
def block_snd():
    n = int(0.25 * SR); t = np.arange(n) / SR
    ring = sum(a * np.sin(2 * np.pi * f * t) for a, f in [(1, 1150), (0.6, 2730), (0.35, 4100)]) * np.exp(-t * 28)
    return np.stack([ring, np.roll(ring, 40)], 1) * 0.6 + fft_filter(rng.standard_normal((n, 2)), lo=1500) * np.exp(-t * 60)[:, None]
def pan_of(x): return float(np.clip((x - 510) / 380, -0.8, 0.8))
VO = {'R': 'rage', 'E': 'ego'}

# ---------------- crowd + beds ----------------
tens = loop(S['tension_bed'], DUR); tens *= np.linspace(0.5, 1.0, len(tens))[:, None]
place('bed', tens, 0, 0.3, fout=0.3)
crowd = loop(S['horde'], DUR)
env = np.full(len(crowd), 0.18)
for a in ev['acts']:
    if a['out'] == 'block': continue
    i = int(a['t'] * SR); k = np.arange(len(env) - i) / SR; env[i:] += (0.5 if a['big'] or a['out'] in ('launch', 'break') else 0.15) * np.exp(-k * 1.4)
env = np.clip(env, 0, 0.9); place('bed', crowd * env[:, None], 0, 0.6)
place('bed', loop(S['room_tone'], DUR), 0, 0.12)

# ---------------- intro ----------------
place('sfx', S['boom'], 0.0, 0.6, send=0.3); place('sfx', S['whoosh_1'], 0.05, 0.4)
place('sfx', S['whoosh_2'], 1.25, 0.6); place('sfx', S['stamp'], 1.32, 0.7, send=0.2); place('sfx', S['boom'], 1.55, 0.8, send=0.3); place('sfx', sub_thump(70, 30, 0.6), 1.55, 0.8)
place('sfx', S['whoosh_1'], 2.45, 0.5)
place('sfx', S['stamp'], ev['fight'], 0.9, send=0.3); place('sfx', S['boom'], ev['fight'], 0.6, send=0.3); place('sfx', S['punch_heavy_1'], ev['fight'], 0.5)

# ---------------- the fight ----------------
SPOKEN = [(4.45, 7.55), (7.6, 8.75), (9.0, 10.85), (10.7, 11.8), (13.05, 14.15), (16.85, 18.7), (18.3, 19.25)]
def talking(t): return any(a - 0.1 < t < b + 0.05 for a, b in SPOKEN)
for k, a in enumerate(ev['acts']):
    t, by, out, mv = a['t'], a['by'], a['out'], a['move']; P = pan_of(a['x'])
    att, dfn = VO[by], VO['E' if by == 'R' else 'R']
    place('sfx', S['cloth_a' if k % 2 else 'cloth_b'], t - 0.12, 0.4, pan=P * 0.5, var=0.08)
    place('sfx', S['swing_1' if k % 2 else 'swing_2'], t - 0.13, 0.22, length=0.22, pan=P * 0.5, var=0.08)
    if out == 'block':
        place('sfx', block_snd(), t, 0.5, pan=P, send=0.15); place('sfx', S['punch_light_1' if k % 2 else 'punch_light_2'], t, 0.45, pan=P, var=0.06)
    elif a['big']:
        pass
    else:
        hit = S['kick_real'] if mv == 'kick' else S[REAL_PUNCH[k % 4]]
        place('sfx', hit, t - 0.008, 0.9, pan=P, send=0.15, var=0.05)
        place('sfx', S[['punch_heavy_1', 'punch_heavy_2', 'punch_heavy_3'][k % 3]], t - 0.01, 0.4 if out == 'hit' else 0.7, pan=P, var=0.05)
        place('sfx', sub_thump(95, 42, 0.18), t, 0.55 if out == 'hit' else 0.9); place('sfx', transient(), t, 0.3, pan=P)
        if by == 'R' and t > POWER: place('sfx', S['fire_punch'], t - 0.02, 0.55, pan=P, send=0.15)
        if out == 'launch': place('sfx', rev(S['whoosh_2']), t, 0.5, pan=P); place('sfx', S['body_hit'], t + 0.02, 0.6, pan=P)
        if out == 'break': place('sfx', S['shatter'], t, 0.55, length=0.9, pan=P, send=0.25); place('sfx', block_snd(), t, 0.8, pan=P); place('sfx', S['boom'], t, 0.4)
        if PAIN.get(dfn) and not talking(t) and rng.random() < 0.75: place('eff', pick(PAIN[dfn], dfn + 'p'), t + 0.03, 0.8, pan=-P * 0.3, send=0.06, var=0.03)
    if G.get(att) and not talking(t) and rng.random() < 0.7: place('eff', pick(G[att], att), t - 0.08, 0.75, pan=P * 0.3, send=0.06, var=0.03)
for f, segs in ev['dashes'].items():
    for a, b in segs: place('sfx', S['whoosh_1'], a - 0.05, 0.55, pan=-0.3 if f == 'R' else 0.3); place('sfx', S['steps_fight'], a, 0.35, length=b - a + 0.2, fout=0.1)
for t in ev['landings']: place('sfx', S['punch_body_b'], t, 0.8, send=0.2); place('sfx', sub_thump(65, 30, 0.45), t, 0.8); place('sfx', S['debris'], t + 0.05, 0.2, length=0.8)

# ---------------- rage down + comeback ----------------
d0, d1 = ev['downR']
place('sfx', S['slowmo'], d0 + 0.1, 0.4, send=0.3)
hb = np.zeros((int((ev['getup'] - d0 + 0.6) * SR), 2))
for k in range(int((ev['getup'] - d0) / 0.75) + 1):
    th = sub_thump(60, 38, 0.2); i = int(k * 0.75 * SR); hb[i:i + len(th)] += th[:len(hb) - i]
    th2 = sub_thump(55, 36, 0.18) * 0.7; i2 = i + int(0.22 * SR); hb[i2:i2 + len(th2)] += th2[:max(0, len(hb) - i2)]
place('sfx', hb, d0 + 0.3, 0.8)
place('sfx', S['power_up'], POWER - 1.0, 0.7, fout=0.05); place('sfx', S['fire_nova'], POWER, 0.7, send=0.3); place('sfx', S['boom'], POWER, 0.6, send=0.3)

# ---------------- finisher ----------------
place('sfx', S['fire_charge'], CHARGE, 0.75, fout=0.05, send=0.2)
place('sfx', S['riser'], KO - len(S['riser']) / SR + 0.05, 0.45, fout=0.05)
for n, g in [('punch_heavy_1', 1.0), ('punch_body_b', 0.9), ('fire_nova', 0.9), ('boom', 0.9)]: place('sfx', S[n], KO, g, send=0.35)
place('sfx', sub_thump(85, 26, 1.0, 1), KO, 1.0)
place('sfx', S['stamp'], KO + 0.12, 0.8, send=0.3)
place('sfx', S['win_hit'], 20.6, 0.75, send=0.3)
place('sfx', S['whoosh_1'], 21.7, 0.45); place('sfx', S['stamp'], 22.4, 0.6, send=0.2); place('sfx', S['end_hit'], 25.0, 0.6, send=0.3)

# ---------------- voices ----------------
def V(n, d='ep2'): return rd(f'{d}/{n}.wav')
place('vo', V('ego1'), 4.45, 0.95, send=0.06)
place('vo', V('rage_come'), 7.6, 0.9, send=0.06)
place('vo', V('ego2', 'vo3'), 9.0, 0.95, send=0.06)
place('vo', V('ego_laugh', 'vo3'), 10.7, 0.85, send=0.06)
place('vo', V('rage1'), 13.05, 0.95, send=0.06)
place('vo', V('ego3', 'vo3'), 16.85, 0.95, send=0.06)
place('vo', V('rage_enough'), 18.3, 1.0, send=0.08)
if PAIN.get('ego'): place('eff', PAIN['ego'][-1], KO + 0.05, 0.9, length=0.4, fout=0.05)
rb = sorted(aglob('ep2b/rage_breath_*.wav'))
if rb: place('eff', rd(rb[0]), d0 + 0.6, 0.45, 1.6, fin=0.1, fout=0.3, send=0.08)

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
