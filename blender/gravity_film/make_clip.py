"""Render one scene of the gravity storage film to a finished clip for film.py.

    python blender/gravity_film/make_clip.py --list
    python blender/gravity_film/make_clip.py --scene charge --mode preview --out output/preview
    python blender/gravity_film/make_clip.py --scene charge --mode production --out output/production

Writes OUT/<scene>.mp4 and OUT/<scene>.json; its "clip" value goes into a film.py document as it is. Run the same
command again after an interruption: finished frames are kept. Never publishes, uploads or calls the network.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import frames
import physics as P

MODES = ('preview', 'production', 'cinematic')
FILM = ('hook', 'charge', 'discharge', 'power', 'catch', 'scale', 'close')
BODY = {
    'name': 'MakeHuman base mesh (workers), assets/human.npz',
    'source': 'https://github.com/makehumancommunity/makehuman/tree/a8bc2d54ff0ac92e78ff71431b1023eda42bf482',
    'license': 'CC0-1.0',
}
FONT = {'name': 'Inter font (end text)', 'source': 'https://github.com/rsms/inter', 'license': 'OFL-1.1'}


def sha256(path):
    with open(path, 'rb') as f:
        digest = hashlib.sha256()
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def scenes():
    """What can be rendered. Needs no Blender."""
    out = []
    for name in FILM:
        P.use(name)
        out.append({'id': name, 'frames': P.FRAMES, 'fps': P.FPS, 'seconds': P.FRAMES / P.FPS})
    return out


def assets(name):
    return ([] if name == 'scale' else [dict(BODY)]) + ([dict(FONT)] if name == 'close' else [])


def check_tools(name):
    """Before hours of rendering, not after."""
    for tool in ('ffmpeg', 'ffprobe'):
        if shutil.which(tool) is None:
            raise RuntimeError(tool + ' not found')
    if name == 'close':
        listed = subprocess.run(
            ['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True, check=True
        ).stdout
        if ' drawtext ' not in listed:
            raise RuntimeError('This FFmpeg has no drawtext filter, which the AI voice notice needs')


def probe(video):
    """Read the encoded file back and check that it is the whole scene."""
    command = ['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_streams', '-of', 'json']
    result = subprocess.run([*command, str(video)], capture_output=True, text=True, check=True)
    v = json.loads(result.stdout)['streams'][0]
    if int(v['nb_read_frames']) != P.FRAMES or v['avg_frame_rate'] != '%d/1' % P.FPS:
        raise RuntimeError('Encoded clip has %s frames at %s fps' % (v['nb_read_frames'], v['avg_frame_rate']))
    return {
        'codec': v['codec_name'],
        'pix_fmt': v['pix_fmt'],
        'width': v['width'],
        'height': v['height'],
        'fps': P.FPS,
        'frames': P.FRAMES,
        'seconds': P.FRAMES / P.FPS,
    }


def settings(name, mode):
    import bpy, scene

    return {
        'scene': name,
        'mode': mode,
        **scene.MODES[mode],
        'blender': bpy.app.version_string,
        'sources': {f: sha256(HERE / f) for f in frames.SOURCES},
    }


def make(name, mode, out, only=None):
    """Render what is missing, then grade, encode and record. With only=[frames], write stills instead of a clip."""
    P.use(name)
    record, video = out / (name + '.json'), out / (name + '.mp4')
    if only and not all(1 <= f <= P.FRAMES for f in only):
        raise ValueError('%s has frames 1-%d' % (name, P.FRAMES))
    if not only:
        check_tools(name)
        if record.exists() and json.loads(record.read_text(encoding='utf-8')).get('mode') != mode:
            raise ValueError('%s belongs to another mode; use another output folder' % record)
    used = settings(name, mode)
    folder = out / 'frames' / name / mode
    frames.claim(folder, used)
    frames.render(folder, mode, only or range(1, P.FRAMES + 1))
    import post

    if only:
        for f in only:
            post.still(folder, f, out / ('%s_%s_f%04d.png' % (name, mode, f)))
        return
    part = out / (name + '.part.mp4')
    post.encode(folder, part)
    facts = probe(part)
    taken = frames.seconds(folder)
    digest = sha256(part)
    source = 'Original Blender scene, blender/gravity_film/make_clip.py --scene %s --mode %s' % (name, mode)
    record.unlink(missing_ok=True)  # never an old record beside a new video
    os.replace(part, video)
    frames.write_json(
        record,
        {
            'id': name,
            'mode': mode,
            'publication_ready': False,
            'audio': False,
            'video': {'file': video.name, 'sha256': digest, **facts},
            'assets': assets(name),
            'clip': {
                'file': video.name,
                'sha256': digest,
                'source': source,
                'license': 'Own work',
                'assets': assets(name),
            },
            'settings': used,
            'post_sha256': sha256(HERE / 'post.py'),
            'python': platform.python_version(),
            'render': {
                'cpus': os.cpu_count(),
                'hours': round(sum(taken.values()) / 3600, 2),
                'seconds_per_frame': round(sum(taken.values()) / len(taken), 1) if taken else None,
            },
            'model': {
                'mass_t': P.MASS / 1000,
                'speed_m_s': P.SPEED,
                'gross_power_mw': round(P.power_w() / 1e6, 2),
                'note': 'Illustrative model, not a real plant',
            },
        },
    )
    print('%s: finished' % video, flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument('--scene', choices=FILM)
    what.add_argument('--list', action='store_true', help='print the scenes as JSON; needs no Blender')
    p.add_argument('--mode', choices=MODES, default='preview')
    p.add_argument('--out', type=Path)
    p.add_argument('--frames', type=int, nargs='+', help='render only these frames and save them as PNG')
    a = p.parse_args(argv)
    if a.list:
        print(json.dumps(scenes(), indent=2))
        return 0
    if a.out is None:
        p.error('--out is required')
    try:
        make(a.scene, a.mode, a.out.resolve(), a.frames)
    except (ValueError, OSError, RuntimeError, ImportError, subprocess.CalledProcessError) as e:
        print('error: %s' % e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
