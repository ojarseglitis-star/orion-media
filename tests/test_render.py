import copy
import json
import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import render
from orion_font import GLYPHS, normalise_text, wrap

ROOT = Path(__file__).resolve().parents[1]
HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


def load_pilot():
    return json.loads((ROOT / 'content/pilot.json').read_text(encoding='utf-8'))


def write_tone(path, seconds, rate=48000, channels=1, width=2):
    """Synthetic test tone (generated here, not narration content)."""
    frames = int(seconds * rate)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(b''.join(struct.pack('<h', int(3000 * math.sin(2 * math.pi * 440 * i / rate))) * channels
                               for i in range(frames)))


def good_probe(duration='43.000000', audio=False):
    streams = [{'codec_type': 'video', 'codec_name': 'h264', 'width': 1080, 'height': 1920,
                'pix_fmt': 'yuv420p', 'avg_frame_rate': '30/1'}]
    if audio:
        streams.append({'codec_type': 'audio', 'codec_name': 'aac'})
    return {'streams': streams, 'format': {'duration': duration}}


class FontTest(unittest.TestCase):
    def test_glyphs_are_5x7(self):
        for ch, rows in GLYPHS.items():
            self.assertEqual(len(rows), 7, ch)
            self.assertTrue(all(len(r) == 5 for r in rows), ch)

    def test_pilot_text_supported(self):
        data = load_pilot()
        for scene in data['scenes']:
            normalise_text(scene['voice'])

    def test_unsupported_character_fails_closed(self):
        with self.assertRaises(ValueError):
            normalise_text('Energy ⚡')

    def test_wrap_rejects_unbreakable_word(self):
        with self.assertRaises(ValueError):
            wrap('x' * 200, 7, 960)


