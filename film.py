"""Assemble finished local clips (for example Blender renders) into one draft film.

Every clip needs a SHA-256, a source and a licence. All inputs are checked before
anything is written. Never publishes, uploads or calls the network.
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath

import engine
import render as r

FILM_SECONDS = (5, 90)
ENCODE_TIMEOUT = 7200
THREADS = 4     # fixed, so the encoder output does not depend on the CPU count

PROFILES = {    # width, height, frames per second
    'landscape_1080p30': (1920, 1080, 30),
    'landscape_1080p24': (1920, 1080, 24),
    'vertical_1080p30': (1080, 1920, 30),
}
MODES = {       # x264 preset, CRF, whether smaller clips may be scaled up
    'preview': ('veryfast', 28, True),
    'production': ('medium', 18, False),
    'cinematic': ('slow', 14, False),
}


def _text(value, what):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{what} required')
    return value.strip()


def validate_film(data):
    """Check the document only (no files). Returns (scenes, total_seconds, profile)."""
    _, scenes, total = engine.validate(data, FILM_SECONDS)
    name = data.get('profile')
    if not isinstance(name, str) or name not in PROFILES:
        raise ValueError(f'Unknown profile {name!r}; allowed: {sorted(PROFILES)}')
    for i, scene in enumerate(scenes, 1):
        clip = scene.get('clip')
        if not isinstance(clip, dict):
            raise ValueError(f'Scene {i}: clip required')
        for key in ('file', 'source', 'license'):
            _text(clip.get(key), f'Scene {i}: clip {key}')
        if not isinstance(clip.get('sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', clip['sha256']):
            raise ValueError(f'Scene {i}: clip sha256 must be 64 lowercase hex digits')
        # HDRIs, textures, models and similar used inside the clip; [] states there are none.
        assets = clip.get('assets')
        if not isinstance(assets, list):
            raise ValueError(f'Scene {i}: clip assets list required (use [] if none)')
        for asset in assets:
            if not isinstance(asset, dict):
                raise ValueError(f'Scene {i}: invalid asset')
            for key in ('name', 'source', 'license'):
                _text(asset.get(key), f'Scene {i}: asset {key}')
    return scenes, total, PROFILES[name]


def resolve_clip(name, media, out_dir):
    """Return a clip path that is really inside the media folder and outside the output folder."""
    if (PurePosixPath(name).is_absolute() or PureWindowsPath(name).anchor or PureWindowsPath(name).drive
            or '..' in PureWindowsPath(name).parts):
        raise r.RenderError(f'Clip path must be relative to the media folder: {name}')
    media = Path(media).resolve()
    path = (media / name).resolve()
    if not path.is_relative_to(media):
        raise r.RenderError(f'Clip is outside the media folder: {name}')
    if path.is_relative_to(Path(out_dir).resolve()):
        raise r.RenderError(f'Clip must not be inside the output folder: {name}')
    if path.suffix.lower() not in ('.mp4', '.mov') or not path.is_file():
        raise r.RenderError(f'Clip must be an existing .mp4 or .mov file: {name}')
    return path


def check_clip(info, seconds, profile, upscale):
    """Fail closed unless a probed clip fits the profile. Returns facts for the manifest."""
    width, height, fps = profile
    video = [s for s in info.get('streams') or [] if s.get('codec_type') == 'video']
    if len(video) != 1:
        raise r.RenderError(f'expected 1 video stream, found {len(video)}')
    v = video[0]
    w, h = v.get('width'), v.get('height')
    if (w, h) != (width, height):
        if not upscale:
            raise r.RenderError(f'{w}x{h} != {width}x{height}; only preview mode scales clips')
        if not w or not h or w * height != h * width:
            raise r.RenderError(f'{w}x{h} has a different aspect ratio than {width}x{height}')
    if v.get('sample_aspect_ratio', '1:1') not in ('1:1', '0:1'):
        raise r.RenderError('non-square pixels')
    if any(v.get(key) != f'{fps}/1' for key in ('avg_frame_rate', 'r_frame_rate')):
        raise r.RenderError(f'frame rate {v.get("avg_frame_rate")} is not a constant {fps}/1')
    if v.get('field_order', 'progressive') not in ('progressive', 'unknown'):
        raise r.RenderError('interlaced video')
    for key in ('color_space', 'color_transfer', 'color_primaries'):
        # Renders are often tagged with the sRGB transfer; SDR players show it like bt709.
        allowed = ('bt709', 'unknown') + (('iec61966-2-1',) if key == 'color_transfer' else ())
        if v.get(key, 'unknown') not in allowed:
            raise r.RenderError(f'{key} {v[key]} is not bt709')
    try:
        frames = int(v.get('nb_frames'))
    except (TypeError, ValueError):
        raise r.RenderError('frame count missing') from None
    if frames < seconds * fps:
        raise r.RenderError(f'has {frames} frames, scene needs {seconds * fps}')
    return {'width': w, 'height': h, 'codec': v.get('codec_name'), 'frames': frames,
            'frames_used': seconds * fps, 'color_tagged_bt709': v.get('color_space') == 'bt709',
            'audio_ignored': any(s.get('codec_type') == 'audio' for s in info['streams'])}


def film_command(ffmpeg, clips, total, profile, mode, out_path, narration=None):
    width, height, fps = profile
    preset, crf, _ = MODES[mode]
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error']
    for path, _ in clips:
        # Fixed demuxer and protocol: a renamed playlist cannot pull in other files.
        cmd += ['-protocol_whitelist', 'file', '-f', 'mov', '-i', str(path)]
    graph = ''.join(
        f'[{i}:v:0]trim=end_frame={seconds * fps},setpts=PTS-STARTPTS,'
        f'scale={width}:{height}:flags=lanczos:out_range=tv,setsar=1,format=yuv420p[v{i}];'
        for i, (_, seconds) in enumerate(clips))
    n = len(clips)
    graph += ''.join(f'[v{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=0[v]'
    if narration:
        cmd += ['-i', str(Path(narration).resolve())]
        graph += f';[{n}:a]aresample=48000,apad,atrim=0:{total}[a]'
    cmd += ['-filter_complex', graph, '-map', '[v]']
    if narration:
        cmd += ['-map', '[a]', '-c:a', 'aac', '-b:a', '192k']
    return cmd + ['-c:v', 'libx264', '-preset', preset, '-crf', str(crf), '-r', str(fps),
                  '-threads', str(THREADS), '-t', str(total),
                  '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv',
                  '-map_metadata', '-1', '-fflags', '+bitexact', '-flags', '+bitexact',
                  '-movflags', '+faststart', '-f', 'mp4', str(Path(out_path).resolve())]


def produce(data, media, out_dir, mode='preview', narration=None, narration_license=None,
            ffmpeg=None, ffprobe=None):
    """Check every input, encode, check the result and install the package. Returns the manifest."""
    scenes, total, profile = validate_film(data)
    if mode not in MODES:
        raise ValueError(f'Unknown mode {mode!r}; allowed: {list(MODES)}')
    if bool(narration) != bool(narration_license and narration_license.strip()):
        raise r.RenderError('--narration and --narration-license are required together')
    ffmpeg, ffprobe = r.find_tool('ffmpeg', ffmpeg), r.find_tool('ffprobe', ffprobe)
    version = r.check_encoders(ffmpeg, bool(narration))
    voice = r.inspect_narration(narration, total) if narration else None
    if voice:
        voice['license'] = narration_license.strip()
    out_dir = Path(out_dir).resolve()

    clips, records = [], []
    for i, scene in enumerate(scenes, 1):
        clip = scene['clip']
        path = resolve_clip(clip['file'], media, out_dir)
        if r.sha256(path) != clip['sha256']:
            raise r.RenderError(f'Scene {i}: SHA-256 of {clip["file"]} does not match')
        try:
            facts = check_clip(r.probe(ffprobe, path), scene['seconds'], profile, MODES[mode][2])
        except r.RenderError as exc:
            raise r.RenderError(f'Scene {i}: {clip["file"]}: {exc}') from exc
        clips.append((path, scene['seconds']))
        records.append({'seconds': scene['seconds'],
                        **{key: clip[key] for key in ('file', 'sha256', 'source', 'license', 'assets')}, **facts})

    width, height, fps = profile
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.orion-film-', dir=out_dir.parent) as tmp:
        stage = Path(tmp) / 'package'
        engine.build(data, stage, FILM_SECONDS)
        video = stage / 'video.mp4'
        r._run(film_command(ffmpeg, clips, total, profile, mode, video, narration), timeout=ENCODE_TIMEOUT)
        info = r.probe(ffprobe, video)
        duration = r.validate_probe(info, total, bool(narration), width, height, fps)
        frames = next(s for s in info['streams'] if s['codec_type'] == 'video').get('nb_frames')
        if frames != str(total * fps):
            raise r.RenderError(f'Output has {frames} frames, expected {total * fps}')
        manifest = r.build_manifest(data, scenes, video, duration, not narration, voice, version)
        manifest.update(width=width, height=height, fps=fps, mode=mode, profile=data['profile'], scenes=records,
                        captions='captions.srt uses scene timings; not burned in and not aligned to narration audio.',
                        visual_assets='See the source, license and assets of each scene.')
        (stage / 'render.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n',
                                           encoding='utf-8')
        r.install_package(stage, out_dir)
    return manifest


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('input', type=Path, help='film JSON; see docs/FILM_LV.md')
    p.add_argument('output', type=Path, help='output folder')
    p.add_argument('--media', type=Path, help='folder with the clips (default: folder of the film JSON)')
    p.add_argument('--mode', choices=list(MODES), default='preview')
    p.add_argument('--narration', type=Path, help='optional licensed PCM WAV narration')
    p.add_argument('--narration-license', help='required with --narration')
    p.add_argument('--ffmpeg')
    p.add_argument('--ffprobe')
    a = p.parse_args(argv)
    try:
        data = json.loads(a.input.read_text(encoding='utf-8'))
        manifest = produce(data, a.media or a.input.resolve().parent, a.output, a.mode, a.narration,
                           a.narration_license, a.ffmpeg, a.ffprobe)
    except (OSError, ValueError, r.RenderError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(json.dumps({k: manifest[k] for k in ('status', 'mode', 'width', 'height', 'fps', 'duration_seconds',
                                               'publication_ready', 'video_sha256')}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
