"""Voice script.json sentence by sentence and write a timed narration package.

Usage: python narrate.py script.json OUT_DIR
Writes narration.wav (48 kHz mono 16-bit PCM), timings.json and captions.srt.
Requires supertonic==1.3.1, numpy and ffmpeg. Never downloads: fetch the model once with
python -c "from supertonic import TTS; TTS(model='supertonic-3')"
A published video must say that the voice is AI-generated (model licence: BigScience Open RAIL-M).
"""
import hashlib
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

try:
    import numpy as np
    from supertonic import TTS
except ImportError:
    TTS = None

FPS = 30
RATE = 48000
LEAD, GAP, TAIL = 0.6, 0.45, 0.8    # seconds: before, between and after the sentences of a scene
LOUDNESS = "loudnorm=I=-16:TP=-1.5:LRA=11"
MAX_SCENE = 60    # seconds, the limit in film.py


def trim(wav, rate, floor=0.01, pad=0.04):
    """Cut leading and trailing silence, keeping a short margin."""
    loud = np.flatnonzero(np.abs(wav) > floor * np.abs(wav).max())
    margin = int(pad * rate)
    return wav[max(0, loud[0] - margin):loud[-1] + margin]


def stamp(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def main(script_path, out_dir):
    if TTS is None:
        raise ValueError("narrate.py needs supertonic and numpy: pip install -r requirements-media.txt")
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    voice = script["voice"]
    tts = TTS(model=voice["model"], auto_download=False)
    style = tts.get_voice_style(voice["style"])
    rate = tts.sample_rate

    pieces, scenes, scene_start = [], [], 0
    for number, scene in enumerate(script["scenes"]):
        clock, sentences = scene_start + LEAD, []
        for index, text in enumerate(scene["sentences"]):
            # The synthesiser draws from numpy's global generator, so a seed makes it repeatable.
            np.random.seed(voice["seed"] + 100 * number + index)
            wav, _ = tts.synthesize(text, voice_style=style, lang=voice["language"],
                                    total_steps=voice["steps"], speed=voice["speed"])
            wav = trim(np.asarray(wav).squeeze(), rate)
            pieces.append((round(clock * rate), wav))
            end = clock + len(wav) / rate
            sentences.append({"text": text, "start": round(clock, 3), "end": round(end, 3)})
            clock = end + GAP
        seconds = math.ceil(sentences[-1]["end"] + TAIL - scene_start)    # film.py takes whole seconds
        if seconds > MAX_SCENE:
            raise ValueError(f"Scene {scene['id']} is {seconds} s long; split it (limit {MAX_SCENE} s)")
        scenes.append({"id": scene["id"], "start": scene_start, "seconds": seconds, "first_frame": scene_start * FPS + 1,
                       "frames": seconds * FPS, "visual": scene["visual"], "sentences": sentences})
        scene_start += seconds

    track = np.zeros(scene_start * rate, dtype=np.float32)
    for position, wav in pieces:
        track[position:position + len(wav)] += wav
    raw = out / "raw.wav"
    with wave.open(str(raw), "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes((np.clip(track, -1, 1) * 32767).astype("<i2").tobytes())
    final = out / "narration.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", LOUDNESS, "-ar", str(RATE), "-ac", "1",
                    "-c:a", "pcm_s16le", "-t", str(scene_start), str(final)], check=True)
    raw.unlink()

    lines = [s for scene in scenes for s in scene["sentences"]]
    (out / "captions.srt").write_text("".join(
        f"{i}\n{stamp(s['start'])} --> {stamp(s['end'])}\n{s['text']}\n\n" for i, s in enumerate(lines, 1)),
        encoding="utf-8")
    (out / "timings.json").write_text(json.dumps(
        {"total_seconds": scene_start, "fps": FPS, "voice": voice,
         "narration_sha256": hashlib.sha256(final.read_bytes()).hexdigest(), "scenes": scenes},
        indent=2) + "\n", encoding="utf-8")
    for scene in scenes:
        print(f"{scene['start']:3}s +{scene['seconds']:2}s {scene['id']}")
    print("total", scene_start)


if __name__ == "__main__":
    main(*sys.argv[1:3])
