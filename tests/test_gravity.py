import shutil
import tempfile
import unittest
from pathlib import Path

import gravity
from telegram_control import load_preview
from test_render import load_pilot, write_tone


class GravityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = load_pilot()
        for i, splits in enumerate(((4, 6), (6, 9), (7, 7), (5, 6, 7), (6, 9, 5))):
            words = self.data["scenes"][i]["voice"].split()
            for j, count in enumerate(splits):
                p = self.root / f"p{i}-{j}.wav"
                write_tone(p, 1, rate=gravity.RATE)
                p.with_suffix(".txt").write_text(" ".join(words[:count]), encoding="utf-8")
                words = words[count:]
            self.assertFalse(words)

    def cues(self):
        return gravity.timeline(self.data, self.root, self.root / "a.wav", self.root / "a.srt")

    def test_alignment_and_motion(self):
        cues = self.cues()
        self.assertEqual(len(cues), 12)
        self.assertTrue(all(b-a == 1000 for a,b,_ in cues))
        self.assertTrue(all(x[1] <= y[0] for x,y in zip(cues, cues[1:])))
        frames = gravity.frames(self.data, cues)
        self.assertNotEqual(next(frames), next(frames))

    def test_wrong_text_and_overrun(self):
        path = self.root / "p0-0.txt"
        path.write_text("Wrong")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.cues()
        path.write_text("Could you store sunlight")
        write_tone(path.with_suffix(".wav"), 5, rate=gravity.RATE)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.cues()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg needed")
    def test_ffmpeg_preview(self):
        out = self.root / "out"
        m = gravity.produce(self.root, out, "Synthetic test tones only")
        self.assertFalse(m["publication_ready"])
        self.assertEqual(m["caption_count"], 12)
        self.assertEqual(load_preview(out)[1], m["video_sha256"])
