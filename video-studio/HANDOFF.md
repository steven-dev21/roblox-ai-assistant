# Handoff: Inner Arena / "Who Survives?" video channel

Paste this into a new chat, or tell it: *"Read `video-studio/HANDOFF.md` and `video-studio/README.md` on branch `claude/video-frame-analysis-m7nyzo` of `steven-dev21/roblox-ai-assistant`, then continue."*

## The channel
- **What it is:** a YouTube Shorts channel of 2D stick-figure "emotion" fights, short vertical videos of about 30 s.
- **Channel name:** Inner Arena.
- **Bio:** *"Your emotions fight to survive ⚔️ Which one are you? 👇 New battle daily"*
- **Results so far:**
  - The Shadow Horde episode got 1.6K views, 27 likes and +5 subscribers.
  - Falling Sky and The Titan reached about 1K each.
  - Fighting content does best, and **Rage** is the fan favourite.
- **What the owner asked for:** more fighting, better animation and quality, and no 3D (stay 2D). They said the old grid format felt repetitive, so we moved to a **1v1 tournament** format.

## Where everything is
- **Repo:** `steven-dev21/roblox-ai-assistant`, branch `claude/video-frame-analysis-m7nyzo`, folder `video-studio/`.
- **`README.md`:** the full style guide (format, look, VFX, sound rules, voice IDs) and how to build episodes.
- **Build commands:**
  - `HQ=1 ./make_episode.sh episodes/<folder>` builds an upload-quality video (1440×2560, 60 fps, motion blur, hit-stop).
  - Without `HQ=1` it's a fast 1080p, 30 fps preview.
- **Finishing pass:** an optional per-episode `postfx.txt` holds an ffmpeg grade (bloom, chromatic aberration, grain). It must start with `format=gbrp` and end with `format=yuv420p`, or the colours shift purple.
- **Audio:** `audio/` holds the sound library (FLAC). The mixers slice grunt takes automatically. Ep 8+ uses **Pedalboard** (`pip install pedalboard`) for mastering, and a phonk beat synthesised in `mix.py`.

## Episodes made
| # | Folder | Format / result |
|---|---|---|
| 1 | `01-walls` | Grid, walls close in. Discipline wins |
| 2 | `02-shadow-horde` | Grid, horde. Rage & Instinct survive (best performer) |
| 3 | `03-falling-sky` | Grid, ceiling and rocks. Instinct wins |
| 4 | `04-black-hole` | Grid, vortex. Confidence wins |
| 5 | `05-the-titan` | Grid, new powered cast. Vengeance wins |
| 6 | `06-horde-returns` | Grid, combos and a Shadow King boss. Rage wins |
| 7 | `07-tournament-rage-vs-ego` | **Tournament R1 M1**: 1v1, health bars, bracket. Rage wins |
| 8 | `08-tournament-instinct-vs-confidence` | **Tournament R1 M2**: rain rooftop, boxer vs agile, slow-mo, phonk. Instinct wins |

**Tournament bracket:**
- Quarterfinals: Rage vs Ego, Instinct vs Confidence, Vengeance vs Willpower, Discipline vs Ambition.
- **Next teased: SEMIFINAL, RAGE vs INSTINCT.** Match 2's ending promises this. The remaining quarterfinals (Vengeance vs Willpower, Discipline vs Ambition) haven't been made yet.

## Constraints to know
- **ElevenLabs credits are used up** (0 of 10,000). Until the owner tops up, reuse the saved voice lines and grunts in `audio/`. The API key is injected by the cloud environment proxy (`xi-api-key: proxy-injected`), and the key can't list voices or generate music.
- **Voices:**
  - Rage, Vengeance and Discipline use Adam.
  - Ego and Ambition use Liam.
  - Confidence and Willpower use Charlie.
  - Instinct and Focus use Callum.
  - The narrator is Daniel.
- **Cloud machine:** 4 CPUs and no GPU, so HQ renders take about 4–12 minutes each.

## Posting pattern
- Caption: a short question hook plus 3–5 hashtags, always including `#whosurvives` or `#tournament`.
- Pick a cover frame mid-hit with a caption visible (red, angry characters perform best).
- Pin a "vote below" comment.