class InputValidationTest(unittest.TestCase):
    def setUp(self):
        self.data = load_pilot()

    def test_pilot_is_43_seconds(self):
        _, total = render.validate_render_input(self.data)
        self.assertEqual(total, 43)

    def test_unknown_diagram(self):
        self.data['scenes'][0]['diagram'] = '../../etc/passwd'
        with self.assertRaises(ValueError):
            render.validate_render_input(self.data)

    def test_non_string_diagram(self):
        self.data['scenes'][0]['diagram'] = ['intro']
        with self.assertRaises(ValueError):
            render.validate_render_input(self.data)

    def test_float_seconds_rejected(self):
        self.data['scenes'][0]['seconds'] = 5.5
        with self.assertRaises(ValueError):
            render.validate_render_input(self.data)

    def test_caption_too_long(self):
        self.data['scenes'][0]['voice'] = 'word ' * 400
        with self.assertRaises(ValueError):
            render.validate_render_input(self.data)

    def test_unsupported_caption_char(self):
        self.data['scenes'][1]['voice'] = 'Ūdens un gravitācija'
        with self.assertRaises(ValueError):
            render.validate_render_input(self.data)

    def test_not_an_object(self):
        with self.assertRaises(ValueError):
            render.validate_render_input([])

    def test_http_source_rejected(self):
        self.data['sources'] = ['http://example.com']
        with self.assertRaises(ValueError):
            render.validate_render_input(self.data)

    def test_frames_are_correct_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            stills = render.render_frames(self.data, tmp, silent=True)
            self.assertEqual([s for _, s in stills], [5, 9, 8, 12, 9])
            header = b'P6\n1080 1920\n255\n'
            self.assertTrue(stills[0][0].read_bytes().startswith(header))
            self.assertEqual(stills[0][0].stat().st_size, len(header) + 1080 * 1920 * 3)

    def test_frames_deterministic(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            sa = render.render_frames(self.data, a, True)
            sb = render.render_frames(self.data, b, True)
            for (pa, _), (pb, _) in zip(sa, sb):
                self.assertEqual(pa.read_bytes(), pb.read_bytes())

    def test_silent_and_narrated_frames_differ(self):
        scene = self.data['scenes'][0]
        silent = render.draw_scene(self.data, 0, scene, 5, True).ppm()
        narrated = render.draw_scene(self.data, 0, scene, 5, False).ppm()
        self.assertNotEqual(silent, narrated)


class NarrationTest(unittest.TestCase):
    def test_valid_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            write_tone(p, 2)
            info = render.inspect_narration(p, 43)
            self.assertAlmostEqual(info['duration_seconds'], 2, places=2)
            self.assertEqual(len(info['sha256']), 64)

    def test_missing_wav(self):
        with self.assertRaises(render.RenderError):
            render.inspect_narration('/nonexistent/n.wav', 43)

    def test_not_a_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            p.write_bytes(b'ID3 not really audio')
            with self.assertRaises(render.RenderError):
                render.inspect_narration(p, 43)

    def test_too_long_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            write_tone(p, 5, rate=8000)
            with self.assertRaises(render.RenderError):
                render.inspect_narration(p, 3)

    def test_truncated_wav_rejected(self):
        # Codex review PR #4: header declares more frames than the file holds.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            write_tone(p, 3, rate=8000)
            p.write_bytes(p.read_bytes()[:44 + 8000 * 2])
            with self.assertRaises(render.RenderError) as ctx:
                render.inspect_narration(p, 43)
            self.assertIn('truncated', str(ctx.exception))

    def test_any_overrun_rejected(self):
        # Codex review PR #4: even 0.25 s over the video would be cut by atrim.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            write_tone(p, 3.25, rate=8000)
            with self.assertRaises(render.RenderError):
                render.inspect_narration(p, 3)

    def test_exact_length_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            write_tone(p, 3, rate=8000)
            self.assertEqual(render.inspect_narration(p, 3)['duration_seconds'], 3)

    def test_8bit_wav_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            with wave.open(str(p), 'wb') as w:
                w.setnchannels(1); w.setsampwidth(1); w.setframerate(8000)
                w.writeframes(b'\x80' * 8000)
            with self.assertRaises(render.RenderError):
                render.inspect_narration(p, 43)

    def test_narration_requires_license(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'n.wav'
            write_tone(p, 1)
            with self.assertRaises(render.RenderError):
                render.render(load_pilot(), Path(tmp) / 'out', narration=p, narration_license='  ')

    def test_license_without_narration(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(render.RenderError):
                render.render(load_pilot(), tmp, narration_license='CC-BY')


class ToolTest(unittest.TestCase):
    def test_missing_on_path(self):
        with mock.patch('render.shutil.which', return_value=None):
            with self.assertRaises(render.RenderError) as ctx:
                render.find_tool('ffmpeg')
            self.assertIn('WINDOWS_FFMPEG', str(ctx.exception))

    def test_missing_explicit_path(self):
        with self.assertRaises(render.RenderError):
            render.find_tool('ffmpeg', '/nonexistent/ffmpeg.exe')

    def test_render_fails_before_writing_when_tools_missing(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch('render.shutil.which', return_value=None):
            out = Path(tmp) / 'out'
            with self.assertRaises(render.RenderError):
                render.render(load_pilot(), out)
            self.assertFalse(out.exists())

    def test_command_is_argument_list_without_shell(self):
        stills = [(Path('/tmp/a b;rm -rf ~.ppm'), 5)]
        cmd = render.ffmpeg_command('ffmpeg', stills, 5, Path('/tmp/$(x).mp4'))
        self.assertIsInstance(cmd, list)
        self.assertIn(str(Path('/tmp/a b;rm -rf ~.ppm').resolve()), cmd)
        self.assertIn('-pattern_type', cmd)
        self.assertNotIn('-shortest', cmd)

    def test_missing_encoder(self):
        with mock.patch('render._run', return_value=' V....D mpeg4   MPEG-4\n'):
            with self.assertRaises(render.RenderError):
                render.check_encoders('ffmpeg', need_audio=False)

    def test_run_reports_failure(self):
        with self.assertRaises(render.RenderError):
            render._run(['/nonexistent/ffmpeg', '-version'])


class OutputValidationTest(unittest.TestCase):
    def test_good(self):
        self.assertEqual(render.validate_probe(good_probe(), 43, False), 43.0)
        render.validate_probe(good_probe(audio=True), 43, True)

    def test_wrong_dimensions(self):
        info = good_probe()
        info['streams'][0]['width'] = 1920
        info['streams'][0]['height'] = 1080
        with self.assertRaises(render.RenderError):
            render.validate_probe(info, 43, False)

    def test_wrong_duration(self):
        with self.assertRaises(render.RenderError):
            render.validate_probe(good_probe('42.5'), 43, False)

    def test_missing_duration(self):
        info = good_probe()
        info['format'] = {}
        with self.assertRaises(render.RenderError):
            render.validate_probe(info, 43, False)

    def test_audio_mismatch(self):
        with self.assertRaises(render.RenderError):
            render.validate_probe(good_probe(audio=True), 43, False)
        with self.assertRaises(render.RenderError):
            render.validate_probe(good_probe(), 43, True)

    def test_no_video(self):
        with self.assertRaises(render.RenderError):
            render.validate_probe({'streams': [], 'format': {'duration': '43'}}, 43, False)


@unittest.skipUnless(HAVE_FFMPEG, 'ffmpeg/ffprobe not installed')
class EndToEndTest(unittest.TestCase):
    """Real FFmpeg renders (about 15 s each)."""

    def test_silent_preview_is_deterministic_and_valid(self):
        data = load_pilot()
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            ma = render.render(data, a)
            mb = render.render(copy.deepcopy(data), b)
            self.assertEqual(ma['video_sha256'], mb['video_sha256'])
            self.assertEqual(ma['status'], 'silent_preview')
            self.assertFalse(ma['publication_ready'])
            self.assertFalse(ma['has_audio'])
            info = render.probe(shutil.which('ffprobe'), Path(a) / 'video.mp4')
            render.validate_probe(info, 43, False)
            self.assertEqual({p.name for p in Path(a).iterdir()},
                             {'script.txt', 'captions.srt', 'storyboard.md', 'metadata.json',
                              'render.json', 'video.mp4'})

    def test_narrated_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / 'narration.wav'
            write_tone(wav, 3)
            out = Path(tmp) / 'out'
            m = render.render(load_pilot(), out, narration=wav, narration_license='Test tone generated by test suite')
            self.assertEqual(m['status'], 'narrated_draft')
            self.assertFalse(m['publication_ready'])
            self.assertEqual(m['narration']['license'], 'Test tone generated by test suite')
            self.assertAlmostEqual(m['duration_seconds'], 43, delta=render.DURATION_TOLERANCE)

    def test_ffmpeg_failure_leaves_no_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            with mock.patch('render.ffmpeg_command', return_value=[shutil.which('ffmpeg'), '-invalid-flag']):
                with self.assertRaises(render.RenderError):
                    render.render(load_pilot(), out)
            self.assertFalse(out.exists())
            self.assertEqual(list(Path(tmp).iterdir()), [])  # staging folder cleaned up

    def test_failed_rerender_keeps_previous_package_intact(self):
        # Codex review PR #4: a failed render must not mix new captions with an old video.
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            render.render(load_pilot(), out)
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            changed = load_pilot()
            changed['scenes'][0]['voice'] = 'A different first line.'
            with mock.patch('render.validate_probe', side_effect=render.RenderError('simulated')):
                with self.assertRaises(render.RenderError):
                    render.render(changed, out)
            self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, before)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['out'])

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'bad.json'
            bad.write_text('{"title": 1}', encoding='utf-8')
            self.assertEqual(render.main([str(bad), str(Path(tmp) / 'o')]), 1)
            broken = Path(tmp) / 'broken.json'
            broken.write_text('{not json', encoding='utf-8')
            self.assertEqual(render.main([str(broken), str(Path(tmp) / 'o')]), 1)


if __name__ == '__main__':
    unittest.main()
