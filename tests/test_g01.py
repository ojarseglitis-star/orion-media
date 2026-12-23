"""Motion of the G01 scene without Blender: taut ropes, no slip, no collisions."""
import math
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'blender'))
import g01_frame_test as g


class MotionTest(unittest.TestCase):
    def test_controlled_lowering(self):
        z = [g.weight_z(f) for f in range(g.FRAMES)]
        self.assertAlmostEqual(z[0], g.TOP_Z)
        self.assertAlmostEqual(z[-1], g.BOTTOM_Z)
        steps = [a - b for a, b in zip(z, z[1:])]
        self.assertTrue(all(s > 0 for s in steps))
        self.assertLess(steps[0], max(steps) / 10)
        self.assertLess(steps[-1], max(steps) / 10)

    def test_rope_length_matches_drum_rotation(self):
        top, bottom = g.rope_ends(0)
        for frame in range(g.FRAMES):
            a, b = g.rope_ends(frame)
            paid_out = (a - b) - (top - bottom)
            self.assertAlmostEqual(paid_out, g.drum_angle(frame) * (g.DRUM_RADIUS + g.ROPE_RADIUS))

    def test_weight_clears_drum_and_floor(self):
        half = g.WEIGHT_SIZE[2] / 2
        self.assertLess(g.TOP_Z + half, g.DRUM_Z - 0.9)      # 0.9 is the flange radius
        self.assertGreater(g.BOTTOM_Z - half, 0)
        self.assertTrue(all(abs(x) < g.WEIGHT_SIZE[0] / 2 for x in g.ROPE_X))

    def test_stills_show_different_drum_positions(self):
        turns = [g.drum_angle(f) / math.tau for f in g.TEST_FRAMES]
        self.assertEqual(g.TEST_FRAMES, (0, g.FRAMES // 2, g.FRAMES - 1))
        self.assertTrue(turns[0] < turns[1] < turns[2])

    def test_resume_repeats_missing_and_damaged_frames(self):
        def chunk(kind, body):
            return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))

        def png(pixel, extra=b''):
            return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 0, 0, 0, 0)) + extra
                    + chunk(b'IDAT', zlib.compress(bytes([0, pixel]))) + chunk(b'IEND', b''))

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


if __name__ == '__main__':
    unittest.main()
