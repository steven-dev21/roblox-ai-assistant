import json, subprocess, os, sys

OUT = 'vo3'
LIAM, CHRIS, WILL, ADAM, DANIEL = 'TX3LPaxmHKxFdv7VOQHJ', 'iP95p4xoKVk53GoZ742B', 'bIHbv24MWmeRgasZH58o', 'pNInz6obpgDQGcFmaJgB', 'onwK4e9ZLuTAKqWW03F9'

# id, voice, text, stability, max seconds
TTS = [
    ('ego1', LIAM, '[scoffs] Is that ALL you\'ve got?', 0.5, 2.1),
    ('ego_laugh', LIAM, '[laughs smugly] Heh heh.', 0.0, 0.9),
    ('lazy', CHRIS, '[groans] Ughhh... [sighs] do I have to?', 0.5, 2.2),
    ('lazy_yawn', CHRIS, '[yawns loudly]', 0.0, 1.0),
    ('lazy_crush', CHRIS, '[yelps] Ah-!', 0.0, 0.5),
    ('doubt', WILL, '[nervous, shaky] I... [whimpers] I don\'t think I can...', 0.5, 2.4),
    ('doubt_breath', WILL, '[panicked breathing] Hhh... hhh... hhh...', 0.0, 1.2),
    ('doubt_crush', WILL, '[screams] AAAH-!', 0.0, 0.6),
    ('ego2', LIAM, '[strained, angry] Nobody beats ME!', 0.5, 1.4),
    ('ego3', LIAM, '[panicked, straining] No! Not like THIS!', 0.5, 1.6),
    ('ego_crush', LIAM, '[screams] NOOO-!', 0.0, 0.6),
    ('disc_grunt', ADAM, '[grunting with effort] Nnngh!', 0.0, 0.8),
    ('disc1', ADAM, '[strained] One more rep.', 0.5, 1.3),
    ('disc2', ADAM, '[straining hard] Again. [grunts] And again!', 0.5, 2.0),
    ('disc_roar', ADAM, '[roars with effort] RAAAAGH!', 0.0, 1.0),
    ('disc_breath', ADAM, '[exhales] [heavy breathing] Hhh... hhh...', 0.0, 1.2),
    ('narr1', DANIEL, 'Discipline wins.', 0.5, 2.0),
    ('narr2', DANIEL, 'Which one are you?', 0.5, 1.7),
]
SFX = [
    ('grid_strain', 'several men grunting and straining while pushing heavy stone walls, effort sounds, close, no music', 5.0),
    ('disc_strain', 'one man grunting and groaning with intense physical effort, pushing something extremely heavy, no music', 3.0),
]


def curl(url, body, path):
    code = subprocess.run(['curl', '-s', '-o', path, '-w', '%{http_code}', '-X', 'POST', url,
                           '-H', 'xi-api-key: proxy-injected', '-H', 'Content-Type: application/json',
                           '-d', json.dumps(body)], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
    return code


def trim(src, dst):
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', src, '-ar', '44100', '-ac', '2', '-af',
                    'silenceremove=start_periods=1:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_threshold=-42dB,areverse,highpass=f=70',
                    dst], check=True)
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', dst],
                                capture_output=True, text=True).stdout.strip() or 0)


only = set(sys.argv[1:])
os.makedirs(OUT, exist_ok=True)
for cid, voice, text, stab, mx in TTS:
    if only and cid not in only: continue
    best = None
    for take in range(3):
        mp3 = f'{OUT}/{cid}_{take}.mp3'
        code = curl(f'https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128',
                    {'text': text, 'model_id': 'eleven_v3', 'voice_settings': {'stability': stab}}, mp3)
        if code != '200':
            print(cid, 'HTTP', code, open(mp3, errors='ignore').read()[:200]); continue
        d = trim(mp3, f'{OUT}/{cid}_{take}.wav')
        print(f'{cid} take{take} {d:.2f}s (max {mx})')
        if d >= 0.25 and (best is None or abs(d - mx * 0.8) < abs(best[1] - mx * 0.8)) and d <= mx * 1.25:
            best = (take, d)
        if best and best[1] <= mx: break
    if best:
        os.replace(f'{OUT}/{cid}_{best[0]}.wav', f'{OUT}/{cid}.wav'); print('  ->', cid, best)
    else:
        print('  !! no usable take for', cid)

for cid, prompt, dur in SFX:
    if only and cid not in only: continue
    mp3 = f'{OUT}/{cid}.mp3'
    code = curl('https://api.elevenlabs.io/v1/sound-generation', {'text': prompt, 'duration_seconds': dur, 'prompt_influence': 0.6}, mp3)
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', mp3, '-ar', '44100', '-ac', '2', f'{OUT}/{cid}.wav'], check=True)
    print(cid, code)
