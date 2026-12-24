# ORION MEDIA 2.0 — MVP 0.2
Offline prototype. Python 3.10+, no third-party Python packages, no API keys, no publication, no uploads.

**Windows, one click:** double-click `render_preview.cmd` (checks Python/FFmpeg, runs tests, renders and opens `output\video.mp4`). Step-by-step guide in Latvian: [docs/PALAISANA_WINDOWS.md](docs/PALAISANA_WINDOWS.md).

Run from the repository root:

```powershell
python engine.py content/pilot.json output          # editorial package only
python render.py content/pilot.json output          # package + 1080x1920 MP4 (needs FFmpeg)
python -m unittest discover -s tests -v
```

`engine.py` outputs: script.txt, captions.srt, storyboard.md, metadata.json. Captions are provisional timings, not audio-aligned.

`render.py` additionally outputs `video.mp4` (1080x1920, 30 fps, H.264, deterministic for a given FFmpeg build) and
`render.json` (status, SHA-256 hashes, FFmpeg version, narration provenance).

- Visuals are original procedural diagrams (`render.py`) with an original bitmap font (`orion_font.py`); no third-party assets.
- Each scene picks a diagram via the optional `diagram` key (`intro`, `charge`, `discharge`, `energy`, `scale`, `none`).
- Narration is optional: `--narration file.wav --narration-license "source/licence"`. Only locally provided, licensed,
  uncompressed PCM WAV is accepted; it is never cut — a WAV longer than the video is rejected.
- Without narration the video is a **silent preview** (red badge on every frame, `status: silent_preview`).
- `publication_ready` is always `false`. Editorial approval, licensed voice and synthetic-media disclosure review are required before any publication.
- `film.py` assembles finished local clips (e.g. Blender renders) into a 1920x1080 or vertical draft of 5–90 s, with SHA-256, source and licence required per clip: [docs/FILM_LV.md](docs/FILM_LV.md).
- `cycle.py` runs the whole cycle from a topic to a checked draft film: research, script, fact check, voice, sound, 3D scenes, assembly, quality check, export: [docs/RAZOSANAS_CIKLS_LV.md](docs/RAZOSANAS_CIKLS_LV.md).
- `blender/gravity_film/make_clip.py` renders the seven 3D scenes of the gravity storage film to clips for `film.py`, in preview, production or cinematic quality, and resumes after an interruption: [docs/GRAVITY_FILM_LV.md](docs/GRAVITY_FILM_LV.md).
- FFmpeg setup on Windows: [docs/WINDOWS_FFMPEG.md](docs/WINDOWS_FFMPEG.md). End-to-end tests are skipped if FFmpeg is absent.

Read AGENTS.md and TASK-001.md before development. Never merge or publish without Ojārs's approval.
