"""Offline deterministic vertical (1080x1920) MP4 renderer for ORION pilots.

Never publishes, uploads or calls the network. Visuals are procedurally drawn
original diagrams and an original bitmap font. Narration is an optional,
locally provided, licensed PCM WAV; without it the result is a SILENT PREVIEW.
FFmpeg is called with argument lists (no shell), so file names are never
interpreted by a shell.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import engine
from orion_font import DESCENDERS, DESCENT, GLYPH_H, GLYPHS, advance, normalise_text, wrap

RENDERER_VERSION = '0.1.0'
WIDTH, HEIGHT, FPS = 1080, 1920, 30
DURATION_TOLERANCE = 0.1          # seconds, for output validation
FFMPEG_TIMEOUT = 900

BG = (11, 17, 32)
PANEL = (20, 30, 54)
WHITE = (240, 244, 250)
MUTED = (140, 155, 185)
CYAN = (64, 200, 230)
WATER = (40, 120, 220)
WATER_LIGHT = (90, 170, 240)
TANK = (175, 185, 205)
SUN = (255, 200, 60)
GREEN = (90, 210, 120)
ORANGE = (255, 140, 60)
RED = (235, 80, 80)
HILL = (46, 92, 60)
PANEL_BLUE = (30, 60, 120)


class RenderError(RuntimeError):
    """Raised for missing tools, bad narration, FFmpeg failure or invalid output."""


# --------------------------------------------------------------------------- canvas

class Canvas:
    def __init__(self, width=WIDTH, height=HEIGHT, color=BG):
        self.w, self.h = width, height
        self.buf = bytearray(bytes(color) * (width * height))

    def rect(self, x0, y0, x1, y1, color):
        x0, x1 = max(0, int(x0)), min(self.w, int(x1))
        y0, y1 = max(0, int(y0)), min(self.h, int(y1))
        if x0 >= x1 or y0 >= y1:
            return
        row = bytes(color) * (x1 - x0)
        for y in range(y0, y1):
            i = (y * self.w + x0) * 3
            self.buf[i:i + len(row)] = row

    def outline(self, x0, y0, x1, y1, color, t=6):
        self.rect(x0, y0, x1, y0 + t, color)
        self.rect(x0, y1 - t, x1, y1, color)
        self.rect(x0, y0, x0 + t, y1, color)
        self.rect(x1 - t, y0, x1, y1, color)

    def circle(self, cx, cy, r, color):
        for dy in range(-r, r + 1):
            dx = math.isqrt(r * r - dy * dy)
            self.rect(cx - dx, cy + dy, cx + dx + 1, cy + dy + 1, color)

    def polygon(self, points, color):
        """Scanline fill (even-odd) of an integer polygon."""
        ys = [p[1] for p in points]
        n = len(points)
        for y in range(max(0, min(ys)), min(self.h, max(ys))):
            yc = y + 0.5
            xs = []
            for k in range(n):
                (xa, ya), (xb, yb) = points[k], points[(k + 1) % n]
                if (ya <= yc < yb) or (yb <= yc < ya):
                    xs.append(xa + (yc - ya) * (xb - xa) / (yb - ya))
            xs.sort()
            for a, b in zip(xs[::2], xs[1::2]):
                self.rect(round(a), y, round(b), y + 1, color)

    def line(self, x0, y0, x1, y1, color, t=6):
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        h = t // 2
        for s in range(steps + 1):
            x = x0 + (x1 - x0) * s // steps
            y = y0 + (y1 - y0) * s // steps
            self.rect(x - h, y - h, x - h + t, y - h + t, color)

    def arrow(self, x, y0, y1, color, shaft=18, head=48):
        """Vertical arrow from y0 to y1 (head at y1)."""
        down = y1 > y0
        tip_base = y1 - head if down else y1 + head
        self.rect(x - shaft // 2, min(y0, tip_base), x + shaft // 2, max(y0, tip_base), color)
        self.polygon([(x - head, tip_base), (x + head, tip_base), (x, y1)], color)

    def text(self, x, y, text, scale, color):
        adv = advance(scale)
        for i, ch in enumerate(normalise_text(text)):
            gx = x + i * adv
            gy = y + (DESCENT * scale if ch in DESCENDERS else 0)
            for r, row in enumerate(GLYPHS[ch]):
                for c, on in enumerate(row):
                    if on:
                        self.rect(gx + c * scale, gy + r * scale, gx + (c + 1) * scale, gy + (r + 1) * scale, color)

    def text_center(self, cx, y, text, scale, color):
        width = len(normalise_text(text)) * advance(scale) - scale
        self.text(cx - width // 2, y, text, scale, color)

    def ppm(self):
        return b'P6\n%d %d\n255\n' % (self.w, self.h) + bytes(self.buf)


# --------------------------------------------------------------------------- diagrams
# All diagrams are original procedural drawings inside the box (60, 400)-(1020, 1260).

DX0, DY0, DX1, DY1 = 60, 400, 1020, 1260


def _tank(c, x0, y0, x1, y1, fill):
    c.rect(x0, y0, x1, y1, PANEL)
    level = y1 - int((y1 - y0 - 12) * fill)
    c.rect(x0 + 6, level, x1 - 6, y1 - 6, WATER)
    c.rect(x0 + 6, level, x1 - 6, level + 10, WATER_LIGHT)
    c.outline(x0, y0, x1, y1, TANK, 8)


def _sun(c, cx, cy, r):
    for k in range(8):
        a = k * math.pi / 4
        c.line(cx + round(math.cos(a) * (r + 20)), cy + round(math.sin(a) * (r + 20)),
               cx + round(math.cos(a) * (r + 60)), cy + round(math.sin(a) * (r + 60)), SUN, 12)
    c.circle(cx, cy, r, SUN)


def _solar_panel(c, x0, y0, x1, y1):
    c.polygon([(x0 + 40, y0), (x1, y0), (x1 - 40, y1), (x0, y1)], PANEL_BLUE)
    for k in range(1, 4):
        y = y0 + (y1 - y0) * k // 4
        off = 40 - 40 * k // 4
        c.rect(x0 + off, y - 2, x1 - 40 + off, y + 3, CYAN)
    for k in range(1, 4):
        xt = x0 + 40 + (x1 - x0 - 40) * k // 4
        c.line(xt, y0, xt - 40, y1, CYAN, 4)
    c.rect((x0 + x1) // 2 - 6, y1, (x0 + x1) // 2 + 6, y1 + 60, TANK)


def _two_tanks(c, upper, lower):
    c.polygon([(560, DY1), (1020, 560), (1020, DY1)], HILL)
    _tank(c, 760, 470, 980, 640, upper)
    _tank(c, 380, 1060, 640, 1220, lower)
    c.rect(640, 1130, 870, 1150, TANK)       # pipe from lower tank...
    c.rect(850, 640, 870, 1150, TANK)        # ...up the hill to the upper tank
    c.text_center(870, 430, 'UPPER', 4, MUTED)
    c.text_center(510, 1020, 'LOWER', 4, MUTED)


def diagram_intro(c):
    _sun(c, 230, 540, 80)
    _solar_panel(c, 90, 820, 400, 960)
    _two_tanks(c, 0.3, 0.8)


def diagram_charge(c):
    _two_tanks(c, 0.6, 0.5)
    c.rect(820, 860, 900, 940, GREEN)                    # pump
    c.text_center(860, 885, 'P', 5, BG)
    c.arrow(940, 1040, 700, GREEN)
    c.text(100, 460, 'CHARGE', 9, GREEN)
    c.text(100, 560, 'surplus solar', 5, WHITE)
    c.text(100, 610, 'runs the pump', 5, WHITE)
    _sun(c, 200, 820, 50)


def diagram_discharge(c):
    _two_tanks(c, 0.4, 0.75)
    c.circle(860, 900, 50, ORANGE)                       # turbine
    for k in range(3):
        a = k * 2 * math.pi / 3
        c.line(860, 900, 860 + round(math.cos(a) * 44), 900 + round(math.sin(a) * 44), BG, 10)
    c.arrow(960, 700, 1040, ORANGE)
    c.text(100, 460, 'DISCHARGE', 8, ORANGE)
    c.text(100, 560, 'water drives', 5, WHITE)
    c.text(100, 610, 'a turbine', 5, WHITE)
    c.text(100, 760, '-> electricity', 5, SUN)


def diagram_energy(c):
    _tank(c, 120, 460, 400, 640, 0.9)
    c.text_center(260, 670, '1,000 L', 6, WHITE)
    c.text_center(260, 730, '(1,000 kg)', 4, MUTED)
    c.rect(120, 1200, 400, 1212, TANK)                   # ground line
    c.arrow(470, 1190, 470, WHITE, 10, 26)
    c.arrow(470, 470, 1190, WHITE, 10, 26)
    c.text(500, 800, '10 m', 6, WHITE)
    x = 560
    c.text(x, 470, 'E = m g h', 6, CYAN)
    c.text(x, 560, '= 1000 x 9.81', 5, WHITE)
    c.text(x, 610, '  x 10 J', 5, WHITE)
    c.text(x, 690, '= 98,100 J', 6, WHITE)
    c.text(x, 960, '~ 27.25 Wh', 7, SUN)
    c.text(x, 1040, 'ideal upper', 4, MUTED)
    c.text(x, 1080, 'bound, before', 4, MUTED)
    c.text(x, 1120, 'losses', 4, MUTED)


def diagram_scale(c):
    _tank(c, 110, 1100, 230, 1200, 0.8)
    c.text_center(170, 1060 - 40, '27 Wh', 4, MUTED)
    c.polygon([(300, DY1), (780, 640), (1020, 640), (1020, DY1)], HILL)
    _tank(c, 760, 560, 1010, 660, 0.85)
    c.text_center(560, 430, 'Scale matters:', 5, WHITE)
    c.text_center(560, 490, 'volume x height', 5, CYAN)
    c.text_center(540, 1100, 'ORION', 12, CYAN)


DIAGRAMS = {
    'intro': diagram_intro,
    'charge': diagram_charge,
    'discharge': diagram_discharge,
    'energy': diagram_energy,
    'scale': diagram_scale,
    'none': lambda c: None,
}


# --------------------------------------------------------------------------- frames

CAPTION_TOP, CAPTION_BOTTOM = 1320, 1790


def _caption_layout(text):
    for scale in (7, 6, 5, 4):
        lines = wrap(text, scale, WIDTH - 120)
        line_h = GLYPH_H * scale + 3 * scale
        if len(lines) * line_h <= CAPTION_BOTTOM - CAPTION_TOP:
            return scale, lines, line_h
    raise ValueError('Caption too long to fit on screen')


def validate_render_input(data):
    """engine.validate plus renderer-specific checks. Returns (scenes, total_seconds)."""
    _, scenes, total = engine.validate(data)
    for i, scene in enumerate(scenes, 1):
        name = scene.get('diagram', 'none')
        if not isinstance(name, str) or name not in DIAGRAMS:
            raise ValueError(f'Scene {i}: unknown diagram {name!r}; allowed: {sorted(DIAGRAMS)}')
        _caption_layout(scene['voice'])
    normalise_text(data['title'])
    wrap(data['title'], 5, WIDTH - 120)
    return scenes, total


def draw_scene(data, index, scene, total_scenes, silent):
    c = Canvas()
    c.text(60, 60, 'ORION MEDIA', 4, CYAN)
    status = 'SILENT PREVIEW' if silent else 'DRAFT'
    sw = len(status) * advance(4) - 4
    c.rect(WIDTH - 60 - sw - 20, 48, WIDTH - 40, 104, RED if silent else ORANGE)
    c.text(WIDTH - 60 - sw - 10, 62, status, 4, WHITE)
    for k, line in enumerate(wrap(data['title'], 5, WIDTH - 120)[:3]):
        c.text(60, 150 + k * 52, line, 5, WHITE)
    DIAGRAMS[scene.get('diagram', 'none')](c)
    # scene progress
    seg = (WIDTH - 120 - (total_scenes - 1) * 12) // total_scenes
    for k in range(total_scenes):
        x = 60 + k * (seg + 12)
        c.rect(x, 1280, x + seg, 1292, CYAN if k <= index else PANEL)
    scale, lines, line_h = _caption_layout(scene['voice'])
    for k, line in enumerate(lines):
        c.text(60, CAPTION_TOP + k * line_h, line, scale, WHITE)
    c.text_center(WIDTH // 2, 1840, 'DRAFT - NOT FOR PUBLICATION', 3, MUTED)
    return c


def render_frames(data, folder, silent):
    """Write one PPM still per scene. Returns [(path, seconds), ...]."""
    scenes, _ = validate_render_input(data)
    folder = Path(folder)
    stills = []
    for i, scene in enumerate(scenes):
        path = folder / f'scene_{i + 1:02}.ppm'
        path.write_bytes(draw_scene(data, i, scene, len(scenes), silent).ppm())
        stills.append((path, scene['seconds']))
    return stills


# --------------------------------------------------------------------------- tools & narration

def find_tool(name, explicit=None):
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise RenderError(f'{name} not found at {explicit}')
        return str(p.resolve())
    found = shutil.which(name)
    if not found:
        raise RenderError(f'{name} not found on PATH. Install FFmpeg (see docs/WINDOWS_FFMPEG.md) '
                          f'or pass --{name} <path>.')
    return found


def _run(cmd, timeout=FFMPEG_TIMEOUT):
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RenderError(f'Could not run {Path(cmd[0]).name}: {exc}') from exc
    if res.returncode != 0:
        tail = res.stderr.decode('utf-8', 'replace')[-1500:]
        raise RenderError(f'{Path(cmd[0]).name} failed (exit {res.returncode}): {tail}')
    return res.stdout.decode('utf-8', 'replace')


def check_encoders(ffmpeg, need_audio):
    listing = _run([ffmpeg, '-hide_banner', '-encoders'], timeout=60)
    names = {line.split()[1] for line in listing.splitlines() if len(line.split()) > 1}
    missing = [e for e in ('libx264',) + (('aac',) if need_audio else ()) if e not in names]
    if missing:
        raise RenderError(f'FFmpeg build lacks encoder(s): {", ".join(missing)}')
    return _run([ffmpeg, '-hide_banner', '-version'], timeout=60).splitlines()[0]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def inspect_narration(path, video_seconds):
    path = Path(path)
    if not path.is_file():
        raise RenderError(f'Narration file not found: {path}')
    try:
        with wave.open(str(path), 'rb') as w:
            channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            comp = w.getcomptype()
            # Header frame counts can lie (truncated copy); read the data and count it.
            read = 0
            while True:
                chunk = w.readframes(65536)
                if not chunk:
                    break
                read += len(chunk)
    except (wave.Error, EOFError) as exc:
        raise RenderError(f'Narration must be an uncompressed PCM WAV: {exc}') from exc
    if comp != 'NONE' or width not in (2, 3, 4) or channels not in (1, 2) or not 8000 <= rate <= 192000:
        raise RenderError('Narration must be 16/24/32-bit PCM, mono or stereo, 8–192 kHz')
    if frames == 0:
        raise RenderError('Narration WAV is empty')
    if read != frames * width * channels:
        raise RenderError(f'Narration WAV is truncated or corrupt: header declares {frames} frames, '
                          f'file contains {read // (width * channels)}')
    seconds = frames / rate
    if frames > video_seconds * rate:
        raise RenderError(f'Narration is {seconds:.2f}s but the video is {video_seconds}s; '
                          'shorten the narration or the scenes rather than cutting speech')
    return {'file_name': path.name, 'sha256': sha256(path), 'duration_seconds': round(seconds, 3),
            'sample_rate': rate, 'channels': channels}


# --------------------------------------------------------------------------- encode & validate

def ffmpeg_command(ffmpeg, stills, total, out_path, narration=None):
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error']
    for path, seconds in stills:
        cmd += ['-f', 'image2', '-pattern_type', 'none', '-loop', '1', '-framerate', str(FPS),
                '-t', str(seconds), '-i', str(Path(path).resolve())]
    n = len(stills)
    graph = ''.join(f'[{i}:v]' for i in range(n)) + f'concat=n={n}:v=1:a=0,format=yuv420p[v]'
    if narration:
        cmd += ['-i', str(Path(narration).resolve())]
        graph += f';[{n}:a]aresample=48000,apad,atrim=0:{total}[a]'
    cmd += ['-filter_complex', graph, '-map', '[v]']
    if narration:
        cmd += ['-map', '[a]', '-c:a', 'aac', '-b:a', '160k']
    cmd += ['-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-tune', 'stillimage',
            '-r', str(FPS), '-threads', '1', '-t', str(total),
            '-map_metadata', '-1', '-fflags', '+bitexact', '-flags', '+bitexact',
            '-movflags', '+faststart', '-f', 'mp4', str(Path(out_path).resolve())]
    return cmd


def probe(ffprobe, path):
    out = _run([ffprobe, '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams',
                str(Path(path).resolve())], timeout=120)
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise RenderError('ffprobe returned invalid JSON') from exc


def validate_probe(info, expected_seconds, expect_audio, width=WIDTH, height=HEIGHT, fps=FPS):
    """Fail closed unless the file is exactly what the spec (default: pilot) requires."""
    streams = info.get('streams') or []
    video = [s for s in streams if s.get('codec_type') == 'video']
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    errors = []
    if len(video) != 1:
        errors.append(f'expected 1 video stream, found {len(video)}')
    else:
        v = video[0]
        if (v.get('width'), v.get('height')) != (width, height):
            errors.append(f'dimensions {v.get("width")}x{v.get("height")} != {width}x{height}')
        if v.get('codec_name') != 'h264':
            errors.append(f'video codec {v.get("codec_name")} != h264')
        if v.get('pix_fmt') != 'yuv420p':
            errors.append(f'pixel format {v.get("pix_fmt")} != yuv420p')
        if v.get('avg_frame_rate') != f'{fps}/1':
            errors.append(f'frame rate {v.get("avg_frame_rate")} != {fps}/1')
    if expect_audio and len(audio) != 1:
        errors.append(f'expected 1 audio stream, found {len(audio)}')
    if not expect_audio and audio:
        errors.append('silent preview must not contain audio')
    try:
        duration = float((info.get('format') or {}).get('duration'))
    except (TypeError, ValueError):
        duration = None
        errors.append('missing duration')
    if duration is not None and abs(duration - expected_seconds) > DURATION_TOLERANCE:
        errors.append(f'duration {duration:.3f}s != {expected_seconds}s')
    if errors:
        raise RenderError('Output validation failed: ' + '; '.join(errors))
    return duration


def render(data, out_dir, ffmpeg=None, ffprobe=None, narration=None, narration_license=None):
    """Export the editorial package, render video.mp4 and render.json. Returns the manifest."""
    scenes, total = validate_render_input(data)
    if narration and not (isinstance(narration_license, str) and narration_license.strip()):
        raise RenderError('Narration requires --narration-license describing its source/licence')
    if narration_license and not narration:
        raise RenderError('--narration-license given without --narration')
    ffmpeg_bin = find_tool('ffmpeg', ffmpeg)
    ffprobe_bin = find_tool('ffprobe', ffprobe)
    narration_info = inspect_narration(narration, total) if narration else None
    if narration_info:
        narration_info['license'] = narration_license.strip()
    ffmpeg_version = check_encoders(ffmpeg_bin, bool(narration))

    out_dir = Path(out_dir).resolve()
    silent = narration is None
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    # Build the whole package in a staging folder; the existing output is only
    # installed after rendering and validation succeed, with rollback on I/O errors.
    staging = Path(tempfile.mkdtemp(prefix='.orion-staging-', dir=out_dir.parent))
    try:
        engine.build(data, staging)
        video = staging / 'video.mp4'
        with tempfile.TemporaryDirectory(prefix='orion-frames-') as tmp:
            stills = render_frames(data, tmp, silent)
            _run(ffmpeg_command(ffmpeg_bin, stills, total, video, narration))
        duration = validate_probe(probe(ffprobe_bin, video), total, not silent)
        manifest = build_manifest(data, scenes, video, duration, silent, narration_info, ffmpeg_version)
        (staging / 'render.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        install_package(staging, out_dir)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return manifest


PACKAGE_FILES = ('script.txt', 'captions.srt', 'storyboard.md', 'metadata.json', 'video.mp4', 'render.json')


def install_package(staging, out_dir):
    """Install validated files; restore the previous package on replacement errors.

    This is not a crash-atomic transaction or a multi-writer lock. Keep the
    manifest absent while changing the other files, and restore it last.
    """
    out_dir.mkdir(exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix='.orion-backup-', dir=out_dir.parent))
    manifest = 'render.json'
    changed = []
    preserve_backup = False
    try:
        for name in PACKAGE_FILES:
            target = out_dir / name
            if target.is_symlink() or (target.exists() and not target.is_file()):
                raise RenderError(f'Unsafe output target: {target}')
            if target.exists():
                shutil.copy2(target, backup / name)
        try:
            if (out_dir / manifest).exists():
                (out_dir / manifest).unlink()
                changed.append(manifest)
            for name in PACKAGE_FILES:
                os.replace(staging / name, out_dir / name)
                if name not in changed:
                    changed.append(name)
        except OSError as exc:
            failures = []
            for name in reversed(changed):
                if name == manifest:
                    continue
                try:
                    if (backup / name).exists():
                        shutil.copy2(backup / name, out_dir / name)
                    else:
                        (out_dir / name).unlink(missing_ok=True)
                except OSError:
                    failures.append(name)
            if manifest in changed and not failures:
                try:
                    if (backup / manifest).exists():
                        shutil.copy2(backup / manifest, out_dir / manifest)
                    else:
                        (out_dir / manifest).unlink(missing_ok=True)
                except OSError:
                    failures.append(manifest)
            if failures:
                preserve_backup = True
                raise RenderError(f'Package installation and rollback failed; recover previous files from {backup}') from exc
            raise RenderError('Package installation failed; previous files restored') from exc
    finally:
        if not preserve_backup:
            shutil.rmtree(backup, ignore_errors=True)


def build_manifest(data, scenes, final, duration, silent, narration_info, ffmpeg_version):
    """Provenance record written next to the video."""
    manifest = {
        'renderer_version': RENDERER_VERSION,
        'ffmpeg': ffmpeg_version,
        'video': final.name,
        'video_sha256': sha256(final),
        'width': WIDTH, 'height': HEIGHT, 'fps': FPS,
        'duration_seconds': round(duration, 3),
        'status': 'silent_preview' if silent else 'narrated_draft',
        'has_audio': not silent,
        'publication_ready': False,
        'narration': narration_info,
        'captions': 'Burned-in captions use scene timings from content JSON; not aligned to narration audio.',
        'visual_assets': 'All visuals procedurally drawn by render.py; font is the original bitmap font in orion_font.py. No third-party assets.',
        'input_sha256': hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest(),
        'scenes': [{'seconds': s['seconds'], 'diagram': s.get('diagram', 'none')} for s in scenes],
    }
    return manifest


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('input', type=Path, help='pilot JSON, e.g. content/pilot.json')
    p.add_argument('output', type=Path, help='output folder (git-ignored)')
    p.add_argument('--narration', type=Path, help='optional licensed PCM WAV narration')
    p.add_argument('--narration-license', help='required with --narration: source and licence of the audio')
    p.add_argument('--ffmpeg', help='path to ffmpeg executable (default: PATH)')
    p.add_argument('--ffprobe', help='path to ffprobe executable (default: PATH)')
    a = p.parse_args(argv)
    try:
        data = json.loads(a.input.read_text(encoding='utf-8'))
        manifest = render(data, a.output, a.ffmpeg, a.ffprobe, a.narration, a.narration_license)
    except (OSError, ValueError, RenderError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(json.dumps({k: manifest[k] for k in ('video', 'status', 'duration_seconds', 'width', 'height',
                                               'publication_ready', 'video_sha256')}, indent=2))
    if manifest['status'] == 'silent_preview':
        print('NOTE: silent preview only - not publication-ready.', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
