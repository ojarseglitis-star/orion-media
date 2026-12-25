"""Check a film package made by film.py: picture, sound, captions, provenance. Writes quality.json and a contact sheet.

Usage: python quality.py PACKAGE_DIR [--whisper MODEL_DIR]
Technical checks only. Facts, rights and taste still need a person.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import render as r

LOUDNESS = (-16.0, -13.0)       # LUFS
MAX_PEAK = -1.0                 # dBTP
MAX_FREEZE = 1.0                # seconds without any movement
MAX_WORD_ERRORS = 0.15


def srt_cues(text):
    """[(start, end, text)] in seconds."""
    def seconds(stamp):
        h, m, s = stamp.replace(',', '.').split(':')
        return int(h) * 3600 + int(m) * 60 + float(s)
    cues = []
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.split('\n')
        start, _, end = lines[1].partition(' --> ')
        cues.append((seconds(start), seconds(end), ' '.join(lines[2:])))
    return cues


def allowed_black(manifest):
    """Times where the film is meant to be dark: through-black transitions and the fades at both ends."""
    fps, at, spans = manifest['fps'], 0, []
    for number, scene in enumerate(manifest['scenes']):
        move = scene.get('transition') or {}
        half = move.get('frames', 0) / fps if move.get('type') == 'fade' else 0
        spans.append((at - half - .1, at + half + (.7 if number == 0 else .1)))
        at += scene['seconds']
    return spans + [(at - manifest.get('fade_out', 0) / fps - .1, at + 1)]


def measure(ffmpeg, video, sound):
    """One pass over the whole film; also proves that every frame can be decoded."""
    graph = '[0:v]blackdetect=d=0.1:pix_th=0.06,freezedetect=n=-66dB:d=' + str(MAX_FREEZE) + '[v]'
    maps = ['-map', '[v]']
    if sound:
        graph += ';[0:a]ebur128=peak=true[a]'
        maps += ['-map', '[a]']
    done = subprocess.run([ffmpeg, '-hide_banner', '-nostats', '-nostdin', '-xerror', '-i', str(video), '-filter_complex', graph, *maps,
                           '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=1800)
    log = done.stderr
    def last(pattern):
        found = re.findall(pattern, log)
        return float(found[-1]) if found else None
    return {'decodes': done.returncode == 0,
            'black': [[float(a), float(b)] for a, b in re.findall(r'black_start:([\d.]+) black_end:([\d.]+)', log)],
            'frozen_at': [float(t) for t in re.findall(r'freeze_start: ([\d.]+)', log)],
            'loudness_lufs': last(r'I:\s+(-?[\d.]+) LUFS'), 'peak_dbfs': last(r'Peak:\s+(-?[\d.]+) dBFS')}


def word_errors(expected, heard):
    """Share of words that differ (edit distance). Numbers may be written either way, so figures are left out."""
    import facts
    def words(text):
        found = re.findall(r"[a-z']+", re.sub(r'\d[\d,.]*', ' ', text.lower().replace('-', ' ')))
        return [w for w in found if w not in facts.UNITS and w not in facts.TENS and w not in facts.SCALES and w not in ('hundred', 'and', 'percent')]
    a, b = words(expected), words(heard)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1] / max(1, len(a))


def listen(ffmpeg, video, model_dir):
    """Transcribe with a local faster-whisper model; never downloads."""
    import numpy as np
    from faster_whisper import WhisperModel
    # FFmpeg reads the sound: faster-whisper 1.2.1 cannot open files with newer versions of its PyAV library.
    pcm = subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-i', str(video), '-vn', '-ac', '1', '-ar', '16000',
                          '-f', 's16le', '-'], check=True, capture_output=True, timeout=600).stdout
    model = WhisperModel(str(model_dir), device='cpu', compute_type='int8', local_files_only=True)
    segments, _ = model.transcribe(np.frombuffer(pcm, '<i2').astype(np.float32) / 32768, language='en', beam_size=5)
    return ' '.join(segment.text.strip() for segment in segments)


def judge(manifest, facts, cues, heard=None):
    """[(name, passed, detail)] from measured values."""
    total = sum(scene['seconds'] for scene in manifest['scenes'])
    planned = allowed_black(manifest)
    dark = [b for b in facts['black'] if not any(b[0] >= lo and b[1] <= hi for lo, hi in planned)]
    ordered = all(a[1] <= b[0] for a, b in zip(cues, cues[1:])) and all(a < b for a, b, _ in cues)
    checks = [('Video nolasāms līdz galam', facts['decodes'], ''),
              ('Nav neparedzēti melnu vietu', not dark, str(dark) if dark else ''),
              ('Attēls nesastingst', not facts['frozen_at'], str(facts['frozen_at']) if facts['frozen_at'] else ''),
              ('Subtitri secīgi un filmas robežās', bool(cues) and ordered and cues[-1][1] <= total, f'{len(cues)} rindas'),
              ('Katram klipam ir avots un licence', all(s.get('source') and s.get('license') for s in manifest['scenes']), ''),
              ('Atzīmēts kā nepublicējams melnraksts', manifest['publication_ready'] is False, '')]
    if facts['loudness_lufs'] is not None:
        loud, peak = facts['loudness_lufs'], facts['peak_dbfs']
        checks += [('Skaļums', LOUDNESS[0] <= loud <= LOUDNESS[1], f'{loud} LUFS'),
                   ('Skaņas maksimums', peak is not None and peak <= MAX_PEAK, f'{peak} dBTP'),
                   ('Norādīts, vai balss ir MI ģenerēta', manifest.get('voice') is not None, '')]
    if heard is not None:
        share = word_errors(' '.join(text for _, _, text in cues), heard)
        checks.append(('Balss saka scenārija tekstu', share <= MAX_WORD_ERRORS, f'{share:.1%} atšķirīgu vārdu'))
    return checks


def contact_sheet(ffmpeg, video, seconds, target, tiles=12):
    subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error', '-i', str(video), '-vf',
                    f'fps={tiles}/{seconds}:start_time=0,scale=480:-2,tile=4x{-(-tiles // 4)}', '-frames:v', '1', '-update', '1', str(target)],
                   check=True, timeout=600)


def inspect(package, out, whisper=None, ffmpeg=None):
    package, out = Path(package), Path(out)
    ffmpeg = r.find_tool('ffmpeg', ffmpeg)
    manifest = json.loads((package / 'render.json').read_text(encoding='utf-8'))
    video = package / 'video.mp4'
    facts = measure(ffmpeg, video, manifest.get('voice') is not None)
    heard = listen(ffmpeg, video, whisper) if whisper else None
    checks = judge(manifest, facts, srt_cues((package / 'captions.srt').read_text(encoding='utf-8')), heard)
    out.mkdir(parents=True, exist_ok=True)
    contact_sheet(ffmpeg, video, sum(scene['seconds'] for scene in manifest['scenes']), out / 'kadri.jpg')
    result = {'passed': all(ok for _, ok, _ in checks), 'video_sha256': r.sha256(video), 'measured': facts, 'transcript': heard,
              'checks': [{'name': name, 'passed': ok, 'detail': detail} for name, ok, detail in checks]}
    (out / 'quality.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('package', type=Path)
    p.add_argument('--out', type=Path, help='default: the package folder')
    p.add_argument('--whisper', type=Path, help='folder of a local faster-whisper model, to compare speech with the captions')
    a = p.parse_args(argv)
    try:
        result = inspect(a.package, a.out or a.package, a.whisper)
    except (OSError, ValueError, ImportError, r.RenderError, subprocess.SubprocessError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    for check in result['checks']:
        print('OK  ' if check['passed'] else 'FAIL', check['name'], check['detail'])
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
