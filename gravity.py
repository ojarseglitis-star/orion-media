"""Timed, animated gravity pilot. All inputs are local PCM phrase recordings."""
import json
import math
import wave
from pathlib import Path
import render as r

RATE = 22050
FPS = 10


def timeline(data, folder, audio, subtitles):
    scenes, total = r.validate_render_input(data)
    if [s.get("diagram") for s in scenes] != ["intro", "charge", "discharge", "energy", "scale"]:
        raise ValueError("Expected the five gravity scenes")
    cues = []
    pcm = bytearray(total * RATE * 2)
    offset = 0
    for i, scene in enumerate(scenes):
        parts = []
        for j in range((2, 2, 2, 3, 3)[i]):
            path = Path(folder) / f"p{i}-{j}.wav"
            r.inspect_narration(path, scene["seconds"])
            with wave.open(str(path)) as w:
                if w.getparams()[:3] != (1, 2, RATE):
                    raise ValueError("Expected 22050 Hz mono 16-bit PCM")
                buf = w.readframes(w.getnframes())
            text = path.with_suffix(".txt").read_text(encoding="utf-8-sig").strip()
            if not text or not any(buf):
                raise ValueError("Empty phrase")
            parts.append((text, buf))
        if " ".join(t for t, _ in parts) != scene["voice"]:
            raise ValueError("Phrase text differs from script")
        size = scene["seconds"] * RATE
        slack = size - sum(len(b) // 2 for _, b in parts)
        if slack < 0:
            raise ValueError("Speech exceeds scene")
        pos = offset
        for j, (text, buf) in enumerate(parts):
            start = pos + slack * (j + 1) // (len(parts) + 1)
            end = start + len(buf) // 2
            pcm[2*start:2*end] = buf
            cues.append((round(start*1000/RATE), round(end*1000/RATE), text))
            pos += len(buf) // 2
        offset += size
    with wave.open(str(audio), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(pcm)
    def stamp(ms):
        return f"00:{ms//60000:02}:{ms//1000%60:02},{ms%1000:03}"
    Path(subtitles).write_text("".join(
        f"{k}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n"
        for k, (a, b, text) in enumerate(cues, 1)), encoding="utf-8")
    return cues


def frames(data, cues):
    elapsed = 0
    for i, scene in enumerate(data["scenes"]):
        base = r.draw_scene(data, i, scene, 5, False)
        base.rect(0, 1300, 1080, 1810, r.BG)
        count = scene["seconds"] * FPS
        for n in range(count):
            u = n / (count - 1)
            c = r.Canvas()
            c.buf[:] = base.buf
            if i == 0:
                for x in (160, 230, 300):
                    c.circle(x, 705 + n * 4 % 108, 8, r.SUN)
            elif i in (1, 2):
                v = u if i == 1 else 1-u
                r._tank(c, 760, 470, 980, 640, .3 + .6*v)
                r._tank(c, 380, 1060, 640, 1220, .8 - .5*v)
                for k in range(6):
                    d = (k*120 + n*(14 if i == 1 else -14)) % 720
                    if 410 < d < 550:
                        continue
                    c.circle(min(860, 640+d), 1140-max(0,d-220), 8, r.CYAN)
                if i == 2:
                    c.circle(860, 900, 50, r.ORANGE)
                    for k in range(3):
                        angle = n*.3 + k*math.tau/3
                        c.line(860, 900, 860+round(44*math.cos(angle)),
                               900+round(44*math.sin(angle)), r.BG, 10)
            elif i == 3:
                c.rect(112, 450, 414, 780, r.BG)
                y = 1010 - round(550*min(1, u*2))
                r._tank(c, 120, y, 400, y+180, .9)
                if u >= .5:
                    c.text_center(260, 670, "1,000 L", 6, r.WHITE)
                    c.text_center(260, 730, "(1,000 kg)", 4, r.MUTED)
                if u < .46:
                    c.rect(540, 550, 1080, 770, r.BG)
                if u < .57:
                    c.rect(540, 940, 1080, 1200, r.BG)
            else:
                c.rect(80, 505, 80+int(900*u), 514, r.CYAN)
            ms = elapsed * 1000 // FPS
            for a, b, text in cues:
                if a <= ms < b:
                    lines = r.wrap(text, 7, 930)
                    for j, line in enumerate(lines):
                        c.text_center(540, 1370 + 80*j, line, 7, r.WHITE)
                    break
            c.rect(60, 1280, 60+int(960*elapsed/(FPS*sum(s["seconds"] for s in data["scenes"]))), 1292, r.CYAN)
            yield bytes(c.buf)
            elapsed += 1


def produce(folder, out, license_note):
    """Render an unpublished draft. No network, publication or credentials."""
    import subprocess
    import tempfile
    if not license_note.strip():
        raise ValueError("Narration source and rights required")
    data = json.loads((Path(__file__).parent / "content/pilot.json").read_text(encoding="utf-8"))
    scenes, total = r.validate_render_input(data)
    ff = r.find_tool("ffmpeg")
    probe = r.find_tool("ffprobe")
    version = r.check_encoders(ff, True)
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        tmp = Path(tmp)
        stage = tmp / "package"
        r.engine.build(data, stage)
        audio = tmp / "audio.wav"
        video = stage / "video.mp4"
        cues = timeline(data, folder, audio, stage / "captions.srt")
        narration = r.inspect_narration(audio, total)
        narration["license"] = license_note.strip()
        cmd = [ff, "-v", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "1080x1920", "-framerate", str(FPS), "-i", "pipe:0",
               "-i", str(audio), "-vf", "fps=30,format=yuv420p", "-c:v", "libx264",
               "-threads", "2", "-preset", "veryfast", "-crf", "18", "-c:a", "aac",
               "-b:a", "128k", "-movflags", "+faststart", str(video)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            try:
                for frame in frames(data, cues):
                    proc.stdin.write(frame)
                proc.stdin.close()
                if proc.wait(timeout=120):
                    raise r.RenderError("Animation encoding failed")
            finally:
                if proc.poll() is None:
                    proc.kill()
        duration = r.validate_probe(r.probe(probe, video), total, True)
        manifest = r.build_manifest(data, scenes, video, duration, False, narration, version)
        manifest.update(captions="PCM phrase boundaries, burned in at 100 ms resolution",
                        caption_count=len(cues), captions_sha256=r.sha256(stage / "captions.srt"),
                        visual_assets="Original procedural gravity.py, render.py and orion_font.py")
        (stage / "render.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        r.install_package(stage, out)
        return manifest


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phrases", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--narration-license", required=True)
    args = parser.parse_args()
    print(produce(args.phrases, args.out, args.narration_license)["video_sha256"])
