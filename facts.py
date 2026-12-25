"""Collect sources as local text and check that a script's numbers are backed by them.

A quote must stand word for word in the saved source text, and every number in a sentence must come from a
quote or a written calculation for that sentence. This does not prove that a quote is understood correctly:
the owner reads facts.md, which puts each sentence next to its evidence.
"""
import argparse
import ast
import datetime
import hashlib
import json
import operator
import re
import sys
import time
import unicodedata
from http.client import HTTPException
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote as url_quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BYTES = 5_000_000
MIN_TEXT = 200          # characters; less is an error page or a page built by JavaScript
WIKIPEDIA = 'https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=3&srsearch='


# sources -----------------------------------------------------------------------------------

class _HttpsOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_url(url):
    if not isinstance(url, str) or not re.fullmatch(r'https://[^\s/]+\.[^\s]{1,1000}', url):
        raise ValueError(f'Source must be an https:// address: {url!r}')


def http_get(url):
    """Returns (content type, bytes)."""
    check_url(url)
    request = Request(url, headers={'User-Agent': 'source-snapshot/1.0'})
    for attempt in range(5):
        try:
            with build_opener(_HttpsOnly()).open(request, timeout=60) as response:
                body = response.read(MAX_BYTES + 1)
                kind = response.headers.get_content_type()
            break
        except HTTPError as exc:    # a busy site says how long to wait
            wait = exc.headers.get('Retry-After', '')
            if exc.code not in (429, 503) or attempt == 4 or not wait.isdigit() or int(wait) > 60:
                raise
            time.sleep(int(wait) + 1)
    if len(body) > MAX_BYTES:
        raise ValueError(f'Source is larger than {MAX_BYTES} bytes: {url}')
    return kind, body


class _Text(HTMLParser):
    SKIP = {'script', 'style', 'nav', 'footer', 'header', 'noscript', 'svg', 'form', 'button'}
    BREAK = {'p', 'div', 'li', 'br', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'section', 'article', 'table', 'td', 'th'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skipped = [], []

    def handle_starttag(self, tag, attrs):
        if tag == 'sup' and 'reference' not in (dict(attrs).get('class') or ''):
            self.parts.append('^')      # 10^5 must not turn into 10 or 105
        elif tag in self.SKIP or tag == 'sup':
            self.skipped.append(tag)
        elif tag in self.BREAK:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in self.skipped:     # also closes skipped tags the page forgot to close inside it
            while self.skipped.pop() != tag:
                pass
        elif tag in self.BREAK:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skipped:
            self.parts.append(data)


def html_text(page):
    parser = _Text()
    parser.feed(page)
    lines = (re.sub(r'\s+', ' ', line).strip() for line in ''.join(parser.parts).split('\n'))
    return '\n'.join(line for line in lines if line)


def save_source(folder, url, text, how):
    check_url(url)
    text = text.strip() + '\n'
    if len(text) < MIN_TEXT:
        raise ValueError(f'Source has only {len(text)} characters of text: {url}')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(url.encode()).hexdigest()[:12] + '.txt'
    raw = text.encode('utf-8')
    (folder / name).write_bytes(raw)
    index = {row['url']: row for row in _index(folder)}
    index[url] = {'url': url, 'file': name, 'sha256': hashlib.sha256(raw).hexdigest(), 'how': how,
                  'saved': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}
    (folder / 'index.json').write_text(json.dumps(list(index.values()), indent=2, ensure_ascii=False) + '\n',
                                       encoding='utf-8')


def _index(folder):
    path = Path(folder) / 'index.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []


def load_sources(folder):
    """{url: text}; fails if a saved text was changed after it was saved."""
    texts = {}
    for row in _index(folder):
        raw = (Path(folder) / row['file']).read_bytes()
        if hashlib.sha256(raw).hexdigest() != row['sha256']:
            raise ValueError(f'Saved source was changed: {row["file"]} ({row["url"]})')
        texts[row['url']] = raw.decode('utf-8')
    return texts


def suggest(topic, get=http_get):
    """Up to three Wikipedia articles, for a brief without sources."""
    _, body = get(WIKIPEDIA + url_quote(topic))
    answer = json.loads(body)
    if 'query' not in answer:
        raise ValueError(f'Wikipedia search failed, try again later: {str(answer.get("error"))[:200]}')
    titles = [hit['title'] for hit in answer['query']['search']]
    if not titles:
        raise ValueError(f'No source found for {topic!r}; add sources to the brief')
    return ['https://en.wikipedia.org/wiki/' + url_quote(title.replace(' ', '_')) for title in titles]


def collect(urls, folder, get=http_get):
    """Save every source that is not saved yet."""
    have = load_sources(folder)
    for url in urls:
        if url in have:
            continue
        try:
            kind, body = get(url)
        except (OSError, HTTPException) as exc:
            raise ValueError(f'Cannot fetch {url}: {exc}. Save its text yourself: '
                             f'python facts.py add {folder} {url} text.txt') from exc
        if kind == 'text/html':
            text = html_text(body.decode('utf-8', 'replace'))
        elif kind == 'text/plain':
            text = body.decode('utf-8', 'replace')
        else:
            raise ValueError(f'{url} is {kind}, not a web page; save its text with facts.py add')
        save_source(folder, url, text, 'downloaded')


# numbers -----------------------------------------------------------------------------------

UNITS = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen '
                                    'fifteen sixteen seventeen eighteen nineteen'.split())}
