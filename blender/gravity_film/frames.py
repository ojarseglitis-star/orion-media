"""Resumable frame rendering: one EXR per frame, finished frames are never rendered twice."""

import json
import os
import time

import physics as P

# everything that decides what a frame looks like
SOURCES = ('physics.py', 'scene.py', 'hall.py', 'reservoir.py', 'people.py', 'assets/human.npz')


def write_json(path, value):
    part = path.with_name(path.name + '.part')
    part.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(part, path)


def valid(path):
    """A frame counts as done only if the whole file can be decoded."""
    if not path.is_file():
        return False
    import OpenEXR

    try:
        with OpenEXR.File(str(path)) as f:
            channels = f.channels()
            return min(channels['RGB' if 'RGB' in channels else 'RGBA'].pixels.shape[:2]) > 0
    except Exception:  # OpenEXR raises different types for different kinds of damage
        return False


def frame_path(folder, frame):
    return folder / ('f%04d.exr' % frame)


def pending(frames, folder):
    return [f for f in frames if not valid(frame_path(folder, f))]


def claim(folder, settings):
    """Tie the folder to one scene, mode and code version, so that a resumed clip never mixes two looks."""
    log = folder / 'settings.json'
    if log.exists():
        if json.loads(log.read_text(encoding='utf-8')) != settings:
            raise ValueError('%s holds frames from other settings or another code version; use another folder' % folder)
    elif folder.is_dir() and any(folder.glob('f*.exr')):
        raise ValueError('%s holds frames of unknown origin; use another folder' % folder)
    else:
        folder.mkdir(parents=True, exist_ok=True)
        write_json(log, settings)


def seconds(folder):
    """Render time per frame; for a frame rendered again the last time counts."""
    log = folder / 'timing.jsonl'
    if not log.exists():
        return {}
    rows = []
    for line in log.read_text(encoding='utf-8').splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:  # line cut short by a power loss
            continue
    return {r['frame']: r['seconds'] for r in rows}


def render(folder, mode, frames):
    todo = pending(frames, folder)
    print('%s: %d of %d frames to render' % (P.SCENE, len(todo), len(frames)), flush=True)
    if not todo:
        return
    import bpy, scene

    built = None
    for frame in todo:
        camera = P.camera(frame)
        part = {'discharge_hall': 'hall', 'reservoir': 'reservoir'}.get(camera, 'yard')
        if part != built:  # hall, reservoir and yard are separate Blender scenes
            if part == 'hall':
                import hall

                hall.build()
            elif part == 'reservoir':
                import reservoir

                reservoir.build(P.LOOK)
            else:
                scene.build(P.LOOK, P.SCENE)
            scene.configure(mode)
            built = part
        start = time.time()
        s = bpy.context.scene
        s.frame_set(frame)
        s.camera = bpy.data.objects[camera]
        part_file = folder / 'part.exr'
        s.render.filepath = str(part_file)
        bpy.ops.render.render(write_still=True)
        if not valid(part_file):
            raise RuntimeError('Blender did not write a readable frame %d' % frame)
        os.replace(part_file, frame_path(folder, frame))  # an interruption never leaves half a frame
        taken = round(time.time() - start, 2)
        with open(folder / 'timing.jsonl', 'a', encoding='utf-8') as log:
            log.write(json.dumps({'frame': frame, 'seconds': taken}) + '\n')
        print('%s frame %d: %.1f s' % (P.SCENE, frame, taken), flush=True)
