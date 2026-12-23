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
    fps = PROFILES[name][2]
    for i, scene in enumerate(scenes, 1):
        _check_transition(scene, i, fps)
    fade_out = data.get('fade_out', 0)
    if type(fade_out) is not int or not 0 <= fade_out <= fps:
        raise ValueError(f'fade_out must be 0–{fps} frames')
    _check_sentences(scenes)
    language = data.get('language', 'und')
    if not isinstance(language, str) or not re.fullmatch(r'[a-z]{3}', language):
        raise ValueError('language must be a three-letter code such as eng')
    voice = data.get('voice')
    if voice is not None:
        if not isinstance(voice, dict) or type(voice.get('ai_generated')) is not bool:
            raise ValueError('voice.ai_generated must be true or false')
        shown = voice.get('notice_in_scene')
        if voice['ai_generated'] and (type(shown) is not int or not 1 <= shown <= len(scenes)):
            raise ValueError('voice.notice_in_scene must be the number of the scene that shows the AI voice notice')
    return scenes, total, PROFILES[name]


def _check_transition(scene, number, fps):
    """How the scene begins: no key = cut; fade = through black; crossfade = over the previous clip."""
    move = scene.get('transition')
    if move is None:
        return
    if not isinstance(move, dict) or move.get('type') not in ('fade', 'crossfade'):
        raise ValueError(f'Scene {number}: transition type must be fade or crossfade')
    if type(move.get('frames')) is not int or not 2 <= move['frames'] <= fps or move['frames'] % 2:
        raise ValueError(f'Scene {number}: transition frames must be an even number from 2 to {fps}')
    if number == 1 and move['type'] == 'crossfade':
        raise ValueError('Scene 1: nothing to crossfade from')


def _check_sentences(scenes):
    """Optional spoken sentences with film times in seconds: all scenes or none, in order, inside their scene."""
    if not any('sentences' in scene for scene in scenes):
        return
    begin = last = 0
    for i, scene in enumerate(scenes, 1):
        finish = begin + scene['seconds']
        sentences = scene.get('sentences')
        if not isinstance(sentences, list) or not sentences:
            raise ValueError(f'Scene {i}: sentences required because another scene has them')
        for s in sentences:
            if not isinstance(s, dict) or any(type(s.get(key)) not in (int, float) for key in ('start', 'end')):
                raise ValueError(f'Scene {i}: sentence needs text, start and end')
            _text(s.get('text'), f'Scene {i}: sentence text')
            if not max(begin, last) <= s['start'] < s['end'] <= finish:
                raise ValueError(f'Scene {i}: sentence times {s["start"]}–{s["end"]} overlap or leave the scene')
            last = s['end']
        if ' '.join(s['text'] for s in sentences) != scene['voice']:
            raise ValueError(f'Scene {i}: sentences differ from voice')
        begin = finish


def sentence_srt(scenes):
    def stamp(seconds):
        ms = round(seconds * 1000)
        return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'
    cues = [s for scene in scenes for s in scene['sentences']]
    return '\n'.join(f'{n}\n{stamp(s["start"])} --> {stamp(s["end"])}\n{s["text"]}\n' for n, s in enumerate(cues, 1))


def tail_frames(scenes, index):
    """Extra frames the clip must have after its scene, because the next scene crossfades over them."""
    move = scenes[index + 1].get('transition') if index + 1 < len(scenes) else None
    return move['frames'] if move and move['type'] == 'crossfade' else 0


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


def check_clip(info, seconds, profile, upscale, tail=0):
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
    needed = seconds * fps + tail
    if frames < needed:
        raise r.RenderError(f'has {frames} frames, scene needs {needed}'
                            + (f' ({tail} of them for the next crossfade)' if tail else ''))
    return {'width': w, 'height': h, 'codec': v.get('codec_name'), 'frames': frames,
            'frames_used': needed, 'color_tagged_bt709': v.get('color_space') == 'bt709',
            'audio_ignored': any(s.get('codec_type') == 'audio' for s in info['streams'])}


def film_graph(scenes, profile, fade_out=0):
    """Filter graph for the picture, ending in [v]. Transitions never change the scene start times."""
    width, height, fps = profile
    stamps = f'settb=1/{fps},setpts=N'
    parts = []
    for i, scene in enumerate(scenes):
        length = scene['seconds'] * fps
        steps = [f'trim=end_frame={length + tail_frames(scenes, i)}', 'setpts=PTS-STARTPTS',
                 f'scale={width}:{height}:flags=lanczos:out_range=tv', 'setsar=1', 'format=yuv420p']
        move = scene.get('transition')
        if move and move['type'] == 'fade':     # half before the cut, half after; all of it at the film start
            steps.append(f'fade=t=in:s=0:n={move["frames"] // (2 if i else 1)}')
        after = scenes[i + 1].get('transition') if i + 1 < len(scenes) else None
        if after and after['type'] == 'fade':
            half = after['frames'] // 2
            steps.append(f'fade=t=out:s={length - half}:n={half}')
        elif i + 1 == len(scenes) and fade_out:
            steps.append(f'fade=t=out:s={length - fade_out}:n={fade_out}')
        parts.append(f'[{i}:v:0]{",".join(steps)},{stamps}[c{i}]')
    joined, elapsed = 'c0', scenes[0]['seconds']
    for i, scene in enumerate(scenes[1:], 1):
        move = scene.get('transition')
        if move and move['type'] == 'crossfade':
            how = f'xfade=transition=fade:duration={move["frames"] / fps:.6f}:offset={elapsed}'
        else:
            how = 'concat=n=2:v=1:a=0'
        parts.append(f'[{joined}][c{i}]{how},{stamps}[j{i}]')
        joined, elapsed = f'j{i}', elapsed + scene['seconds']
    return ';'.join(parts) + f';[{joined}]format=yuv420p[v]'


