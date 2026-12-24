"""Gravity film renderer without Blender: motion, command line, resume rules and the record for film.py."""
import importlib
import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import film

FOLDER = ROOT / 'blender' / 'gravity_film'
NAMES = ('physics', 'frames', 'make_clip')
before = {n: sys.modules.pop(n, None) for n in NAMES}       # these names are short; do not disturb other tests
sys.path.insert(0, str(FOLDER))
try:
    P, frames, mc = (importlib.import_module(n) for n in NAMES)
finally:
    while str(FOLDER) in sys.path:
        sys.path.remove(str(FOLDER))
    for n in NAMES:
        sys.modules.pop(n, None)
        if before[n] is not None:
            sys.modules[n] = before[n]

LENGTHS = {'hook': 240, 'charge': 300, 'discharge': 240, 'power': 270, 'catch': 300, 'scale': 330, 'close': 180}


def run(*args):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = mc.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class MotionTest(unittest.TestCase):
    def tearDown(self):
        P.use('test')

    def test_scene_lengths_follow_the_narration(self):
        listed = json.loads(run('--list')[1])
        self.assertEqual({s['id']: s['frames'] for s in listed}, LENGTHS)
        self.assertEqual(sum(s['seconds'] for s in listed), 62)
        for name in LENGTHS:
            P.use(name)
            self.assertEqual([f for a, b in P.SHOTS for f in range(a, b + 1)], list(range(1, P.FRAMES + 1)))

    def test_weight_stays_in_the_shaft_and_moves_without_jerks(self):
        for name in LENGTHS:
            P.use(name)
            z = [P.weight_z(f) for f in range(1, P.FRAMES + 1)]
            speed = [(b - a) * P.FPS for a, b in zip(z, z[1:])]
            self.assertGreaterEqual(min(z), 3.5 - 1e-6)
            self.assertLessEqual(max(z), 33.5 + 1e-6)
            self.assertLessEqual(max(map(abs, speed)), P.SPEED + 1e-6)
            self.assertLessEqual(max(abs(b - a) * P.FPS for a, b in zip(speed, speed[1:])), 0.8 + 1e-6)

    def test_narrated_figures(self):
        self.assertEqual(P.MASS, 420_000)
        self.assertAlmostEqual(P.power_w() / 1e6, 8.24, places=2)
        P.use('charge')
        self.assertAlmostEqual(P.weight_z(300), 33.5)
        P.use('catch')
        self.assertAlmostEqual(P.weight_z(300), 3.5)

    def test_rope_does_not_slip_on_the_sheave(self):
        for name in LENGTHS:
            P.use(name)
            paid_out = P.hanging_rope(P.FRAMES) - P.hanging_rope(1)
            self.assertAlmostEqual(paid_out, -P.sheave_angle(P.FRAMES) * P.SHEAVE_R)


class FramesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def test_folder_belongs_to_one_scene_mode_and_code_version(self):
        folder = self.out / 'a'
        frames.claim(folder, {'mode': 'preview'})
        frames.claim(folder, {'mode': 'preview'})
        with self.assertRaisesRegex(ValueError, 'other settings'):
            frames.claim(folder, {'mode': 'production'})

    def test_frames_of_unknown_origin_are_refused(self):
        (self.out / 'f0001.exr').write_bytes(b'x')
        with self.assertRaisesRegex(ValueError, 'unknown origin'):
            frames.claim(self.out, {'mode': 'preview'})

    def test_timing_survives_a_line_cut_short(self):
        (self.out / 'timing.jsonl').write_text('{"frame": 1, "seconds": 9}\n{"frame": 1, "seconds": 5}\n{"frame": 2, "se')
        self.assertEqual(frames.seconds(self.out), {1: 5})

    def test_missing_frames_are_pending(self):
        self.assertEqual(frames.pending([1, 2], self.out), [1, 2])


