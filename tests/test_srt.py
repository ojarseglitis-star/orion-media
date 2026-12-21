"""SRT boundaries, overlap and text for two scenarios. Synthetic tones only, not transcription."""
import copy
import re
import tempfile
import unittest
from pathlib import Path

import engine
import gravity
from test_render import load_pilot, write_tone

CUE = re.compile(r'(\d+)\n(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})\n(.+)')


def parse_srt(text):
    """Strict parser: numbered single-line cues separated by blank lines. Returns [(start_ms, end_ms, text)]."""
    cues = []
    for number, block in enumerate(text.strip().split('\n\n'), 1):
        match = CUE.fullmatch(block)
        if not match or int(match[1]) != number:
            raise AssertionError(f'Malformed cue {number}: {block!r}')
        h1, m1, s1, f1, h2, m2, s2, f2 = map(int, match.groups()[1:9])
        cues.append((((h1 * 60 + m1) * 60 + s1) * 1000 + f1, ((h2 * 60 + m2) * 60 + s2) * 1000 + f2, match[10]))
    return cues


def second_scenario():
    """Different text, scene lengths and total (24 s) from the pilot."""
    data = copy.deepcopy(load_pilot())
    data['title'] = 'Synthetic second scenario'
    texts = ('Alpha one two three.', 'Bravo one two three.', 'Charlie one two three.',
             'Delta one two three four five.', 'Echo one two three four five.')
    for scene, seconds, voice in zip(data['scenes'], (3, 4, 5, 6, 6), texts):
        scene.update(seconds=seconds, voice=voice)
    return data


SCENARIOS = {'pilot': (load_pilot, ((4, 6), (6, 9), (7, 7), (5, 6, 7), (6, 9, 5))),
             'second': (second_scenario, ((2, 2), (2, 2), (2, 2), (2, 2, 2), (2, 2, 2)))}


class SrtTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def check(self, cues, total):
        self.assertGreaterEqual(cues[0][0], 0)
        self.assertLessEqual(cues[-1][1], total * 1000)
        self.assertTrue(all(start < end for start, end, _ in cues))
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(cues, cues[1:])))

    def test_scene_captions(self):
        for name, (load, _) in SCENARIOS.items():
            with self.subTest(name):
                data = load()
                engine.build(data, self.root / name)
                cues = parse_srt((self.root / name / 'captions.srt').read_text(encoding='utf-8'))
                total = sum(s['seconds'] for s in data['scenes'])
                self.check(cues, total)
                self.assertEqual(cues[-1][1], total * 1000)
                self.assertEqual([c[2] for c in cues], [s['voice'] for s in data['scenes']])

    def test_phrase_captions(self):
        for name, (load, splits) in SCENARIOS.items():
            with self.subTest(name):
                data = load()
                folder = self.root / name
                folder.mkdir()
                for i, counts in enumerate(splits):
                    words = data['scenes'][i]['voice'].split()
                    for j, count in enumerate(counts):
                        path = folder / f'p{i}-{j}.wav'
                        write_tone(path, 0.7 + 0.1 * j, rate=gravity.RATE)
                        path.with_suffix('.txt').write_text(' '.join(words[:count]), encoding='utf-8')
                        words = words[count:]
                    self.assertFalse(words)
                originals = {p.name: p.read_bytes() for p in folder.iterdir()}
                returned = gravity.timeline(data, folder, self.root / 'a.wav', self.root / 'a.srt')
                cues = parse_srt((self.root / 'a.srt').read_text(encoding='utf-8'))
                self.assertEqual(cues, returned)
                self.check(cues, sum(s['seconds'] for s in data['scenes']))
                self.assertEqual(' '.join(c[2] for c in cues), ' '.join(s['voice'] for s in data['scenes']))
                start = 0
                position = 0
                for scene, counts in zip(data['scenes'], splits):
                    end = start + scene['seconds'] * 1000
                    for cue in cues[position:position + len(counts)]:
                        self.assertTrue(start <= cue[0] < cue[1] <= end)
                    position += len(counts)
                    start = end
                self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, originals)

    def test_text_that_would_break_srt_rejected(self):
        for voice in ('Hello.\n\n9\n00:00:01,000 --> 00:00:02,000\nInjected', 'Two\nlines', 'Two\rlines',
                      'Nul\x00byte', 'Next\u2028line', 'a --> b'):
            with self.subTest(voice):
                data = load_pilot()
                data['scenes'][0]['voice'] = voice
                with self.assertRaises(ValueError):
                    engine.build(data, self.root / 'out')
                self.assertFalse((self.root / 'out').exists())


if __name__ == '__main__':
    unittest.main()
