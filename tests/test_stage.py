"""The generated scenes without Blender: specs, frame checks and text in the picture."""
import json
import struct
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

import cycle

STAGE = Path(__file__).resolve().parents[1] / 'blender' / 'stage'


def load(name):
    """blender/stage/make_clip.py; its spec module must not stay on the import path of other tests."""
    import importlib.util
    with mock.patch.object(sys, 'path', [str(STAGE), *sys.path]), mock.patch.dict(sys.modules):
        sys.modules.pop('spec', None)
        source = importlib.util.spec_from_file_location('orion_stage_' + name, STAGE / f'{name}.py')
        module = importlib.util.module_from_spec(source)
        source.loader.exec_module(module)
    return module


S, M = cycle.load_stage_spec(), load('make_clip')


def png(*extra):
    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 0, 0, 0, 0)) + b''.join(chunk(*e) for e in extra)
            + chunk(b'IDAT', zlib.compress(b'\0\0')) + chunk(b'IEND', b''))


class SpecTest(unittest.TestCase):
    def test_every_prop_is_made_of_valid_parts(self):
        for name in S.PROPS:
            with self.subTest(name):
                S._check_objects(S.layout(S.validate({'props': [name]})))

    def test_props_stand_side_by_side(self):
        placed = S.layout(S.validate({'props': ['house', 'tank', 'battery']}))
        widths = [S.PROPS[p]()[0] for p in ('house', 'tank', 'battery')]
        for (a, b), (wa, wb) in zip(zip(placed, placed[1:]), zip(widths, widths[1:])):
            self.assertAlmostEqual(b['at'][0] - a['at'][0], (wa + wb) / 2 + 2)

    def test_gears_mesh(self):
        big, small = [p for p in S.gears()[1] if p.get('spin')]
        teeth = [next(p for p in wheel['parts'] if p['shape'] == 'gear') for wheel in (big, small)]
        self.assertAlmostEqual(big['spin'][1] * teeth[0]['teeth'], -small['spin'][1] * teeth[1]['teeth'])   # equal speed at the teeth
        module = {round(t['size'][0] / (t['teeth'] + 2), 6) for t in teeth}
        self.assertEqual(len(module), 1)                                        # teeth of the same size
        self.assertAlmostEqual(small['at'][0] - big['at'][0], module.pop() * sum(t['teeth'] for t in teeth) / 2)

    def test_scenery_is_made_of_valid_parts(self):
        for name in ('city', 'trees', 'hall'):
            with self.subTest(name):
                parts = S.backdrop(name, 12, 9)
                self.assertEqual(parts, S.backdrop(name, 12, 9))                # the same in every run
                for part in parts:
                    S._check_objects([part])

    def test_every_material_can_be_made(self):
        surfaces = (STAGE / 'surfaces.py').read_text(encoding='utf-8')
        for name in S.MATERIALS:
            self.assertIn(f"'{name}': ((", surfaces)

    def test_bars_are_proportional(self):
        self.assertEqual(S.bar_heights([{'value': 50}, {'value': 100}], 9), [4.5, 9])

    def test_bad_specs(self):
        for bad in (None, {}, {'props': ['ufo']}, {'props': ['house'] * 5}, {'props': ['house'], 'look': 'neon'}, {'props': ['house'], 'x': 1},
                    {'bars': [{'label': 'a', 'value': 1}]}, {'bars': [{'label': 'a', 'value': 1}, {'label': 'b', 'value': -1}]},
                    {'props': ['house'], 'title': 'two\nlines'}, {'objects': [{'shape': 'box', 'at': [0, 0, 0], 'size': [1, 1, 0], 'material': 'steel'}]},
                    {'objects': [{'shape': 'tube', 'at': [0, 0, 0], 'size': [1, 1, 1], 'material': 'steel'}]},
                    {'objects': [{'shape': 'gear', 'at': [0, 0, 0], 'size': [1, 1, 1], 'material': 'steel', 'teeth': 5000}]},
                    {'objects': [{'shape': 'box', 'at': [0, 0, 'frame'], 'size': [1, 1, 1], 'material': 'steel'}]}):
            with self.subTest(bad), self.assertRaises(ValueError):
                S.validate(bad)

    def test_direction_keeps_one_light_and_changes_the_camera(self):
        specs = [{'props': ['house']} for _ in range(5)]
        S.direct(specs)
        self.assertEqual([s['look'] for s in specs], ['gold'] * 4 + ['dusk'])
        self.assertTrue(all(a['camera'] != b['camera'] for a, b in zip(specs, specs[1:])))


class FrameTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_damaged_frames(self):
        good, path = png(), self.folder / 'f.png'
        for data, ok in ((good, True), (png((b'caBX', b'provenance')), True), (good[:-6], False), (b'', False),
                         (good.replace(b'IDAT', b'IDAX'), False), (good[:20] + b'\x09' + good[21:], False)):
            path.write_bytes(data)
            with self.subTest(data):
                self.assertIs(M.valid_png(path), ok)
        self.assertFalse(M.valid_png(self.folder / 'missing.png'))

    def scene(self, **changes):
        return {'id': 'a', 'seconds': 1, 'fps': 30, 'spec': S.validate({'props': ['house'], **changes})}

    def test_other_settings_get_other_frames(self):
        marks = {M.fingerprint(self.scene(), 'preview'), M.fingerprint(self.scene(), 'production'), M.fingerprint(self.scene(look='day'), 'preview')}
        self.assertEqual(len(marks), 3)

    def test_interrupted_render_continues(self):
        class FakeBuilder:
            shown = []

            def __init__(self, bpy, spec, frames, fps):
                self.scene = mock.Mock()
                self.scene.frame_set = self.shown.append

            def build(self):
                pass

            def configure(self, mode):
                pass
        bpy = mock.Mock()

        def render(write_still):
            if len(FakeBuilder.shown) == 11:
                raise KeyboardInterrupt
            next(self.folder.glob('frames/*')).joinpath('part.png').write_bytes(png())
        bpy.ops.render.render.side_effect = render
        with mock.patch.object(M, 'Builder', FakeBuilder), redirect_stdout(StringIO()), \
                mock.patch.object(M, 'encode', lambda ffmpeg, frames, scene, mode, target: target.write_bytes(b'video')), \
                mock.patch.object(M.shutil, 'which', lambda name: name):
            with self.assertRaises(KeyboardInterrupt):
                M.make(self.scene(), 'preview', self.folder, bpy=bpy)
            self.assertFalse((self.folder / 'a.json').exists())
            FakeBuilder.shown.clear()
            bpy.ops.render.render.side_effect = lambda write_still: next(self.folder.glob('frames/*')).joinpath('part.png').write_bytes(png())
            record = M.make(self.scene(), 'preview', self.folder, bpy=bpy)
        self.assertEqual(FakeBuilder.shown, list(range(11, 31)))        # ten finished frames were kept
        self.assertEqual(record['clip']['sha256'], M.sha256(self.folder / 'a.mp4'))
        self.assertEqual(json.loads((self.folder / 'a.json').read_text(encoding='utf-8')), record)

    def test_scene_file_must_match(self):
        path = self.folder / 'a.json'
        for change in ({'id': 'b'}, {'seconds': 1.5}, {'fps': 24}):
            path.write_text(json.dumps({**self.scene(), **change}), encoding='utf-8')
            with self.subTest(change), self.assertRaises(ValueError):
                M.read_scene(path, 'a')


if __name__ == '__main__':
    unittest.main()
