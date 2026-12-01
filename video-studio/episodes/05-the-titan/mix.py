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
PIN, BURST = ev['pin'], ev['burst']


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


VOICE = {'amb': 'ego', 'foc': 'inst', 'ven': 'rage', 'wil': 'conf'}

# ---------------- self-made power sounds ----------------
def zap(f0=1800, f1=260, d=0.22, buzz=0.35):
    n = int(d * SR); t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t * 18)
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) + 0.5 * np.sign(np.sin(ph * 0.5)) * buzz + 0.3 * np.sin(ph * 2.01)
    noise = rng.standard_normal(n) * np.exp(-t * 40) * 0.6
    x = (s * np.exp(-t * 12) + noise)
    x = np.tanh(x * 2)
    return fft_filter(np.stack([x, x], 1), lo=200, hi=9000)
def lightning(d=0.9, big=1.0):
    n = int(d * SR); t = np.arange(n) / SR
    crack = rng.standard_normal(n) * np.exp(-t * 30)
    crackle = np.zeros(n)
    for _ in range(int(60 * big)):
        i = int(rng.uniform(0, 0.5) * n); L = int(rng.uniform(0.001, 0.006) * SR)
        crackle[i:i + L] += rng.standard_normal(min(L, n - i)) * rng.uniform(0.3, 1)
    crackle *= np.exp(-t * 6)
    rumble = fft_filter(np.stack([rng.standard_normal(n)] * 2, 1), hi=180)[:, 0] * np.exp(-t * 3) * 3
    x = np.stack([crack + crackle, crack * 0.8 + np.roll(crackle, 37)], 1) + rumble[:, None] * big
    x = fft_filter(x, lo=40)
    return np.tanh(x * 1.5)
def shield_hit(f=520, d=0.7):
    n = int(d * SR); t = np.arange(n) / SR
    s = sum(a * np.sin(2 * np.pi * f * r * t + p) for a, r, p in [(1, 1, 0), (0.6, 2.76, 1), (0.4, 5.4, 2), (0.25, 8.93, 0.5)]) * np.exp(-t * 6)
    s = s * (1 + 0.3 * np.sin(2 * np.pi * 7 * t))
    return np.stack([s, np.roll(s, 60)], 1)
def shield_hum(length):
    n = int(length * SR); t = np.arange(n) / SR
    s = np.sin(2 * np.pi * 110 * t) + 0.5 * np.sin(2 * np.pi * 220.7 * t) + 0.25 * np.sin(2 * np.pi * 331 * t + np.sin(2 * np.pi * 3 * t))
    return np.stack([s, s], 1) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.8 * t))[:, None]
def tele_zip(d=0.25):
    n = int(d * SR); t = np.arange(n) / SR
    f = 300 + 4000 * (t / d) ** 2
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / d)
    noise = fft_filter(np.stack([rng.standard_normal(n)] * 2, 1), lo=2000) [:, 0] * np.sin(np.pi * t / d) * 0.4
    return np.stack([s + noise, s * 0.8 + noise], 1)
def rev(x): return x[::-1].copy()
ZAPS = {'amb': [zap(1500, 220, 0.25, 0.25), zap(1300, 200, 0.28, 0.3)], 'foc': [zap(2600, 700, 0.12, 0.1), zap(3000, 800, 0.1, 0.1)],
        'wil': [zap(1200, 300, 0.2, 0.2)], 'ven': [lightning(0.5, 0.5), lightning(0.45, 0.4), lightning(0.55, 0.5)]}

# ---------------- beds ----------------
tens = loop(S['tension_bed'], BURST + 0.1); tens *= np.linspace(0.55, 1.0, len(tens))[:, None]
place('bed', tens, 0, 0.36, fout=0.08)
place('bed', loop(S['grind'], BURST), 0, 0.12, fout=0.05)
place('bed', loop(S['room_tone'], DUR), 0, 0.16)
place('sfx', S['giant_roar'], 0.1, 0.6, send=0.4); place('sfx', S['boom'], 0.0, 0.7, send=0.2)
for k in range(5): place('sfx', lightning(1.2, 0.6), 3.0 + k * 6.3, 0.12, send=0.5, dist=0.7)   # distant storm
for i, (ct, k) in enumerate(ev['cams']):
    if ct == 0: continue
    place('sfx', S['whoosh_1' if i % 2 else 'whoosh_2'], ct - 0.18, 0.38, pan=0.3 if i % 2 else -0.3, var=0.04)