def film_command(ffmpeg, paths, scenes, profile, mode, out_path, narration=None, captions=None,
                 fade_out=0, language='und'):
    fps, total = profile[2], sum(scene['seconds'] for scene in scenes)
    preset, crf, _ = MODES[mode]
    cmd = [ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error']
    for path in paths:
        # Fixed demuxer and protocol: a renamed playlist cannot pull in other files.
        cmd += ['-protocol_whitelist', 'file', '-f', 'mov', '-i', str(path)]
    graph, extra, inputs = film_graph(scenes, profile, fade_out), [], len(paths)
    if narration:
        cmd += ['-i', str(Path(narration).resolve())]
        graph += f';[{inputs}:a]aresample=48000,apad,atrim=0:{total}[a]'
        extra += ['-map', '[a]', '-c:a', 'aac', '-b:a', '192k']
        inputs += 1
    if captions:    # a track the viewer can switch on, not text in the picture
        cmd += ['-f', 'srt', '-i', str(Path(captions).resolve())]
        extra += ['-map', f'{inputs}:s', '-c:s', 'mov_text', '-metadata:s:s:0', f'language={language}']
    return cmd + ['-filter_complex', graph, '-map', '[v]', *extra,
                  '-c:v', 'libx264', '-preset', preset, '-crf', str(crf), '-r', str(fps),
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
    if narration and 'voice' not in data:
        raise ValueError('voice required with narration: state whether it is AI-generated')
    ffmpeg, ffprobe = r.find_tool('ffmpeg', ffmpeg), r.find_tool('ffprobe', ffprobe)
    version = r.check_encoders(ffmpeg, bool(narration))
    voice = r.inspect_narration(narration, total) if narration else None
    if voice:
        voice['license'] = narration_license.strip()
    out_dir = Path(out_dir).resolve()

    paths, records = [], []
    for i, scene in enumerate(scenes, 1):
        clip = scene['clip']
        path = resolve_clip(clip['file'], media, out_dir)
        if r.sha256(path) != clip['sha256']:
            raise r.RenderError(f'Scene {i}: SHA-256 of {clip["file"]} does not match')
        try:
            facts = check_clip(r.probe(ffprobe, path), scene['seconds'], profile, MODES[mode][2],
                               tail_frames(scenes, i - 1))
        except r.RenderError as exc:
            raise r.RenderError(f'Scene {i}: {clip["file"]}: {exc}') from exc
        paths.append(path)
        records.append({'seconds': scene['seconds'], 'transition': scene.get('transition'),
                        **{key: clip[key] for key in ('file', 'sha256', 'source', 'license', 'assets')}, **facts})

    width, height, fps = profile
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.orion-film-', dir=out_dir.parent) as tmp:
        stage = Path(tmp) / 'package'
        engine.build(data, stage, FILM_SECONDS)
        spoken = 'sentences' in scenes[0]
        captions = stage / 'captions.srt'
        if spoken:
            captions.write_text(sentence_srt(scenes), encoding='utf-8')
        video = stage / 'video.mp4'
        r._run(film_command(ffmpeg, paths, scenes, profile, mode, video, narration, captions if spoken else None,
                            data.get('fade_out', 0), data.get('language', 'und')), timeout=ENCODE_TIMEOUT)
        info = r.probe(ffprobe, video)
        duration = r.validate_probe(info, total, bool(narration), width, height, fps)
        frames = next(s for s in info['streams'] if s['codec_type'] == 'video').get('nb_frames')
        if frames != str(total * fps):
            raise r.RenderError(f'Output has {frames} frames, expected {total * fps}')
        manifest = r.build_manifest(data, scenes, video, duration, not narration, voice, version)
        manifest.update(width=width, height=height, fps=fps, mode=mode, profile=data['profile'], scenes=records,
                        fade_out=data.get('fade_out', 0), voice=data.get('voice'),
                        captions='Sentence times from the film JSON; captions.srt and a switchable track in the video.'
                        if spoken else
                        'captions.srt uses scene timings; not burned in and not aligned to narration audio.',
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
