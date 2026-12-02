import json, subprocess, os, sys

OUT = 'sfx'
os.makedirs(OUT, exist_ok=True)
# name, prompt, seconds
SFX = [
    ('punch_heavy_1', 'single heavy punch impact hitting a solid stone brick wall, powerful deep thud with rock crunch, cinematic fight sound, dry, no music', 0.8),
    ('punch_heavy_2', 'one brutal fist punch slamming into concrete wall, heavy body hit, crunchy impact, cinematic action foley, no music', 0.8),
    ('punch_heavy_3', 'powerful single punch impact on stone, bassy thump with crack, anime fight hit sound effect, no music', 0.8),
    ('punch_light_1', 'single quick light punch hitting a stone wall, short tight impact, foley, no music', 0.5),
    ('punch_light_2', 'one short soft punch thump against a wall, close foley, no music', 0.5),
    ('swing_1', 'single fast punch swing whoosh through air, sharp swish, close, no music', 0.5),
    ('swing_2', 'quick fist swoosh, fast arm movement whoosh, no music', 0.5),
    ('crack', 'stone wall cracking under impact, sharp rock crack and small crumble, no music', 1.0),
    ('grind', 'massive heavy stone wall slowly sliding and grinding across a stone floor, continuous deep rumbling scrape, no music', 12.0),
    ('crush', 'huge stone wall slamming shut and crushing, massive deep boom with debris and dust, cinematic impact, no music', 2.0),
    ('stamp', 'dramatic punchy cinematic hit for a title stamp, short boom with metallic snap, trailer impact, no music', 1.2),
    ('whoosh_1', 'cinematic camera whoosh transition, fast deep swoosh pass by, no music', 1.0),
    ('whoosh_2', 'fast airy whoosh transition sound effect, swish pass, no music', 0.8),
    ('boom', 'deep cinematic trailer boom hit with heavy sub bass and long tail, no music', 3.0),
    ('riser', 'intense cinematic riser building tension, rising whoosh and strings swell ending abruptly, no music drums', 3.5),
    ('power_up', 'energy power up charging sound, rising electric aura whoosh, anime power charge, no music', 2.0),
    ('shatter', 'massive stone wall exploding and shattering into pieces, enormous cinematic impact with rocks and debris falling and scattering, no music', 4.0),
    ('debris', 'small rocks pebbles and dust falling after an explosion, settling debris, no music', 3.0),
    ('win_hit', 'epic triumphant cinematic victory hit with brass and choir swell, heroic stinger', 4.0),
    ('end_hit', 'soft deep cinematic bass hit with reverb tail, subtle', 2.5),
    ('tension_bed', 'dark tense cinematic underscore, low pulsing drums and ominous drones, suspenseful fight scene, no vocals', 22.0),
]


def post(url, body, path):
    r = subprocess.run(['curl', '-s', '-o', path, '-w', '%{http_code}', '-X', 'POST', url, '-H', 'xi-api-key: proxy-injected',
                        '-H', 'Content-Type: application/json', '-d', json.dumps(body)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return r.stdout


only = set(sys.argv[1:])
for name, prompt, dur in SFX:
    if only and name not in only: continue
    mp3 = f'{OUT}/{name}.mp3'
    code = post('https://api.elevenlabs.io/v1/sound-generation', {'text': prompt, 'duration_seconds': dur, 'prompt_influence': 0.7}, mp3)
    if code != '200':
        print(name, 'HTTP', code, open(mp3, errors='ignore').read()[:200], flush=True); continue
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', mp3, '-ar', '44100', '-ac', '2', f'{OUT}/{name}.wav'], check=True)
    print(name, 'ok', flush=True)

# try the music endpoint for a proper score; fall back to the SFX bed if not permitted
for name, prompt, ms in [
    ('music_tension', 'Dark intense cinematic fight score, pounding taiko drums and low staccato strings, building tension and urgency, no vocals', 29000),
    ('music_victory', 'Short triumphant heroic cinematic finale, big brass and drums resolving, uplifting, no vocals', 6000),
]:
    if only and name not in only: continue
    mp3 = f'{OUT}/{name}.mp3'
    code = post('https://api.elevenlabs.io/v1/music', {'prompt': prompt, 'music_length_ms': ms}, mp3)
    if code == '200':
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', mp3, '-ar', '44100', '-ac', '2', f'{OUT}/{name}.wav'], check=True)
        print(name, 'ok', flush=True)
    else:
        print(name, 'HTTP', code, open(mp3, errors='ignore').read()[:200], flush=True)