for i, (ct, k) in enumerate(ev['cams']):
    if isinstance(k, int):
        nxt = ev['cams'][i + 1][0] if i + 1 < len(ev['cams']) else DUR
        place('sfx', loop(S['steps_fight'], nxt - ct), ct, 0.18, fin=0.2, fout=0.25, send=0.15)
# willpower's shield hum while visible in its close-ups
for a, b in [(15.2, 18.8), (20.2, 22.85)]: place('sfx', shield_hum(b - a), a, 0.06, fin=0.3, fout=0.05)

# ---------------- titan orbs ----------------
for o in ev['orbs']:
    g, dist, close = persp(o['t'], o['cell'])
    if g == 0 or (not close and rng.random() > 0.3): continue
    place('sfx', S['shadow_screech'], o['t'], 0.18 * g, length=0.5, pan=0.4, dist=dist, var=0.15, send=0.25)
    place('sfx', S['whoosh_2'], o['t'] + 0.05, 0.2 * g, length=0.5, pan=0.3, dist=dist, var=0.12)

# ---------------- powers + hits ----------------
SPOKEN = [(1.8, 4.9), (6.0, 8.5), (8.9, 9.45), (10.45, 11.7), (20.45, 22.5), (23.95, 25.1), (25.95, 26.95)]
def talking(t): return any(a - 0.1 < t < b + 0.05 for a, b in SPOKEN)
for k, a in enumerate(ev['acts']):
    t, cell, st = a['t'], a['cell'], a['style']; vk = VOICE[st]
    g, dist, close = persp(t, cell)
    if g == 0: continue
    P = screen_pan(t, cell, a['x']); send = 0.12 + 0.35 * dist
    if a['kind'] in ('blast', 'shot'):
        z = ZAPS[st][k % len(ZAPS[st])]
        place('sfx', z, t - 0.02, (0.55 if a['kind'] == 'blast' else 0.35) * g * (1.6 if a['big'] else 1), pan=P, send=send, dist=dist, var=0.05)
        place('sfx', S['shadow_burst'], t + 0.02, 0.35 * g, pan=P * 1.2, send=send, dist=dist, var=0.1)
        if a['big']: place('sfx', lightning(0.9, 1.0), t, 0.7, send=0.3); place('sfx', S['punch_body_b'], t + 0.08, 0.6, send=0.3)
        if close: place('sfx', sub_thump(90, 40, 0.14), t, 0.35)
        pool = G.get(vk, [])
        if pool and not talking(t) and a['kind'] == 'blast' and rng.random() < (0.6 if close else 0.2) and (vk != 'inst' or rng.random() < 0.6):
            place('eff', pick(pool, vk), t - 0.08, (0.75 if close else 0.45) * g, pan=P * 0.35, send=send * 0.5, dist=dist, var=0.035)
    elif a['kind'] == 'flinch':
        place('sfx', S['body_hit'], t, 0.8 * g, pan=P, send=send, dist=dist, var=0.06); place('sfx', S['shadow_burst'], t, 0.4 * g, pan=P)
        if vk in PAIN and PAIN[vk] and not talking(t): place('eff', pick(PAIN[vk], vk + 'p'), t + 0.03, 0.85 * g, pan=P * 0.4, dist=dist, var=0.03)
    elif a['kind'] in ('block', 'shield'):
        place('sfx', shield_hit(480 + 60 * (k % 3), 0.8), t, (0.35 if a['kind'] == 'block' else 0.55) * g, pan=P, send=send + 0.1, dist=dist)
for a in ev['acts']:
    if a['style'] == 'foc' and a['kind'] == 'blast' and focus(a['t'] - 0.3) == a['cell']: place('sfx', S['sense'], a['t'] - 0.3, 0.2, send=0.2)

