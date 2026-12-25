import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import facts

URL = 'https://example.org/flywheel'
TEXT = 'A flywheel stores energy in a spinning mass. Round-trip efficiency is about 85 percent, and the plant has 1,200 rotors.'


def script(sentence, *evidence, **shot):
    return {'scenes': [{'id': 'a', 'sentences': [sentence], 'shot': {'renderer': 'stage', 'spec': shot}}],
            'facts': [{'scene': 'a', 'sentence': 1, **e} for e in evidence]}


class NumbersTest(unittest.TestCase):
    def test_words_and_digits(self):
        for text, expected in (
                ('four hundred and twenty tonnes', [420]), ('thirty-four kilowatt hours', [34]), ('1,234.5 MW and 3 million', [1234.5, 3e6]),
                ('two point five million', [2.5e6]), ('In twenty twenty four', [2024]), ('nineteen fifty', [1950]), ('half the power', [.5]),
                ('one of these', []), ('one hundred and five thousand two hundred', [105200]), ('two, three', [2, 3]), ('up to 10^5 cycles', [1e5]), ('no figures', [])):
            with self.subTest(text):
                self.assertEqual(facts.numbers(text), expected)

    def test_calculation_is_arithmetic_only(self):
        self.assertAlmostEqual(facts.calculate('420000*9.81*2/1000000'), 8.2404)
        for bad in ('__import__("os")', '2**9999999', 'a+1', '1/0', '', '(1).real', '"a"*9'):
            with self.subTest(bad), self.assertRaises(ValueError):
                facts.calculate(bad)


class CheckTest(unittest.TestCase):
    def problems(self, *args, **shot):
        return facts.check(script(*args, **shot), {URL: TEXT})[1]

    def test_backed_number(self):
        quote = {'source': URL, 'quote': 'round-trip efficiency  is about 85 percent'}      # case and spacing do not matter
        self.assertEqual(self.problems('It returns eighty-five percent.', quote), [])
        self.assertIn('90', self.problems('It returns ninety percent.', quote)[0])
        self.assertEqual(self.problems('It has 1200 rotors.', {'source': URL, 'quote': 'the plant has 1,200 rotors'}), [])

    def test_rounding_needs_a_loose_word(self):
        calc = {'calc': '420000*9.81*2/1000000', 'note': 'own model'}
        self.assertEqual(self.problems('It delivers about eight megawatts.', calc), [])
        self.assertEqual(len(self.problems('It delivers eight megawatts.', calc)), 1)

    def test_number_without_evidence_and_invented_quote(self):
        self.assertEqual(len(self.problems('It has forty rotors.')), 1)
        self.assertIn('quote is not in', self.problems('It spins.', {'source': URL, 'quote': 'A flywheel stores water in a tank.'})[0])
        self.assertIn('not saved', self.problems('It spins.', {'source': 'https://example.org/x', 'quote': TEXT[:40]})[0])
        self.assertIn('needs a note', self.problems('It has 2.', {'calc': '1+1'})[0])
        self.assertIn('does not exist', facts.check({**script('It spins.'), 'facts': [{'scene': 'a', 'sentence': 2, 'calc': '1', 'note': 'x'}]}, {})[1][0])

    def test_figures_in_the_picture_need_evidence_too(self):
        quote = {'source': URL, 'quote': 'Round-trip efficiency is about 85 percent'}
        bars = [{'label': 'Flywheel', 'value': 85}, {'label': 'Other', 'value': 70}]
        found = self.problems('It is efficient.', quote, bars=bars)
        self.assertEqual(len(found), 1)
        self.assertIn('70', found[0])

    def test_half_may_rest_on_fifty_percent_only(self):
        for text, count in (('It loses 20% to 50% of its energy.', 0), ('It loses 50 joules of its energy.', 1)):
            quote = {'source': URL, 'quote': text}
            with self.subTest(text):
                self.assertEqual(len(facts.check(script('It loses up to half.', quote), {URL: text})[1]), count)

    def test_copied_sentence_is_refused(self):
        self.assertIn('own words', self.problems('Round-trip efficiency is about 85 percent, and the plant has many.', {'source': URL, 'quote': TEXT[45:]})[0])

    def test_sentence_without_evidence_is_shown(self):
        rows, problems = facts.check(script('Why does it spin?'), {})
        self.assertEqual(problems, [])
        self.assertIn('NAV PIERĀDĪJUMA', facts.report(rows, problems))


class SourceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_page_is_saved_once_as_text(self):
        calls = []

        def get(url):
            calls.append(url)
            return 'text/html', ('<html><script>var x = 1</script><nav>Menu</nav><p>Water &amp; energy<sup class="reference">[1]</sup>, 10<sup>5</sup> cycles.</p>' + f'<p>{TEXT}</p>' * 3).encode()
        facts.collect([URL], self.folder, get)
        facts.collect([URL], self.folder, get)
        self.assertEqual(calls, [URL])
        text = facts.load_sources(self.folder)[URL]
        self.assertIn('Water & energy, 10^5 cycles.', text)
        self.assertNotIn('var x', text)
        self.assertNotIn('Menu', text)

    def test_changed_source_is_refused(self):
        facts.save_source(self.folder, URL, TEXT * 3, 'test')
        name = json.loads((self.folder / 'index.json').read_text(encoding='utf-8'))[0]['file']
        (self.folder / name).write_text('Something else', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'was changed'):
            facts.load_sources(self.folder)

    def test_bad_pages_and_addresses(self):
        for kind, body in (('application/pdf', b'%PDF'), ('text/html', b'<p>Access denied</p>')):
            with self.subTest(kind), self.assertRaises(ValueError):
                facts.collect([URL], self.folder, lambda url: (kind, body))
        for url in ('http://example.org/', 'file:///etc/passwd', 'https://localhost', None, 'https://a.b/c d'):
            with self.subTest(url), self.assertRaises(ValueError):
                facts.collect([url], self.folder)

        def offline(url):
            raise OSError('no route')
        with self.assertRaisesRegex(ValueError, 'facts.py add'):
            facts.collect([URL], self.folder, offline)

    def test_redirect_to_plain_http_is_refused(self):
        with self.assertRaises(ValueError):
            facts._HttpsOnly().redirect_request(None, None, 302, '', {}, 'http://example.org/')

    def test_busy_site_is_asked_again_after_its_own_delay(self):
        page = mock.MagicMock()
        page.__enter__.return_value.read.return_value = b'text'
        page.__enter__.return_value.headers.get_content_type.return_value = 'text/plain'
        busy = HTTPError(URL, 429, 'Too Many Requests', {'Retry-After': '8'}, None)
        with mock.patch.object(facts, 'build_opener') as opener, mock.patch.object(facts.time, 'sleep') as sleep:
            opener.return_value.open.side_effect = [busy, page]
            self.assertEqual(facts.http_get(URL), ('text/plain', b'text'))
            sleep.assert_called_once_with(9)
            opener.return_value.open.side_effect = HTTPError(URL, 403, 'Forbidden', {}, None)
            with self.assertRaises(HTTPError):
                facts.http_get(URL)

    def test_suggestions(self):
        found = json.dumps({'query': {'search': [{'title': 'Flywheel energy storage'}]}}).encode()
        self.assertEqual(facts.suggest('flywheels', lambda url: ('application/json', found)), ['https://en.wikipedia.org/wiki/Flywheel_energy_storage'])
        with self.assertRaises(ValueError):
            facts.suggest('x', lambda url: ('application/json', b'{"query":{"search":[]}}'))


if __name__ == '__main__':
    unittest.main()
