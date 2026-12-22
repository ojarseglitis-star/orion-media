"""Offline editorial package generator; never publishes."""
import argparse
import json
from pathlib import Path


def timestamp(seconds):
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f'{h:02}:{m:02}:{s:02},000'


PILOT_SECONDS = (15, 60)


def validate(data, limits=PILOT_SECONDS):
    """Validate a pilot document and return (sources, scenes, total_seconds). Fails closed."""
    if not isinstance(data, dict):
        raise ValueError('Expected JSON object')
    for key in ('title', 'description'):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f'Missing {key}')
    sources = data.get('sources')
    if not isinstance(sources, list) or not sources or any(not isinstance(s, str) or not s.startswith('https://') for s in sources):
        raise ValueError('HTTPS sources required')
    scenes = data.get('scenes')
    if not isinstance(scenes, list) or not scenes:
        raise ValueError('Scenes required')
    elapsed = 0
    for scene in scenes:
        if not isinstance(scene, dict):
            raise ValueError('Invalid scene')
        duration = scene.get('seconds')
        if type(duration) is not int or not 1 <= duration <= 60:
            raise ValueError('Invalid scene duration')
        for key in ('voice', 'visual'):
            if not isinstance(scene.get(key), str) or not scene[key].strip():
                raise ValueError(f'Missing scene {key}')
        # Voice text becomes one SRT cue; line breaks or an arrow could forge extra cues.
        if '-->' in scene['voice'] or any(ord(c) < 32 or c in '\x7f\x85\u2028\u2029' for c in scene['voice']):
            raise ValueError('Scene voice must be a single line without control characters or "-->"')
        elapsed += duration
    if not limits[0] <= elapsed <= limits[1]:
        raise ValueError(f'Total duration must be {limits[0]}–{limits[1]} seconds')
    return sources, scenes, elapsed


def build(data, out, limits=PILOT_SECONDS):
    sources, scenes, _ = validate(data, limits)
    elapsed = 0
    captions, voices, boards = [], [], []
    for i, scene in enumerate(scenes, 1):
        duration = scene['seconds']
        captions.append(f'{i}\n{timestamp(elapsed)} --> {timestamp(elapsed + duration)}\n{scene["voice"]}\n')
        voices.append(scene['voice'])
        boards.append(f'{elapsed}–{elapsed + duration}s: {scene["visual"]}')
        elapsed += duration
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, value in {'script.txt': '\n\n'.join(voices), 'captions.srt': '\n'.join(captions), 'storyboard.md': '# Draft storyboard\n\n'+'\n\n'.join(boards), 'metadata.json': json.dumps({'title': data['title'], 'description': data['description'], 'sources': sources, 'duration_seconds': elapsed, 'status': 'draft', 'publication_ready': False}, indent=2)}.items():
        (out / name).write_text(value+'\n', encoding='utf-8')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    build(json.loads(a.input.read_text(encoding='utf-8')), a.output)
