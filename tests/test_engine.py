import json
import tempfile
import unittest
from pathlib import Path
from engine import build, timestamp

class EngineTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((Path(__file__).resolve().parents[1] / 'content/pilot.json').read_text(encoding='utf-8'))
    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            build(self.data, tmp)
            p = Path(tmp)
            self.assertEqual(len(list(p.iterdir())), 4)
            self.assertIn('00:00:43,000', (p/'captions.srt').read_text())
            self.assertFalse(json.loads((p/'metadata.json').read_text())['publication_ready'])
    def test_missing_sources(self):
        self.data['sources'] = []
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError): build(self.data, tmp)
    def test_bad_duration(self):
        self.data['scenes'][0]['seconds'] = -1
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError): build(self.data, tmp)
    def test_timestamp(self):
        self.assertEqual(timestamp(3661), '01:01:01,000')