class ClipTest(unittest.TestCase):
    """The whole command with the renderer and the encoder replaced."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(P.use, 'test')
        self.out = Path(tmp.name).resolve()
        self.rendered = []
        self.encode = lambda folder, video: Path(video).write_bytes(b'video of ' + P.SCENE.encode())
        self.post = types.SimpleNamespace(encode=lambda *a: self.encode(*a),
                                          still=lambda folder, frame, path: Path(path).write_bytes(b'png'))
        facts = {'codec': 'h264', 'frames': 1}
        for patch in (mock.patch.dict(sys.modules, {'post': self.post}),
                      mock.patch.object(mc, 'check_tools'),
                      mock.patch.object(mc, 'probe', return_value=facts),
                      mock.patch.object(mc, 'settings', side_effect=lambda name, mode: {'scene': name, 'mode': mode}),
                      mock.patch.object(mc.frames, 'render', side_effect=lambda *a: self.rendered.append(a))):
            patch.start()
            self.addCleanup(patch.stop)

    def record(self, name):
        return json.loads((self.out / (name + '.json')).read_text(encoding='utf-8'))

    def test_clip_entries_make_a_valid_film(self):
        scenes = []
        for s in mc.scenes():
            self.assertEqual(run('--scene', s['id'], '--mode', 'production', '--out', self.out)[0], 0)
            entry = self.record(s['id'])['clip']
            self.assertEqual(entry['sha256'], mc.sha256(self.out / entry['file']))
            scenes.append({'seconds': int(s['seconds']), 'voice': 'Text.', 'visual': 'Picture.', 'clip': entry})
        document = {'title': 'T', 'description': 'D', 'sources': ['https://example.org'],
                    'profile': 'landscape_1080p30', 'scenes': scenes}
        self.assertEqual(film.validate_film(document)[1], 62)
        self.assertEqual([len(s['clip']['assets']) for s in scenes], [1, 1, 1, 1, 1, 0, 2])
        self.assertFalse(self.record('hook')['publication_ready'])

    def test_failed_encoding_keeps_the_previous_clip(self):
        self.assertEqual(run('--scene', 'charge', '--out', self.out)[0], 0)
        old = self.record('charge')

        def fail(folder, video):
            Path(video).write_bytes(b'half')
            raise RuntimeError('FFmpeg failed with exit code 1')
        self.encode = fail
        code, _, err = run('--scene', 'charge', '--out', self.out)
        self.assertEqual((code, self.record('charge')), (1, old))
        self.assertIn('FFmpeg failed', err)
        self.assertEqual((self.out / 'charge.mp4').read_bytes(), b'video of charge')

    def test_preview_cannot_replace_a_production_clip(self):
        self.assertEqual(run('--scene', 'charge', '--mode', 'production', '--out', self.out)[0], 0)
        code, _, err = run('--scene', 'charge', '--mode', 'preview', '--out', self.out)
        self.assertEqual((code, self.record('charge')['mode']), (1, 'production'))
        self.assertIn('another mode', err)

    def test_single_frames_become_stills_without_a_clip(self):
        self.assertEqual(run('--scene', 'charge', '--frames', 5, 150, '--out', self.out)[0], 0)
        self.assertEqual(self.rendered[0][2], [5, 150])
        self.assertTrue((self.out / 'charge_preview_f0150.png').exists())
        self.assertFalse((self.out / 'charge.json').exists())
        self.assertEqual(run('--scene', 'charge', '--frames', 301, '--out', self.out)[0], 1)


class ToolsTest(unittest.TestCase):
    def test_missing_ffmpeg_is_reported_before_rendering(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mc.shutil, 'which', return_value=None), \
                mock.patch.object(mc.frames, 'render') as render:
            code, _, err = run('--scene', 'charge', '--out', tmp)
        self.assertEqual(code, 1)
        self.assertIn('ffmpeg not found', err)
        render.assert_not_called()

    def test_end_text_needs_drawtext(self):
        listing = types.SimpleNamespace(stdout=' T.. fade V->V Fade.\n')
        with mock.patch.object(mc.shutil, 'which', return_value='ffmpeg'), \
                mock.patch.object(mc.subprocess, 'run', return_value=listing):
            mc.check_tools('charge')
            with self.assertRaisesRegex(RuntimeError, 'drawtext'):
                mc.check_tools('close')

    def test_short_clip_is_refused(self):
        P.use('charge')
        self.addCleanup(P.use, 'test')
        stream = {'nb_read_frames': '299', 'avg_frame_rate': '30/1'}
        answer = types.SimpleNamespace(stdout=json.dumps({'streams': [stream]}))
        with mock.patch.object(mc.subprocess, 'run', return_value=answer), \
                self.assertRaisesRegex(RuntimeError, '299 frames'):
            mc.probe('x.mp4')


if __name__ == '__main__':
    unittest.main()
