"""The production cycle with stand-ins for voice, sound and 3D; assembly and quality checks are real."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cycle
import facts
import film
import quality
import sound
from test_facts import TEXT, URL
from test_render import write_tone

HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
ROOT = Path(cycle.__file__).parent


def script():
    def scene(name, *sentences):
        return {'id': name, 'sentences': list(sentences), 'visual': 'A wheel', 'shot': {'renderer': 'stage', 'spec': {'props': ['flywheel']}}}
    return {'title': 'Flywheels', 'description': 'Draft', 'sources': [URL], 'voice': {'style': 'F1'},
            'scenes': [scene('one', 'Why does it spin?'), scene('two', 'It returns about eighty-five percent.')],
            'facts': [{'scene': 'two', 'sentence': 1, 'source': URL, 'quote': 'Round-trip efficiency is about 85 percent'}]}


class CycleTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name)
        self.said, self.rendered = [], []
        self.put('brief.json', {'topic': 'Flywheels'})
        self.put('script.json', script())
        facts.save_source(self.project / 'work/sources', URL, TEXT * 3, 'test')
        self.voice = self.patch(cycle.narrate, 'main', self.fake_voice)
        self.sound = self.patch(cycle.sound, 'main', lambda cues, voice, out: (Path(out).mkdir(exist_ok=True), shutil.copy(voice, Path(out) / 'mix.wav')))

    def patch(self, target, name, stand_in):
        patcher = mock.patch.object(target, name, side_effect=stand_in)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def put(self, name, value):
        cycle.write_json(self.project / name, value)

    def fake_voice(self, source, out):
        Path(out).mkdir(parents=True, exist_ok=True)
        scenes, start = [], 0
        for scene in cycle.read_json(source)['scenes']:
            scenes.append({'id': scene['id'], 'start': start, 'seconds': 3, 'visual': scene['visual'],
                           'sentences': [{'text': t, 'start': start + .5, 'end': start + 2} for t in scene['sentences']]})
            start += 3
        write_tone(Path(out) / 'narration.wav', start)
        cycle.write_json(Path(out) / 'timings.json', {'total_seconds': start, 'scenes': scenes})

    def cycle(self, mode='preview', **options):
        return cycle.Cycle(self.project, mode, say=self.said.append, **options)

    def fake_renderer(self, code=0):
        """Stands in for make_clip.py only; every other program really runs."""
        real = subprocess.run

        def run(command, **options):
            if 'make_clip.py' not in str(command[1]):
                return real(command, **options)
            name, out = command[command.index('--scene') + 1], Path(command[command.index('--out') + 1])
            self.rendered.append(name)
            if code:
                return subprocess.CompletedProcess(command, code)
            spec = cycle.read_json(command[command.index('--spec') + 1])
            out.mkdir(parents=True, exist_ok=True)
            real(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=s=960x540:r=30:d={spec["seconds"]}', '-pix_fmt', 'yuv420p',
                  str(out / f'{name}.mp4')], check=True)
            cycle.write_json(out / f'{name}.json', {'clip': {'file': f'{name}.mp4', 'sha256': cycle.r.sha256(out / f'{name}.mp4'),
                                                             'license': 'Own work', 'source': 'Test', 'assets': []}})
            return subprocess.CompletedProcess(command, 0)
        return mock.patch.object(cycle.subprocess, 'run', run)

    @unittest.skipUnless(HAVE_FFMPEG, 'FFmpeg required')
    def test_topic_to_film_and_repeat(self):
        loud = mock.patch.object(quality, 'LOUDNESS', (-80, 0))     # the stand-in voice is a test tone
        with self.fake_renderer(), loud, mock.patch.object(quality, 'MAX_PEAK', 1):
            self.cycle().run()
            out = self.project / 'export/preview'
            self.assertEqual({p.name for p in out.iterdir()}, {'flywheels.mp4', 'flywheels.srt', 'render.json', 'fakti.md', 'quality.json', 'kadri.jpg', 'LICENCES.md'})
            manifest = cycle.read_json(out / 'render.json')
            self.assertEqual((manifest['duration_seconds'], manifest['publication_ready'], manifest['voice']),
                             (6, False, {'ai_generated': True, 'notice_in_scene': 2}))
            self.assertIn('Own work', (out / 'LICENCES.md').read_text(encoding='utf-8'))
            with mock.patch.object(film, 'produce', side_effect=AssertionError('assembled twice')):
                self.cycle().run()
            self.assertEqual((self.voice.call_count, self.sound.call_count), (1, 1))
            changed = script()
            changed['scenes'][0]['sentences'] = ['Why does it turn?']
            self.put('script.json', changed)
            self.cycle().run()
            self.assertEqual(self.voice.call_count, 2)

    def test_fact_problem_stops_before_the_voice(self):
        bad = script()
        bad['scenes'][1]['sentences'] = ['It returns ninety-nine percent.']
        self.put('script.json', bad)
        with self.assertRaisesRegex(cycle.CycleError, '99'):
            self.cycle().run()
        self.assertIn('99', (self.project / 'work/facts.md').read_text(encoding='utf-8'))
        self.voice.assert_not_called()

    def test_long_render_needs_the_owner(self):
        with self.fake_renderer(code=3):
            with self.assertRaisesRegex(cycle.CycleError, 'approve'):
                self.cycle('production').run()
            self.assertEqual(self.rendered, [])
            with self.assertRaisesRegex(cycle.CycleError, 'person at a terminal'):
                self.cycle().approve(ask=lambda q: 'Flywheels', interactive=False)
            with self.assertRaisesRegex(cycle.CycleError, 'Not approved'):
                self.cycle().approve(ask=lambda q: 'yes', interactive=True)
            self.cycle().approve(ask=lambda q: 'Flywheels', interactive=True)
            with self.assertRaisesRegex(cycle.CycleError, 'stopped with code 3'):
                self.cycle('production').run()
            self.assertEqual(self.rendered, ['one'])
            changed = script()
            changed['scenes'][0]['shot']['spec']['look'] = 'night'
            self.put('script.json', changed)
            with self.assertRaisesRegex(cycle.CycleError, 'approve'):      # approval is for one exact script
                self.cycle('production').run()

    def test_every_scene_is_checked_before_the_first_render(self):
        for shot in ({'renderer': 'missing'}, {'renderer': 'stage', 'spec': {'props': ['ufo']}}):
            bad = script()
            bad['scenes'][1]['shot'] = shot
            self.put('script.json', bad)
            with self.subTest(shot), self.fake_renderer(), self.assertRaises(ValueError):
                self.cycle().run()
        self.assertEqual(self.rendered, [])

    def test_fixed_length_scene_must_match_the_voice(self):
        program = self.project / 'make_clip.py'
        program.write_text('print(\'[{"id": "hook", "seconds": 8.0}]\')', encoding='utf-8')
        cycle.Cycle.check_length(program, 'hook', 8)
        for name, seconds in (('hook', 9), ('other', 8)):
            with self.subTest(name), self.assertRaises(cycle.CycleError):
                cycle.Cycle.check_length(program, name, seconds)

    def test_model_writes_the_script(self):
        (self.project / 'script.json').unlink()
        with self.assertRaisesRegex(cycle.CycleError, 'local model'):
            self.cycle().run('script')
        self.put('brief.json', {'topic': 'Flywheels', 'sources': [URL], 'model': {'tag': 'x:local', 'digest': 'a' * 64, 'license': 'Apache-2.0'}})
        proposal = script()
        with mock.patch.object(cycle.local_ai, 'draft_scenes', return_value=(proposal, [])):
            self.cycle().run('facts')
        made = cycle.read_json(self.project / 'work/script.json')
        self.assertIn(cycle.AI_NOTICE, made['scenes'][-1]['shot']['spec']['end_card'])
        cycle.load_stage_spec().validate(made['scenes'][-1]['shot']['spec'])

    def test_bad_brief_and_script(self):
        for brief in ({}, {'topic': 'x', 'sources': ['http://a.example']}, {'topic': 'x', 'seconds': 200}, {'topic': 'x', 'extra': 1},
                      {'topic': 'x', 'profile': 'landscape_1080p24'}):
            with self.subTest(brief), self.assertRaises(ValueError):
                cycle.check_brief(brief)
        for change in ({'id': '../x'}, {'id': 'one'}, {'sentences': []}, {'shot': {'renderer': '../x'}}, {'visual': ''}):
            bad = script()
            bad['scenes'][1].update(change)
            with self.subTest(change), self.assertRaises(ValueError):
                cycle.check_script(bad)

    def test_gravity_project_is_complete(self):
        folder = ROOT / 'content/gravity'
        cycle.check_brief(cycle.read_json(folder / 'brief.json'))
        data, cues = cycle.read_json(folder / 'script.json'), cycle.read_json(folder / 'cues.json')
        cycle.check_script(data)
        self.assertEqual(list(cues['scene_starts']), [s['id'] for s in data['scenes']])
        quotes = {f['source']: f['quote'] for f in data['facts'] if 'quote' in f}
        self.assertEqual(facts.check(data, quotes)[1], [])


class SoundPlanTest(unittest.TestCase):
    TIMINGS = {'total_seconds': 20, 'scenes': [{'id': 'a', 'start': 0, 'seconds': 8}, {'id': 'b', 'start': 8, 'seconds': 12}]}

    def test_plan_follows_the_scenes(self):
        cues = sound.plan_cues(self.TIMINGS, {'b': 'water'})
        self.assertEqual((cues['wind'], cues['water']), ([[0, 8, 1.0]], [[8, 20, 1.0]]))
        self.assertEqual([at for at, _ in cues['booms']], [8])
        times = [c['at'] for c in cues['chords']]
        self.assertEqual((times[0], times), (0, sorted(times)))
        sound.check_cues(cues, self.TIMINGS)
        with self.assertRaises(ValueError):
            sound.plan_cues(self.TIMINGS, {'b': 'dragons'})

    def test_cues_of_another_film_are_refused(self):
        for cues in ({'total_seconds': 62}, {'total_seconds': 20, 'scene_starts': {'a': 0, 'b': 9}}):
            with self.subTest(cues), self.assertRaises(ValueError):
                sound.check_cues(cues, self.TIMINGS)


class QualityTest(unittest.TestCase):
    MANIFEST = {'fps': 30, 'fade_out': 30, 'publication_ready': False, 'voice': {'ai_generated': True},
                'scenes': [{'seconds': 5, 'source': 'x', 'license': 'y'}, {'seconds': 5, 'source': 'x', 'license': 'y', 'transition': {'type': 'fade', 'frames': 24}}]}
    GOOD = {'decodes': True, 'black': [[0, .5], [4.7, 5.2], [9.5, 10]], 'frozen_at': [], 'loudness_lufs': -14.0, 'peak_dbfs': -1.5}
    CUES = [(0, 2, 'It spins fast.'), (5, 7, 'It stores twenty units.')]

    def failed(self, heard=None, cues=None, **changes):
        return [name for name, ok, _ in quality.judge(self.MANIFEST, {**self.GOOD, **changes}, cues or self.CUES, heard) if not ok]

    def test_verdicts(self):
        self.assertEqual(self.failed('it spins fast it stores 20 units'), [])
        for changes in ({'black': [[2, 3]]}, {'frozen_at': [3.0]}, {'loudness_lufs': -25.0}, {'peak_dbfs': 0.0}, {'decodes': False},
                        {'cues': [(0, 6, 'a'), (5, 7, 'b')]}, {'cues': [(0, 11, 'a')]}, {'heard': 'something else entirely here'}):
            with self.subTest(changes):
                self.assertEqual(len(self.failed(**changes)), 1)

    def test_srt_times(self):
        self.assertEqual(quality.srt_cues('1\n00:00:01,500 --> 00:01:02,000\nHello\nthere\n\n2\n01:00:00,000 --> 01:00:01,000\nx\n'),
                         [(1.5, 62.0, 'Hello there'), (3600.0, 3601.0, 'x')])


if __name__ == '__main__':
    unittest.main()
