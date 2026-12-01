import json, wave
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
ev = json.load(open(EVENTS))
DUR = ev['duration']; N = int(DUR * SR)
FINAL, SHATTER = ev['final'], ev['shatter']
rng = np.random.default_rng(3)


S = {n: rd(f'sfx/{n}.wav') for n in ['punch_heavy_1', 'punch_heavy_2', 'punch_heavy_3', 'punch_light_1', 'punch_light_2', 'swing_1', 'swing_2', 'crack', 'grind', 'crush', 'stamp', 'whoosh_1', 'whoosh_2', 'boom', 'riser', 'power_up', 'shatter', 'debris', 'win_hit', 'end_hit', 'tension_bed']}
sfx = np.zeros((N, 2)); bed = np.zeros((N, 2)); vo = np.zeros((N, 2))


def place(buf, sig, t, gain=1.0, length=None, fin=0.005, fout=0.02, pan=0.0):
    v = sig if length is None else sig[:int(length * SR)]
    v = v.copy()
    a, b = int(fin * SR), int(fout * SR)
    if a: v[:a] *= np.linspace(0, 1, a)[:, None]
    if b: v[-b:] *= np.linspace(1, 0, b)[:, None]
    if pan: v[:, 0] *= 1 - max(pan, 0); v[:, 1] *= 1 + min(pan, 0)
    i = int(t * SR)
    if i < 0: v = v[-i:]; i = 0
    j = min(N, i + len(v)); buf[i:j] += v[:j - i] * gain


def loop(sig, length, xf=0.6):
    out = np.zeros((int(length * SR), 2)); x = int(xf * SR); pos = 0; seg = sig.copy()
    ramp = np.linspace(0, 1, x)[:, None]
    while pos < len(out):
        s = seg.copy(); s[:x] *= ramp; s[-x:] *= ramp[::-1]
        j = min(len(out), pos + len(s)); out[pos:j] += s[:j - pos]; pos += len(s) - x
    return out


def focus(t):
    f = 'g'
    for ct, k in ev['cams']:
        if ct <= t: f = k
    return f


# --- beds ---
tens = loop(S['tension_bed'], SHATTER + 0.2)
tens *= np.linspace(0.55, 1.0, len(tens))[:, None]
place(bed, tens, 0, 0.42, fout=0.25)
grind = loop(S['grind'], SHATTER)
place(bed, grind, 0, 0.3, fout=0.1)

# --- hook ---
place(sfx, S['boom'], 0.0, 0.75)

# --- camera whooshes ---
for i, (ct, k) in enumerate(ev['cams']):
    if ct == 0: continue
    place(sfx, S['whoosh_1' if i % 2 else 'whoosh_2'], ct - 0.18, 0.42, pan=0.25 if i % 2 else -0.25)

# --- punches ---
pans = {0: -0.3, 1: 0.3, 2: -0.3, 3: 0.3}
for k, h in enumerate(ev['hits']):
    t, s, cell = h['t'], h['s'], h['cell']
    f = focus(t)
    fg = 1.0 if f == cell else (0.32 if f == 'g' else 0.0)
    if h['final']:
        place(sfx, S['punch_heavy_1'], t, 1.0); place(sfx, S['punch_heavy_3'], t, 0.8); place(sfx, S['boom'], t, 0.6)
        continue
    if fg == 0: continue
    pan = 0 if fg == 1 else pans[cell]
    name = ['punch_heavy_1', 'punch_heavy_2', 'punch_heavy_3'][k % 3] if s >= 0.6 else ['punch_light_1', 'punch_light_2'][k % 2]
    place(sfx, S[name], t - 0.01, fg * (0.3 + 0.6 * min(s, 1.0)), pan=pan)
    if fg == 1:
        place(sfx, S['swing_1' if k % 2 else 'swing_2'], t - 0.16, 0.28 * min(s, 1.0), length=0.2)
        if s >= 0.85 and k % 2 == 0: place(sfx, S['crack'], t + 0.02, 0.3)

# --- eliminations ---
for o in ev['outs']:
    place(sfx, S['crush'], o['t'] - 0.03, 0.95)
    place(sfx, S['stamp'], o['t'] + 0.12, 0.6)

# --- finale ---
place(sfx, S['riser'], FINAL - len(S['riser']) / SR + 0.05, 0.55, fout=0.05)
place(sfx, S['power_up'], FINAL - 0.9, 0.7, fout=0.05)
place(sfx, S['shatter'], SHATTER, 1.0)
place(sfx, S['debris'], SHATTER + 0.35, 0.55, fin=0.2)
place(sfx, S['boom'], SHATTER, 0.7)
place(sfx, S['win_hit'], 29.2, 0.75)
place(sfx, S['end_hit'], 32.5, 0.6)

# --- voices (from the v3 performance) ---
def vr(n):
    return rd(f'vo3/{n}.wav')
for n, t, g, ln, fo in [('grid_strain', 0.0, 0.3, 1.6, 0.25), ('grid_strain', 4.9, 0.3, 1.1, 0.25), ('grid_strain', 9.4, 0.3, 1.8, 0.25),
                         ('grid_strain', 16.0, 0.3, 1.6, 0.25), ('grid_strain', 21.7, 0.3, 1.6, 0.25), ('disc_strain', 25.4, 0.3, 3.4, 0.3)]:
    place(vo, vr(n), t, g, ln, fin=0.15, fout=fo)
V = 0.9
for n, t, g, ln, fo in [('ego1', 1.8, V, None, .03), ('ego_laugh', 3.78, .7 * V, None, .03), ('lazy', 6.2, V, None, .03),
                         ('lazy_crush', 9.55, .9 * V, .5, .02), ('doubt', 11.4, V, None, .03), ('doubt_breath', 14.75, .7 * V, 1.2, .3),
                         ('doubt_crush', 16.2, .9 * V, None, .02), ('ego2', 17.8, V, None, .03), ('ego3', 19.75, V, None, .03),
                         ('ego_crush', 21.78, .9 * V, .45, .02), ('disc_grunt', 23.4, .85 * V, None, .03), ('disc1', 24.0, V, None, .03),
                         ('disc2', 25.5, V, None, .03), ('disc_roar', 28.92 - 0.98, V, None, .05), ('disc_breath', 29.05, .6 * V, 1.0, .35),
                         ('narr1', 30.0, .95 * V, None, .03), ('narr2', 32.8, .95 * V, None, .03)]:
    place(vo, vr(n), t, g, ln, fout=fo)

# --- duck beds + sfx under dialogue ---
lvl = np.abs(vo).max(1); k = int(0.15 * SR)
env = np.convolve((lvl > 0.05).astype(float), np.ones(k) / k, 'same')
duck = 1 - 0.5 * np.clip(env * 3, 0, 1)
mix = bed * duck[:, None] * 0.8 + sfx * (0.55 + 0.45 * duck)[:, None] + vo * 1.1
fade = np.ones(N); fade[-int(0.3 * SR):] = np.linspace(1, 0, int(0.3 * SR))
mix *= fade[:, None]
mix /= np.percentile(np.abs(mix), 99.95) + 1e-9
mix = np.tanh(mix * 1.1) / np.tanh(1.1) * 0.95
with wave.open(OUTWAV, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix * 32767).astype('<i2').tobytes())
print('ok')