TENS = {w: 10 * i for i, w in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(), 2)}
SCALES = {'thousand': 1e3, 'million': 1e6, 'billion': 1e9, 'trillion': 1e12}
FRACTIONS = {'half': 0.5, 'quarter': 0.25}
LOOSE = re.compile(r'\b(about|around|roughly|nearly|almost|over|more than|less than|up to|passed|some|approximately)\b', re.I)


def numbers(text):
    """Values named in English text, in digits or words. A lone 'one' and ordinals are not counted."""
    text = re.sub(r'(?<=\d),(?=\d{3}\b)', '', text.lower())
    text = re.sub(r'(?<![\d.])10\^(\d{1,2})\b', lambda m: '1' + '0' * int(m[1]), text)
    tokens = re.findall(r'\d+(?:\.\d+)?|[a-z]+', text)
    found, total, part, words = [], 0, None, []

    def close():
        nonlocal total, part, words
        if words and words != ['one']:
            found.append(total + (part or 0))
        total, part, words = 0, None, []

    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t[0].isdigit():
            close()
            value = float(t)
            if i + 1 < len(tokens) and tokens[i + 1] in SCALES:
                i += 1
                value *= SCALES[tokens[i]]
            found.append(value)
        elif t in UNITS or t in TENS:
            value = UNITS.get(t, TENS.get(t))
            # "two three" are separate numbers; "twenty five" and "hundred five" are one.
            joins = part is None or part % 100 == 0 or (part % 10 == 0 and part % 100 >= 20 and 0 < value < 10)
            if not joins and 10 <= part <= 21 and value >= 10:      # a year: nineteen fifty, twenty twenty four
                part *= 100
            elif not joins:
                close()
            part = (part or 0) + value
            words.append(t)
        elif t == 'hundred' and words:
            part = (part or 1) * 100
            words.append(t)
        elif t in SCALES and words:
            total += (part or 1) * SCALES[t]
            part = None
            words.append(t)
        elif t == 'point' and words and i + 1 < len(tokens) and tokens[i + 1] in UNITS:
            digits = ''
            while i + 1 < len(tokens) and UNITS.get(tokens[i + 1], 10) < 10:
                i += 1
                digits += str(UNITS[tokens[i]])
            part = (part or 0) + float('0.' + digits)
            words.append('point')
        elif t == 'and' and words and words[-1] in ('hundred', *SCALES):
            pass
        else:
            close()
            if t in FRACTIONS:
                found.append(FRACTIONS[t])
        i += 1
    close()
    return found


def _shares(text):
    """Percentages as fractions, so that "half" may rest on "50%"."""
    return [float(p) / 100 for p in re.findall(r'(\d+(?:\.\d+)?)\s*(?:%|percent\b)', text.lower())]


