# Inner Arena: video studio

Short vertical videos where emotions fight to survive (series tag: **#whosurvives**).
Everything is generated from code. Animation is a canvas scene rendered with headless Chromium.
Sound is ElevenLabs raw material that a numpy mixer slices, layers and masters.

```
./make_episode.sh episodes/02-shadow-horde   # -> build/02-shadow-horde/02-shadow-horde.mp4
```

**High quality:** `HQ=1 ./make_episode.sh episodes/06-horde-returns` renders at 1440×2560. It renders at 120 fps and blends pairs of frames into 60 fps for motion blur, adds hit-stop on heavy close-up hits, and pipes frames straight into a CRF 14 encode. It takes about 6–7 minutes per episode. Use this for uploads: YouTube gives 1440p uploads its better-quality encoding.

Requirements: Node with Playwright and Chromium, Python 3 with numpy, and ffmpeg.
A full build takes about 40 seconds.

| Folder | What it holds |
|---|---|
| `engine/` | `render.js` (scene → frames) and `export_events.js` (scene → timeline JSON for the mixer) |
| `episodes/NN-name/` | `scene.html` (the animation), `mix.py` (sound design), `gen_*.py` (ElevenLabs generation used for that episode) |
| `audio/` | Every sound used so far, as FLAC: `sfx/` shared hits and booms, `ep2b/` realistic foley and effort takes, `vo3/` + `ep2/` voice lines |
| `branding/` | Profile pictures (`pfp_a.png` is the main one) and their source |

---

## The style (keep this for every episode)

### Format
- 1080×1920, 30 fps, **27–35 s**, loops back to the opening frame.
- **2×2 grid of cells**, one character per cell, all facing the same threat.
- The camera alternates **grid → close-up → grid** with smooth 0.42 s zooms, never hard cuts.
- Each close-up is 3–5 s and built around one voice line.
- **Beat sheet:**
  1. **Hook (0–1.6 s):** "WHO SURVIVES?" plus a subtitle over the fighting grid.
  2. **Intros:** close-ups of 2–3 characters. Show the eventual winner early.
  3. **Eliminations:** close-up of the struggle, cut to grid, then the elimination and an **OUT** stamp.
  4. **Climax:** the winner's power moment. Darken the screen, charge up, two inverted "impact frames", then the explosion.
  5. **Title:** "<NAME> WINS" or "<A> & <B> SURVIVE", plus the narrator.
  6. **End card:** "WHICH ONE ARE YOU?" with the colored cast names and "Tell me in the comments".

### Look
- Dark backgrounds (navy or violet), white stick figures with a **colored glow** in each character's color.
- Faces: two eyes, brows and a mouth on the right side of the head. Expressions change (smug, scared, shout, squint, teeth).
- Each character has **one color and one aura**:

| Character | Color | Signature |
|---|---|---|
| Rage | `#EF4444` | Fire aura, burning fists, fire bursts on hits |
| Confidence | `#FBBF24` | Gold aura, steady |
| Instinct | `#4ADE80` | Sense rings before attacks, glowing eyes, afterimages |
| Ego | `#E879F9` (ep2) / `#FBBF24` (ep1) | Sparkles, showboating (flex, kicks) |
| Discipline | `#2DD4BF` | Rising energy streaks, rhythmic punches |
| Doubt | `#60A5FA` | Shaking, sweat drops |
| Laziness | `#A78BFA` | Floating "z"s, slow swings |

- Captions: Inter Black, white with a dark outline, speaker name above in its color, at **y = 1560**, which keeps them above TikTok's bottom UI.
- Keep everything important away from the right edge (the TikTok buttons) and the bottom 300 px.

### Combat and VFX
- Characters **fight back**. Every action has windup, strike, hold and recoil, and the body leans into the hit.
- On every hit:
  - Flash, starburst, a shockwave ring, sparks, debris or smoke.
  - A motion smear on the striking arm.
  - Camera shake plus a small zoom punch, but only for the character in focus.
- Focus lines in frenzy moments. Before the climax: screen darkens, then two inverted frames, then the release.

### Sound
- **Every punch is layered:**
  - a realistic film punch (`ep2b/punch_*`)
  - a heavy hit underneath on strong punches
  - a synthesized low thump and a sharp crack layer, made in `mix.py`
  - a cloth swish on the windup
  - small random pitch changes, so no two hits sound the same
- **Grunts** come from long ElevenLabs v3 effort takes in each character's own voice, which `mix.py` slices automatically.
  - They play on about 75% of close-up hits, just before the impact, and never over dialogue.
  - Pain grunts play when a character is hit.
- **Perspective:** close-ups are loud and dry. Grid shots are quieter, muffled, with more room echo and panned to the cell's side. Stereo panning follows where the hit lands on screen.
- **Beds:** tension underscore, room tone, threat ambience and fight footsteps under close-ups. Everything ducks under dialogue.
- **Master:** about -14 LUFS, -1 dBTP (done by `make_episode.sh`).

### Voices (ElevenLabs, `eleven_v3`)

| Role | Voice | Voice ID |
|---|---|---|
| Ego | Liam | `TX3LPaxmHKxFdv7VOQHJ` |
| Rage / Discipline | Adam | `pNInz6obpgDQGcFmaJgB` |
| Confidence | Charlie | `IKne3meq5aSn9XLyUdCD` |
| Instinct | Callum | `N2lVS1w4EtoT3dr4eOWO` |
| Doubt | Will | `bIHbv24MWmeRgasZH58o` |
| Laziness | Chris | `iP95p4xoKVk53GoZ742B` |
| Narrator | Daniel | `onwK4e9ZLuTAKqWW03F9` |

- Use audio tags for performance, for example `[grunting]`, `[screams]`, `[whispers]`, `[shouting furiously]`.
- Stability 0.5 for lines, 0.0 for screams and grunts.
- Cut screams off hard at the moment of elimination.
- Lines need room. Time the close-ups to the voice clips, not the other way round.
- The API key is injected by the cloud environment's proxy (send `xi-api-key: proxy-injected`). Never commit a real key.

---

## Making a new episode
1. Copy the closest episode folder, for example `episodes/02-shadow-horde` → `episodes/03-<name>`.
2. Edit `scene.html`:
   - `CHARS` (names, colors, styles, enemy and threat schedule, who goes out and when)
   - `CAM` (shot list)
   - `CAPS` (captions)
   - the climax constants
3. Generate the new voice lines and any new effects with a `gen_*.py` (copy and edit the lists), then convert the files into `audio/`. Reuse the existing foley and grunt library wherever possible, since it costs no credits.
4. Update the voice cue list in `mix.py` to match the new lines.
5. Run `./make_episode.sh episodes/03-<name>` and check stills before posting.

## Posting
- Caption pattern: a short question hook plus 3–5 hashtags, for example *"Rage AND Instinct survived… but who would YOU be? 👇 #rage #instinct #mindset #animation #whosurvives"*.
- Pin a first comment asking people to vote (🔴 🟡 🟢 🟣).
- Bio: *"Your emotions fight to survive ⚔️ Which one are you? 👇 New battle daily"*.
