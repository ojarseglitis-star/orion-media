"""Synthetic path: JSON -> SRT -> FFmpeg -> ffprobe/hash -> Telegram mock decision. No network."""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import render
from telegram_control import Controller
from test_render import load_pilot, write_tone
from test_srt import parse_srt
from test_telegram_control import FakeAPI, update

OWNER = 100


def short_pilot():
    """15 s synthetic document, the shortest that engine.py accepts."""
    return {'title': 'Synthetic E2E pilot', 'description': 'Test data only.', 'sources': ['https://example.org/source'],
            'scenes': [{'seconds': 7, 'voice': 'First synthetic line.', 'visual': 'Intro.', 'diagram': 'intro'},
                       {'seconds': 8, 'voice': 'Second synthetic line.', 'visual': 'Scale.', 'diagram': 'scale'}]}


class InvalidInputTest(unittest.TestCase):
    def test_rejected_before_ffmpeg_and_output(self):
        def scene(**change):
            data = short_pilot()
            data['scenes'][0].update(change)
            return data
        documents = {'no sources': {**short_pilot(), 'sources': []}, 'no scenes': {**short_pilot(), 'scenes': []},
                     'too short': {**short_pilot(), 'scenes': short_pilot()['scenes'][:1]},
                     'too long': {**short_pilot(), 'scenes': short_pilot()['scenes'] * 5},
                     'boolean seconds': scene(seconds=True), 'zero seconds': scene(seconds=0),
                     'blank voice': scene(voice='  '), 'cue injection': scene(voice='a --> b'),
                     'unknown diagram': scene(diagram='missing')}
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / 'in.json', Path(tmp) / 'out'
            for name, document in documents.items():
                with self.subTest(name), mock.patch('render._run') as run, mock.patch('render.sys.stderr'):
                    source.write_text(json.dumps(document), encoding='utf-8')
                    self.assertEqual(render.main([str(source), str(out)]), 1)
                    run.assert_not_called()
                    self.assertEqual([p.name for p in Path(tmp).iterdir()], ['in.json'])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'ffmpeg/ffprobe not installed')
class PilotPathTest(unittest.TestCase):
    def test_json_to_single_use_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, wav, out, receipt = root / 'in.json', root / 'tone.wav', root / 'out', root / 'decision.json'
            source.write_text(json.dumps(short_pilot()), encoding='utf-8')
            write_tone(wav, 15, rate=8000)
            manifest = render.render(json.loads(source.read_text(encoding='utf-8')), out, narration=wav,
                                     narration_license='Synthetic test tone')

            self.assertEqual(parse_srt((out / 'captions.srt').read_text(encoding='utf-8')),
                             [(0, 7000, 'First synthetic line.'), (7000, 15000, 'Second synthetic line.')])
            render.validate_probe(render.probe(shutil.which('ffprobe'), out / 'video.mp4'), 15, True)
            video = (out / 'video.mp4').read_bytes()
            digest = hashlib.sha256(video).hexdigest()
            self.assertEqual(json.loads((out / 'render.json').read_text(encoding='utf-8')), manifest)
            self.assertEqual(manifest['video_sha256'], digest)
            self.assertFalse(manifest['publication_ready'])

            api = FakeAPI()
            bot = Controller(api, OWNER, out, receipt)
            bot.handle(update(OWNER, '/preview'))
            self.assertEqual(api.events[-1][2], video)
            nonce = bot.pending[0]
            bot.handle(update(OWNER + 1, '/approve ' + nonce))
            self.assertFalse(receipt.exists())
            bot.handle(update(OWNER, '/approve ' + nonce))
            decision = json.loads(receipt.read_text(encoding='utf-8'))
            self.assertEqual((decision['decision'], decision['video_sha256'], decision['publication_ready']),
                             ('approved_draft', digest, False))
            bot.handle(update(OWNER, '/reject ' + nonce))
            self.assertEqual(json.loads(receipt.read_text(encoding='utf-8')), decision)

            bot.handle(update(OWNER, '/preview'))
            nonce = bot.pending[0]
            (out / 'video.mp4').write_bytes(video + b'changed')
            bot.handle(update(OWNER, '/reject ' + nonce))
            self.assertEqual(json.loads(receipt.read_text(encoding='utf-8')), decision)


if __name__ == '__main__':
    unittest.main()