def calculate(expression):
    """Plain arithmetic only."""
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.USub: operator.neg}

    def value(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](value(node.left), value(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
            return ops[type(node.op)](value(node.operand))
        raise ValueError(f'Only + - * / and numbers are allowed: {expression!r}')
    try:
        return value(ast.parse(expression, mode='eval').body)
    except (SyntaxError, TypeError, ZeroDivisionError, RecursionError) as exc:
        raise ValueError(f'Bad calculation {expression!r}') from exc


# check -------------------------------------------------------------------------------------

def _plain(text):
    text = unicodedata.normalize('NFKC', text).translate(str.maketrans('‘’“”–—‑', '\'\'""---'))
    return re.sub(r'\s+', ' ', text).strip().lower()


def _copied(sentence, texts, run=10):
    """True if ten words in a row stand in a source."""
    words = _plain(sentence).split()
    return any(' '.join(words[i:i + run]) in text for i in range(len(words) - run + 1) for text in texts.values())


def check(script, sources):
    """Returns (rows, problems). Problems stop the film; rows without evidence are shown to the owner."""
    texts = {url: _plain(text) for url, text in sources.items()}
    evidence, problems = {}, []
    scenes = {scene['id']: scene for scene in script['scenes']}
    for fact in script.get('facts', []):
        where = (fact.get('scene'), fact.get('sentence'))
        name = f'{where[0]}/{where[1]}'
        if where[0] not in scenes or type(where[1]) is not int or not 1 <= where[1] <= len(scenes[where[0]]['sentences']):
            problems.append(f'{name}: evidence for a sentence that does not exist')
            continue
        try:
            if 'calc' in fact:
                note = fact.get('note')
                if not isinstance(note, str) or not note.strip():
                    raise ValueError('a calculation needs a note that says where its inputs come from')
                result = calculate(fact['calc'])
                row = {'values': [result], 'text': f'{fact["calc"]} = {result:g}', 'source': note}
            else:
                quote, url = fact.get('quote'), fact.get('source')
                if not isinstance(quote, str) or len(_plain(quote)) < 15:
                    raise ValueError('quote is missing or too short')
                if url not in texts:
                    raise ValueError(f'source is not saved: {url}')
                if _plain(quote) not in texts[url]:
                    raise ValueError(f'quote is not in {url}: "{quote}"')
                row = {'values': numbers(quote) + _shares(quote), 'text': quote, 'source': url}
        except ValueError as exc:
            problems.append(f'{name}: {exc}')
            continue
        evidence.setdefault(where, []).append(row)
    rows = []
    for scene in script['scenes']:
        shown = scene.get('shot', {}).get('spec', {})
        known = [v for (name, _), found in evidence.items() if name == scene['id'] for row in found for v in row['values']]
        for value in [bar['value'] for bar in shown.get('bars', [])] + numbers(shown.get('title', '')):
            if not any(abs(value - k) <= 0.005 * abs(k) for k in known):
                problems.append(f'{scene["id"]}: no evidence for {value:g} shown in the picture')
        for n, sentence in enumerate(scene['sentences'], 1):
            found = evidence.get((scene['id'], n), [])
            known = [v for row in found for v in row['values']]
            slack = 0.05 if LOOSE.search(sentence) else 0.005
            for value in numbers(sentence):
                if not any(abs(value - k) <= slack * abs(k) for k in known):
                    problems.append(f'{scene["id"]}/{n}: no evidence for {value:g} in "{sentence}"')
            if _copied(sentence, texts):
                problems.append(f'{scene["id"]}/{n}: copied from the source, say it in own words: "{sentence}"')
            rows.append({'scene': scene['id'], 'number': n, 'sentence': sentence,
                         'evidence': [{'text': row['text'], 'source': row['source']} for row in found]})
    return rows, problems


def report(rows, problems):
    """Markdown in Latvian for the owner."""
    bare = sum(not row['evidence'] for row in rows)
    lines = ['# Faktu pārbaude', '',
             f'Teikumi: {len(rows)}. Bez pierādījuma: {bare}. Kļūdas: {len(problems)}.', '',
             'Programma pārbauda, vai citāts avotā ir vārds vārdā un vai skaitļi sakrīt. Vai citāts tiešām nozīmē to, '
             'ko saka teikums, jāizlasa cilvēkam.', '']
    if problems:
        lines += ['## Kļūdas', '', *(f'- {p}' for p in problems), '']
    lines += ['## Teikumi', '']
    for row in rows:
        lines.append(f'**{row["scene"]}/{row["number"]}** {row["sentence"]}')
        lines += [f'- "{e["text"]}" ({e["source"]})' for e in row['evidence']] or ['- NAV PIERĀDĪJUMA']
        lines.append('')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest='command', required=True)
    add = commands.add_parser('add', help='save the text of a source by hand')
    add.add_argument('folder', type=Path)
    add.add_argument('url')
    add.add_argument('text', type=Path, help='UTF-8 text file')
    args = parser.parse_args(argv)
    try:
        save_source(args.folder, args.url, args.text.read_text(encoding='utf-8'), 'added by hand')
    except (OSError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
