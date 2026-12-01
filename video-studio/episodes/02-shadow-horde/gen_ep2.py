import json, subprocess, os, sys

OUT = 'ep2'
os.makedirs(OUT, exist_ok=True)
LIAM, ADAM, DANIEL = 'TX3LPaxmHKxFdv7VOQHJ', 'pNInz6obpgDQGcFmaJgB', 'onwK4e9ZLuTAKqWW03F9'
CHARLIE, CALLUM, CHRIS, WILL = 'IKne3meq5aSn9XLyUdCD', 'N2lVS1w4EtoT3dr4eOWO', 'iP95p4xoKVk53GoZ742B', 'bIHbv24MWmeRgasZH58o'
VOICE = {'ego': [LIAM], 'rage': [ADAM], 'conf': [CHARLIE, WILL], 'inst': [CALLUM, CHRIS], 'narr': [DANIEL]}

# id, who, text, stability, max seconds
TTS = [
    ('ego1', 'ego', '[laughs arrogantly] Is this ALL of you?', 0.5, 2.6),
    ('ego_hyah', 'ego', '[shouts] Hyah!', 0.0, 0.6),
    ('ego_crush', 'ego', '[screams] Wait- NO-!', 0.0, 0.9),
    ('inst1', 'inst', "[whispers] Don't think... [calm] move.", 0.5, 2.8),
    ('inst2', 'inst', '[whispers] I see you.', 0.5, 1.2),
    ('inst_breath', 'inst', '[slow controlled breathing] Hhhh... hhhh...', 0.0, 2.0),
    ('inst_hff', 'inst', '[sharp exhale] Hff!', 0.0, 0.5),
    ('conf1', 'conf', "[confident] I've got this. I've got this!", 0.5, 2.0),
    ('conf2', 'conf', "[panicked] There's too many!", 0.5, 1.4),
    ('conf_crush', 'conf', '[screams] AAAAH-!', 0.0, 0.8),
    ('conf_hah', 'conf', '[grunts] Hah!', 0.0, 0.5),
    ('rage1', 'rage', '[shouting furiously] YOU WANT MORE?!', 0.5, 2.0),
    ('rage_come', 'rage', '[angry, straining] Come ON!', 0.5, 1.0),
    ('rage_enough', 'rage', '[roaring with fury] ENOUGH!!!', 0.0, 1.3),
    ('rage_grunt', 'rage', '[angry grunt] RAH!', 0.0, 0.5),
    ('narr1', 'narr', 'Rage and Instinct... survive.', 0.5, 2.6),
]
SFX = [
    ('shadow_burst', 'dark shadow creature dissolving into black smoke, magical poof with whoosh and hiss, no music', 1.0),
    ('shadow_screech', 'shadow demon creature short hissing screech, dark and creepy, no music', 1.0),
    ('horde', 'large horde of dark demonic shadow creatures approaching, growling hissing and screeching crowd, ominous ambience, no music', 12.0),
    ('swarm', 'dark swarm engulfing someone, rushing whoosh of many shadow creatures piling on, demonic hiss, no music', 1.5),
    ('body_hit', 'character takes a hard hit to the body, heavy thud impact, fight foley, no voice, no music', 0.6),
    ('kick', 'powerful martial arts kick impact with whoosh, fight sound, no music', 0.7),
    ('fire_punch', 'fiery punch impact with flame burst whoosh, fire fight hit, no music', 0.9),
    ('fire_charge', 'roaring fire building up and intensifying, inferno charge rising, no music', 2.5),
    ('fire_nova', 'massive fire explosion blast, huge fireball burst with roaring flames and shockwave, cinematic, no music', 3.5),
    ('sense', 'subtle sci-fi sonar pulse with heartbeat thump, sixth sense ping, no music', 0.8),
    ('slowmo', 'time slowing down effect, deep slow motion whoosh with reverse swell, no music', 1.5),
    ('giant_roar', 'giant shadow monster deep demonic roar, huge creature, no music', 2.0),
    ('giant_burst', 'giant monster exploding into dark smoke, massive dark magic burst with deep boom, no music', 2.5),
    ('portal', 'dark portal opening, deep ominous rumble whoosh, shadows spawning, no music', 2.5),
]


def post(url, body, path):
    r = subprocess.run(['curl', '-s', '-o', path, '-w', '%{http_code}', '-X', 'POST', url, '-H', 'xi-api-key: proxy-injected',
                        '-H', 'Content-Type: application/json', '-d', json.dumps(body)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return r.stdout


def trim(src, dst, trim_sil=True):
    af = 'silenceremove=start_periods=1:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_threshold=-42dB,areverse,highpass=f=70' if trim_sil else 'anull'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', src, '-ar', '44100', '-ac', '2', '-af', af, dst], check=True)
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', dst], capture_output=True, text=True).stdout.strip() or 0)


only = set(sys.argv[1:])
for cid, who, text, stab, mx in TTS:
    if only and cid not in only: continue
    best = None
    for take in range(4):
        voice = VOICE[who][0]
        mp3 = f'{OUT}/{cid}_{take}.mp3'
        code = post(f'https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128', {'text': text, 'model_id': 'eleven_v3', 'voice_settings': {'stability': stab}}, mp3)
        if code == '404' and len(VOICE[who]) > 1:
            print(cid, 'voice missing, falling back', flush=True); VOICE[who].pop(0); continue
        if code != '200':
            print(cid, 'HTTP', code, open(mp3, errors='ignore').read()[:160], flush=True); continue
        d = trim(mp3, f'{OUT}/{cid}_{take}.wav')
        print(f'{cid} take{take} {d:.2f}s (max {mx})', flush=True)
        if d >= 0.25 and (best is None or abs(d - mx * 0.8) < abs(best[1] - mx * 0.8)): best = (take, d)
        if best and best[1] <= mx: break
    if best:
        subprocess.run(['cp', f'{OUT}/{best[0] and f"{cid}_{best[0]}" or f"{cid}_0"}.wav', f'{OUT}/{cid}.wav'])
        print('  ->', cid, best, flush=True)
for name, prompt, dur in SFX:
    if only and name not in only: continue
    mp3 = f'{OUT}/{name}.mp3'
    code = post('https://api.elevenlabs.io/v1/sound-generation', {'text': prompt, 'duration_seconds': dur, 'prompt_influence': 0.7}, mp3)
    if code != '200': print(name, 'HTTP', code, flush=True); continue
    trim(mp3, f'{OUT}/{name}.wav', False); print(name, 'ok', flush=True)
print('voices used', json.dumps({k: v[0] for k, v in VOICE.items()}))