# ---------------- titan fists ----------------
for s in ev['slams']:
    t, cell, fate = s['t'], s['cell'], s['fate']
    g, dist, close = persp(t, cell)
    if g == 0 and fate not in ('crush', 'pin'): continue
    g = max(g, 0.6) if fate in ('crush', 'pin') else g
    place('sfx', S['whoosh_1'], t - 0.35, 0.4 * g, send=0.2, var=0.05)
    if fate in ('dodge', 'blink', 'crush'):
        place('sfx', S['crush'], t - 0.02, 0.9 * g, send=0.3, dist=dist); place('sfx', S['boom'], t, 0.5 * g, send=0.2, dist=dist); place('sfx', sub_thump(70, 30, 0.5), t, 0.7 * g)
        place('sfx', S['debris'], t + 0.1, 0.3 * g, length=1.2, send=0.25, dist=dist)
    if fate == 'blink':
        place('sfx', tele_zip(), t - 0.22, 0.4 * g, pan=-0.2, dist=dist); place('sfx', rev(tele_zip()), t - 0.12, 0.3 * g, pan=-0.4, dist=dist)
    if fate == 'dodge' and close and G['ego']: place('eff', pick(G['ego'], 'ego'), t - 0.3, 0.6)
    if fate in ('block', 'press'):
        place('sfx', S['punch_body_a'], t, 0.7 * g, send=0.3, dist=dist); place('sfx', shield_hit(380, 1.2), t, 0.7 * g, send=0.3, dist=dist); place('sfx', sub_thump(70, 30, 0.4), t, 0.6 * g)
    if fate == 'counter':
        place('sfx', S['punch_heavy_1'], t, 0.8 * g, send=0.3, dist=dist); place('sfx', S['crack'], t + 0.02, 0.6 * g, send=0.3, dist=dist)
    if fate == 'pin':
        place('sfx', S['punch_body_b'], t, 0.9, send=0.3); place('sfx', sub_thump(60, 28, 0.6), t, 0.8); place('sfx', loop(S['grind'], BURST - t), t, 0.3, fin=0.1, fout=0.05)

# ---------------- eliminations ----------------
for o in ev['outs']:
    place('sfx', S['stamp'], o['t'] + 0.15, 0.55, send=0.15)
place('sfx', S['crack'], 21.7, 0.5, send=0.3); place('sfx', S['crack'], 22.3, 0.6, send=0.3)
place('sfx', S['shatter'], 22.85, 0.7, length=1.2, send=0.3); place('sfx', shield_hit(900, 0.6), 22.85, 0.6)
def V(n, d='ep2'): return rd(f'{d}/{n}.wav')
place('vo', V('ego1'), 1.8, 0.9, send=0.06)
place('vo', V('ego_crush'), 8.9, 0.85, 0.55, fout=0.02, send=0.1)
place('vo', V('inst1'), 6.0, 0.95, send=0.06)
if G['inst']: place('eff', G['inst'][0], 13.97, 0.8)
place('vo', V('rage_come'), 10.5, 0.9, send=0.06)
place('vo', V('conf1'), 20.5, 0.95, send=0.06)
place('vo', V('conf_crush'), 22.7, 0.85, 0.32, fout=0.02, send=0.06)
place('vo', V('rage1'), 24.0, 0.95, send=0.06)
place('vo', V('rage_enough'), 26.0, 1.0, send=0.08)
rb = sorted(aglob('ep2b/rage_breath_*.wav'))
if rb: place('eff', rd(rb[0]), 25.2, 0.45, 0.75, fin=0.05, fout=0.2, send=0.08)
place('eff', synth_pant(4, 0.3), 21.6, 0.25, fout=0.2, send=0.1)

# ---------------- finale ----------------
place('sfx', S['power_up'], BURST - 2.0, 0.6, fout=0.05, send=0.2)
for k in range(8): place('sfx', lightning(0.4, 0.3), PIN + 0.7 + k * 0.17, 0.18 + 0.04 * k, pan=rng.uniform(-0.6, 0.6))
place('sfx', S['riser'], BURST - len(S['riser']) / SR + 0.05, 0.45, fout=0.05)
place('sfx', lightning(2.0, 2.0), BURST, 0.9, send=0.4); place('sfx', S['fire_nova'], BURST, 0.6, send=0.3)
place('sfx', S['boom'], BURST, 0.8, send=0.3); place('sfx', sub_thump(80, 26, 1.0, 1), BURST, 0.9)
place('sfx', S['giant_roar'], BURST + 0.15, 0.7, send=0.4); place('sfx', S['giant_burst'], BURST + 0.5, 0.6, send=0.35)
place('sfx', S['shatter'], BURST + 0.05, 0.6, send=0.3); place('sfx', S['debris'], BURST + 0.6, 0.45, send=0.25)
place('sfx', S['win_hit'], 27.6, 0.72, send=0.25)
place('sfx', S['end_hit'], 30.25, 0.6, send=0.3)
place('vo', V('narr2', 'vo3'), 30.55, 0.9, send=0.05)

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
