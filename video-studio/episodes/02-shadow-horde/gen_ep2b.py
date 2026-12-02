import json, subprocess, os, sys

OUT = 'ep2b'
os.makedirs(OUT, exist_ok=True)
V = {'ego': 'TX3LPaxmHKxFdv7VOQHJ', 'rage': 'pNInz6obpgDQGcFmaJgB', 'conf': 'IKne3meq5aSn9XLyUdCD', 'inst': 'N2lVS1w4EtoT3dr4eOWO'}

# long takes in each character's own voice; sliced into single grunts afterwards
TTS = [
    ('rage_eff', 'rage', '[grunting with effort] Hngh! ... [angry grunt] Rah! ... [grunts] Hah! ... [effort grunt] Ugh! ... [furious grunt] Raagh! ... [grunts] Huh! ... [growls] Grrah! ... [grunting] Hngh!'),
    ('rage_pain', 'rage', '[pained grunt] Ugh! ... [grunts in pain] Agh! ... [groans] Nngh! ... [pained grunt] Hrk!'),
    ('rage_breath', 'rage', '[heavy angry breathing through teeth] Hhhh... hhhh... hhhh... hhhh... hhhh...'),
    ('ego_eff', 'ego', '[shouts] Hyah! ... [grunts] Hup! ... [cocky grunt] Hah! ... [effort] Hiyah! ... [grunts] Ha! ... [shouts] Yah!'),
    ('ego_pain', 'ego', '[surprised pained yelp] Ow! ... [grunts in pain] Ugh! ... [gasps] Hk!'),
    ('conf_eff', 'conf', '[grunts] Hah! ... [effort grunt] Hup! ... [grunts] Ngh! ... [exhales sharply] Hff! ... [grunts] Hah! ... [effort] Hyuh!'),
    ('conf_pain', 'conf', '[pained grunt] Ugh! ... [grunts in pain] Agh! ... [struggling] Nngh!'),
    ('conf_breath', 'conf', '[panting heavily, exhausted] Hah... hah... hah... hah... hah...'),
    ('inst_eff', 'inst', '[sharp exhale] Hff! ... [short grunt] Hm! ... [sharp exhale] Tsh! ... [quick exhale] Hf! ... [grunts] Hup! ... [sharp exhale] Hff!'),
]
SFX = [
    ('punch_face_a', 'realistic movie fight punch to the face, hard knuckle impact with meaty slap, film foley, dry, no music', 0.7),
    ('punch_face_b', 'brutal realistic jab to the jaw, crisp meaty smack, hollywood fight foley, dry, no music', 0.7),
    ('punch_body_a', 'heavy hook punch to the body, deep meaty thud, realistic film fight foley, dry, no music', 0.7),
    ('punch_body_b', 'powerful uppercut impact, bone crunch and thump, realistic action movie foley, dry, no music', 0.7),
    ('kick_real', 'heavy kick to the chest, deep realistic thud with cloth snap, film fight foley, dry, no music', 0.8),
    ('cloth_a', 'fast clothing swish from a quick punch, realistic cloth whoosh foley, close, no music', 0.5),
    ('cloth_b', 'quick jacket sleeve whoosh, fast arm movement, foley, no music', 0.5),
    ('steps_fight', 'fast footsteps and shoe scuffs on a stone floor during a fist fight, realistic foley, no music', 6.0),
    ('creature_run', 'many small creatures running fast on stone, scuttling clawed footsteps approaching, no music', 8.0),
    ('shadow_die_a', 'dark creature dying with a short guttural hiss as it evaporates into smoke, no music', 1.0),
    ('shadow_die_b', 'demonic shadow creature dissolving with a raspy dying screech and smoke whoosh, no music', 1.0),
    ('room_tone', 'dark underground stone chamber room tone, low eerie wind and distant rumble, no music', 10.0),
]


def post(url, body, path):
    r = subprocess.run(['curl', '-s', '-o', path, '-w', '%{http_code}', '-X', 'POST', url, '-H', 'xi-api-key: proxy-injected',
                        '-H', 'Content-Type: application/json', '-d', json.dumps(body)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return r.stdout


def conv(src, dst):
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', src, '-ar', '44100', '-ac', '2', dst], check=True)


only = set(sys.argv[1:])
for cid, who, text in TTS:
    if only and cid not in only: continue
    for take in range(2):
        mp3 = f'{OUT}/{cid}_{take}.mp3'
        code = post(f'https://api.elevenlabs.io/v1/text-to-speech/{V[who]}?output_format=mp3_44100_128', {'text': text, 'model_id': 'eleven_v3', 'voice_settings': {'stability': 0.0}}, mp3)
        if code != '200': print(cid, take, 'HTTP', code, flush=True); continue
        conv(mp3, f'{OUT}/{cid}_{take}.wav'); print(cid, take, 'ok', flush=True)
for name, prompt, dur in SFX:
    if only and name not in only: continue
    mp3 = f'{OUT}/{name}.mp3'
    code = post('https://api.elevenlabs.io/v1/sound-generation', {'text': prompt, 'duration_seconds': dur, 'prompt_influence': 0.75}, mp3)
    if code != '200': print(name, 'HTTP', code, flush=True); continue
    conv(mp3, f'{OUT}/{name}.wav'); print(name, 'ok', flush=True)
