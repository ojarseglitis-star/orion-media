"""Motion of the G01 scene without Blender: taut ropes, no slip, no collisions."""
import json
import math
import struct
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender'))
import g01_frame_test as g


def chunk(kind, body):
    return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))


def png(pixel, extra=b''):
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 0, 0, 0, 0)) + extra
            + chunk(b'IDAT', zlib.compress(bytes([0, pixel]))) + chunk(b'IEND', b''))


class MotionTest(unittest.TestCase):
    def test_controlled_lowering(self):
        z = [g.weight_z(f) for f in range(g.FRAMES)]
        self.assertAlmostEqual(z[0], g.TOP_Z)
        self.assertAlmostEqual(z[-1], g.BOTTOM_Z)
        steps = [a - b for a, b in zip(z, z[1:])]
        self.assertTrue(all(s > 0 for s in steps))
        self.assertLess(steps[0], max(steps) / 10)
        self.assertLess(steps[-1], max(steps) / 10)

    def test_rope_neither_stretches_nor_slips(self):
        start = g.hanging_length(0, 0.0)
        for frame in range(g.FRAMES):
            angle = g.drum_angle(frame)
            self.assertAlmostEqual(g.hanging_length(frame, angle) - start, angle * g.WIND)
            for x in g.ROPE_X:
                lengths = [g.rope_length() * i / 2000 for i in range(2001)]
                points = [g.rope_point(s, frame, x) for s in lengths]
                self.assertAlmostEqual(sum(map(math.dist, points, points[1:])), g.rope_length(), delta=0.002)

    def test_rope_ends_stay_on_clamp_and_lug(self):
        for x in g.ROPE_X:
            clamp = g.rope_point(0, 0, x)
            for frame in range(g.FRAMES):
                lug = g.rope_point(g.rope_length(), frame, x)
                expected = (x, g.rope_y(), g.weight_z(frame) + g.WEIGHT_SIZE[2] / 2)
                self.assertLess(math.dist(lug, expected), 1e-9)
                # The clamp turns with the drum: a positive turn about +X.
                a, y, z = g.drum_angle(frame), clamp[1], clamp[2] - g.DRUM_Z
                turned = (clamp[0], y * math.cos(a) - z * math.sin(a), g.DRUM_Z + y * math.sin(a) + z * math.cos(a))
                self.assertLess(math.dist(g.rope_point(0, frame, x), turned), 1e-9)

    def test_winding_fits_drum_and_ropes_hang_almost_straight(self):
        for frame in range(g.FRAMES):
            angle = g.drum_angle(frame)
            self.assertLess(abs(g.rope_shift(angle)) / g.hanging_length(frame, angle), math.tan(math.radians(2)))
        self.assertLess(max(abs(g.rope_point(0, f, x)[0]) for f in (0, 119) for x in g.ROPE_X), 1.5)
        self.assertGreater(g.ROPE_TURNS - g.drum_angle(g.FRAMES - 1) / math.tau, 3)      # turns left at the bottom
        self.assertGreater(g.ROPE_PITCH, 2 * g.ROPE_RADIUS)

    def test_painted_marks_do_not_appear_to_run_backwards(self):
        fastest = max(g.weight_z(f) - g.weight_z(f + 1) for f in range(g.FRAMES - 1))
        self.assertLess(fastest, g.MARK_EVERY / 4)

    def test_weight_clears_drum_and_floor(self):
        half = g.WEIGHT_SIZE[2] / 2
        self.assertLess(g.TOP_Z + half, g.DRUM_Z - 0.9)      # 0.9 is the flange radius
        self.assertGreater(g.BOTTOM_Z - half, 0)
        self.assertTrue(all(abs(x) < g.WEIGHT_SIZE[0] / 2 for x in g.ROPE_X))

    def test_stills_show_different_drum_positions(self):
        turns = [g.drum_angle(f) / math.tau for f in g.TEST_FRAMES]
        self.assertEqual(g.TEST_FRAMES, (0, g.FRAMES // 2, g.FRAMES - 1))
        self.assertTrue(turns[0] < turns[1] < turns[2])

    def test_gears_mesh_without_overlap(self):
        def turned(points, angle, y=0.0):
            c, s = math.cos(angle), math.sin(angle)
            return [(y + p * c - q * s, p * s + q * c) for p, q in points]

        def inside(point, polygon):
            (y, z), hit = point, False
            for (y1, z1), (y2, z2) in zip(polygon, polygon[1:] + polygon[:1]):
                if (z1 > z) != (z2 > z) and y < y1 + (z - z1) * (y2 - y1) / (z2 - z1):
                    hit = not hit
            return hit

        def near(points):
            return [p for p in points if abs(p[1]) < 0.25 and g.GEAR_DISTANCE - 0.36 < p[0] < 0.96]

        gear, pinion = g.gear_outline(g.GEAR_TEETH), g.gear_outline(g.PINION_TEETH, math.pi / g.PINION_TEETH)
        self.assertEqual(g.GEAR_RATIO, 3)
        for step in range(24):                       # two tooth pitches
            angle = step * math.tau / g.GEAR_TEETH / 12
            a, b = turned(gear, angle), turned(pinion, -g.GEAR_RATIO * angle, g.GEAR_DISTANCE)
            self.assertFalse([p for p in near(b) if inside(p, a)], step)
            self.assertFalse([p for p in near(a) if inside(p, b)], step)
            # Driven slightly further, the drum gear must push into the pinion: the teeth really touch.
            pushed = turned(gear, angle + 2.5 * g.BACKLASH / (g.GEAR_MODULE * g.GEAR_TEETH / 2))
            self.assertTrue([p for p in near(b) if inside(p, pushed)] + [p for p in near(pushed) if inside(p, b)], step)

    def test_resume_repeats_missing_and_damaged_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, rows = Path(tmp), []
            for frame in range(5):
                path = out / f'{frame}.png'
                path.write_bytes(png(frame))
                rows.append({'frame': frame, 'samples': 32, 'file': path.name, 'image_sha256': g.image_sha256(path)})
            (out / '0.png').write_bytes(png(0, chunk(b'caBX', b'added by storage')))     # same image: done
            (out / '1.png').write_bytes(png(1)[:-20])                                    # cut off
            (out / '2.png').unlink()                                                     # missing
            (out / '3.png').write_bytes(png(9))                                          # another image
            self.assertEqual(g.pending(rows, out, range(6), 32), [1, 2, 3, 5])
            self.assertEqual(g.pending(rows, out, range(3), 64), [0, 1, 2])

    def test_selected_frames_keep_the_record_of_a_full_render(self):
        bpy, scene, posed = mock.MagicMock(), mock.MagicMock(), []
        bpy.app.version_string = 'test'
        bpy.ops.render.render.side_effect = lambda **_: Path(scene.render.filepath).write_bytes(png(posed[-1]))

        def run(*args):
            posed.clear()
            with mock.patch.dict(sys.modules, bpy=bpy), mock.patch.object(g, 'build', lambda _: (scene, posed.append)), \
                    redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                g.main([tmp, *args])
            return list(posed)

        with tempfile.TemporaryDirectory() as tmp:
            def recorded():
                return sorted(r['frame'] for r in json.loads((Path(tmp) / 'frames.json').read_text())['renders'])

            self.assertEqual(run('--samples', '32', '--animation'), list(range(g.FRAMES)))
            (Path(tmp) / 'g01_f059_s32.png').unlink()
            self.assertEqual(run('--samples', '32', '--frames', '58', '59', '60'), [59])
            self.assertEqual(recorded(), list(range(g.FRAMES)))
            self.assertEqual(run('--samples', '32', '--animation'), [])
            with self.assertRaises(SystemExit):       # other settings must not replace the record either
                run('--samples', '32', '--scale', '50', '--frames', '58')
            self.assertEqual(recorded(), list(range(g.FRAMES)))


if __name__ == '__main__':
    unittest.main()
