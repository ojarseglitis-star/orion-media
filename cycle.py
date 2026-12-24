"""From a topic to a checked draft film, in steps that continue where they stopped.

  python cycle.py run PROJECT_DIR [--mode preview|production|cinematic] [--until STEP]
  python cycle.py status PROJECT_DIR
  python cycle.py approve PROJECT_DIR        (the owner, at a terminal, after reading work/facts.md)

PROJECT_DIR holds brief.json, and script.json if the script is written by hand; everything made here goes to
PROJECT_DIR/work and PROJECT_DIR/export. Never publishes. Guide: docs/RAZOSANAS_CIKLS_LV.md
"""
import argparse
import datetime
import hashlib
import http.client
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import facts
import film
import local_ai
import narrate
import quality
import render as r
import sound

ROOT = Path(__file__).resolve().parent
STEPS = ('research', 'script', 'facts', 'voice', 'sound', 'scenes', 'film', 'quality', 'export')
TITLES = dict(zip(STEPS, ('Tēmas izpēte', 'Scenārijs', 'Faktu pārbaude', 'Balss', 'Skaņa', '3D ainas', 'Montāža', 'Kvalitātes pārbaude',
                          'Eksports')))
AI_NOTICE = 'Narration: AI-generated voice (Supertonic 3)'
PICTURE_NOTICE = 'Computer-generated images. Illustrative models, not real plants.'
VOICE_LICENSE = 'Supertonic 3 voice (BigScience Open RAIL-M, AI-generated, notice shown in the film); music and effects: own work'
WHOLE = {'landscape_1080p30'}       # voice timings and renderers work at 30 frames per second


class CycleError(ValueError):
    pass


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + '.part')
    part.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    part.replace(path)


def digest(*things):
    """Hash of files (by content) and plain values."""
    h = hashlib.sha256()
    for thing in things:
        if isinstance(thing, Path):
            h.update(r.sha256(thing).encode() if thing.is_file() else b'missing')
        else:
            h.update(json.dumps(thing, sort_keys=True).encode())
        h.update(b'\0')
    return h.hexdigest()


def load_stage_spec():
    """blender/stage/spec.py, without putting that folder on the import path."""
    source = importlib.util.spec_from_file_location('orion_stage_spec', ROOT / 'blender/stage/spec.py')
    module = importlib.util.module_from_spec(source)
    source.loader.exec_module(module)
    return module


def check_brief(brief):
    if not isinstance(brief, dict) or not isinstance(brief.get('topic'), str) or not 1 <= len(brief['topic'].strip()) <= 500:
        raise CycleError('brief.json needs a topic')
    known = {'topic', 'sources', 'seconds', 'look', 'model', 'profile', 'ambience'}
    if set(brief) - known:
        raise CycleError(f'Unknown brief keys: {sorted(set(brief) - known)}')
    sources = brief.get('sources', [])
    if not isinstance(sources, list) or len(sources) > 8:
        raise CycleError('sources must be a list of up to 8 addresses')
    for url in sources:
        facts.check_url(url)
    if type(brief.get('seconds', 45)) is not int or not 20 <= brief.get('seconds', 45) <= 85:
        raise CycleError('seconds must be 20 to 85')
    if brief.get('profile', 'landscape_1080p30') not in WHOLE:
        raise CycleError(f'profile must be one of {sorted(WHOLE)}')


def check_script(script):
    if not isinstance(script, dict) or not isinstance(script.get('scenes'), list) or not script['scenes']:
        raise CycleError('script.json needs scenes')
    for key in ('title', 'description'):
        if not isinstance(script.get(key), str) or not script[key].strip():
            raise CycleError(f'script.json needs a {key}')
    seen = set()
    for scene in script['scenes']:
        name = scene.get('id') if isinstance(scene, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9_]{1,40}', name) or name in seen:
            raise CycleError(f'Scene id must be unique, in small letters, digits and _: {name!r}')
        seen.add(name)
        sentences = scene.get('sentences')
        if not isinstance(sentences, list) or not sentences or not all(isinstance(s, str) and s.strip() == s and s for s in sentences):
            raise CycleError(f'{name}: sentences must be a list of texts')
        if not isinstance(scene.get('visual'), str) or not scene['visual'].strip():
            raise CycleError(f'{name}: visual required')
        shot = scene.get('shot')
        if not isinstance(shot, dict) or not re.fullmatch(r'[a-z0-9_]{1,40}', str(shot.get('renderer'))):
            raise CycleError(f'{name}: shot.renderer required')
    if script.get('notice_scene', script['scenes'][-1]['id']) not in seen:
        raise CycleError('notice_scene must be the id of a scene')


class Cycle:
    def __init__(self, project, mode='preview', clips=None, whisper=None, say=print):
        self.project, self.mode, self.say = Path(project).resolve(), mode, say
        self.work, self.out = self.project / 'work', self.project / 'export'
        self.clips = Path(clips).resolve() if clips else None       # finished clips, used instead of rendering
        self.whisper = whisper
        self.brief = read_json(self.project / 'brief.json')
        check_brief(self.brief)
        self.state_file = self.work / 'state.json'
        self.state = read_json(self.state_file) if self.state_file.is_file() else {}
        own = self.project / 'script.json'
        self.script_file = own if own.is_file() else self.work / 'script.json'
        self.film_dir = self.work / f'film-{mode}'

    # bookkeeping ---------------------------------------------------------------------------

    def step(self, name, key, outputs, make):
        """Run make() unless its inputs and outputs are the same as when it last finished."""
        slot = f'{name}-{self.mode}' if name in ('film', 'quality') else name
        before = self.state.get(slot, {})
        if before.get('key') == key and all(p.is_file() for p in outputs) and before.get('outputs') == digest(*outputs):
            self.say(f'=  {TITLES[name]}: nav izmaiņu')
            return
        self.say(f'>  {TITLES[name]}')
        make()
        missing = [p.name for p in outputs if not p.is_file()]
        if missing:
            raise CycleError(f'{TITLES[name]}: missing {missing}')
        self.state[slot] = {'key': key, 'outputs': digest(*outputs),
                            'finished': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}
        write_json(self.state_file, self.state)

    def run(self, until=STEPS[-1]):
        self.work.mkdir(parents=True, exist_ok=True)
        for name in STEPS[:STEPS.index(until) + 1]:
            if name == 'scenes' and self.mode != 'preview' and not self.clips:
                self.require_approval()
            getattr(self, 'do_' + name)()

    def script(self):
        script = read_json(self.script_file)
        check_script(script)
        return script

    def timings(self):
        return read_json(self.work / 'voice/timings.json')

    # approval ------------------------------------------------------------------------------

    def require_approval(self):
        path = self.project / 'approval.json'
        if not path.is_file() or read_json(path).get('script_sha256') != digest(self.script()):
            raise CycleError(f'{self.mode} takes hours, so the owner approves the script first. Read {self.work / "facts.md"}, '
                             f'then run: python cycle.py approve "{self.project}"')

    def approve(self, ask=input, interactive=None):
        """Only a person at a terminal can approve, by typing the title."""
        if not (sys.stdin.isatty() if interactive is None else interactive):
            raise CycleError('Approval needs a person at a terminal')
        script = self.script()
        rows, problems = facts.check(script, facts.load_sources(self.work / 'sources'))
        self.say(facts.report(rows, problems))
        if problems:
            raise CycleError('Fix the fact problems first')
        if ask(f'Ja teksts un pierādījumi der, ieraksti nosaukumu "{script["title"]}": ').strip() != script['title']:
            raise CycleError('Not approved')
        write_json(self.project / 'approval.json', {'title': script['title'], 'script_sha256': digest(script),
                                                    'approved': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')})
        self.say('Apstiprināts.')

    # steps ---------------------------------------------------------------------------------

    def do_research(self):
        folder = self.work / 'sources'
        script = self.script() if self.script_file.is_file() else {}
        wanted = [*self.brief.get('sources', []), *script.get('sources', []),
                  *(f['source'] for f in script.get('facts', []) if isinstance(f, dict) and 'quote' in f and 'source' in f)]
        def make():
            urls = list(dict.fromkeys(wanted)) or list(facts.load_sources(folder)) or facts.suggest(self.brief['topic'])
            facts.collect(urls, folder)
        self.step('research', digest(self.brief['topic'], wanted), [folder / 'index.json'], make)

    def do_script(self):
        if self.script_file.parent == self.project:
            self.script()
            self.say(f'=  {TITLES["script"]}: izmanto script.json')
            return
        model = self.brief.get('model')
        if not isinstance(model, dict) or set(model) != {'tag', 'digest', 'license'}:
            raise CycleError('Write script.json, or name a local model in brief.json: {"tag", "digest", "license"}')
        index = self.work / 'sources/index.json'
        def make():
            stage, texts = load_stage_spec(), facts.load_sources(index.parent)
            brief = {'topic': self.brief['topic'], 'sources': list(texts)}
            script, problems = local_ai.draft_scenes(brief, model['tag'], model['digest'], model['license'], texts, stage.model_schema(),
                                                     self.brief.get('seconds', 45), lambda s: facts.check(s, texts)[1])
            script['sources'] = list(texts)
            stage.direct([scene['shot']['spec'] for scene in script['scenes']], self.brief.get('look', 'gold'))
            script['scenes'][-1]['shot']['spec']['end_card'] = [script['title'][:90], AI_NOTICE, PICTURE_NOTICE]
            script['voice'] = {'model': 'supertonic-3', 'style': 'F1', 'language': 'en', 'steps': 16, 'speed': 1.0, 'seed': 7}
            check_script(script)
            write_json(self.script_file, script)
            if problems:
                self.say(f'   Modelis neizlaboja {len(problems)} faktu kļūdas; sk. facts.md')
        self.step('script', digest(self.brief, index), [self.script_file], make)

    def do_facts(self):
        script, target = self.script(), self.work / 'facts.md'
        rows, problems = facts.check(script, facts.load_sources(self.work / 'sources'))
        target.write_text(facts.report(rows, problems), encoding='utf-8')
        if problems:
            raise CycleError(f'Fact check found {len(problems)} problems, see {target}:\n' + '\n'.join(problems))
        self.say(f'>  {TITLES["facts"]}: {sum(bool(row["evidence"]) for row in rows)} no {len(rows)} teikumiem ir pierādījums')

    def do_voice(self):
        folder, script = self.work / 'voice', self.script()
        spoken = {'voice': script.get('voice'), 'scenes': [{k: s[k] for k in ('id', 'sentences', 'visual')} for s in script['scenes']]}
        if not isinstance(spoken['voice'], dict):
            raise CycleError('script.json needs voice settings')
        def make():
            write_json(self.work / 'voice.json', spoken)
            narrate.main(self.work / 'voice.json', folder)
        self.step('voice', digest(spoken, ROOT / 'narrate.py'), [folder / 'narration.wav', folder / 'timings.json'], make)

    def do_sound(self):
        voice, folder, own = self.work / 'voice', self.work / 'sound', self.project / 'cues.json'
        timings = self.timings()
        cues = read_json(own) if own.is_file() else sound.plan_cues(timings, self.brief.get('ambience'))
        sound.check_cues(cues, timings)
        def make():
            write_json(self.work / 'cues.json', cues)
            sound.main(self.work / 'cues.json', voice / 'narration.wav', folder)
        self.step('sound', digest(cues, voice / 'narration.wav', ROOT / 'sound.py'), [folder / 'mix.wav'], make)

    def clip_dir(self):
        return self.clips or self.work / f'clips-{self.mode}'

    def do_scenes(self):
        if self.clips:
            self.say(f'=  {TITLES["scenes"]}: izmanto gatavus klipus no {self.clips}')
            return
        seconds = {scene['id']: scene['seconds'] for scene in self.timings()['scenes']}
        jobs = []
        for scene in self.script()['scenes']:       # check everything before the first long render
            name, shot = scene['id'], scene['shot']
            program = ROOT / 'blender' / shot['renderer'] / 'make_clip.py'
            if not program.is_file():
                raise CycleError(f'{name}: no renderer {shot["renderer"]}')
            command = [os.environ.get('ORION_BLENDER_PYTHON', sys.executable), str(program), '--scene', name, '--mode', self.mode,
                       '--out', str(self.clip_dir())]
            if 'spec' in shot:
                spec = self.work / 'shots' / f'{name}.json'
                write_json(spec, {'id': name, 'seconds': seconds[name], 'fps': narrate.FPS, 'spec': load_stage_spec().validate(shot['spec'])})
                command += ['--spec', str(spec)]
            else:
                self.check_length(program, name, seconds[name])
            jobs.append((name, command))
        for number, (name, command) in enumerate(jobs, 1):
            self.say(f'>  {TITLES["scenes"]}: {name} ({number} no {len(jobs)})')
            log = self.work / 'shots' / f'{name}-{self.mode}.log'
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open('w', encoding='utf-8') as file:
                code = subprocess.run(command, stdout=file, stderr=subprocess.STDOUT).returncode
            if code:
                raise CycleError(f'{name}: renderer stopped with code {code}, see {log}. Run the same command again to continue.')

    @staticmethod
    def check_length(program, name, seconds):
        """Hand-built scenes have a fixed length; ask before rendering."""
        listed = subprocess.run([sys.executable, str(program), '--list'], capture_output=True, text=True, encoding='utf-8')
        if listed.returncode:
            raise CycleError(f'{name}: renderer cannot list its scenes: {listed.stderr.strip()[-300:]}')
        rows = json.loads(listed.stdout)
        row = rows.get(name) if isinstance(rows, dict) else next((x for x in rows if name in (x.get('id'), x.get('scene'), x.get('name'))), None)
        if not row or row['seconds'] != seconds:
            raise CycleError(f'{name}: narration needs {seconds} s, renderer has {row and row["seconds"]}')

    def film_data(self):
        script, scenes = self.script(), []
        clips = self.clip_dir()
        for scene, timing in zip(script['scenes'], self.timings()['scenes']):
            record = read_json(clips / f'{scene["id"]}.json')
            made = {'seconds': timing['seconds'], 'voice': ' '.join(scene['sentences']), 'visual': scene['visual'],
                    'sentences': timing['sentences'], 'clip': record.get('clip') or self.old_clip(scene['id'], record)}
            if 'transition' in scene:
                made['transition'] = scene['transition']
            scenes.append(made)
        if not any('transition' in s for s in scenes):
            scenes[0]['transition'] = {'type': 'fade', 'frames': 18}
            if len(scenes) > 2:
                scenes[-1]['transition'] = {'type': 'fade', 'frames': 24}
        ids = [scene['id'] for scene in script['scenes']]
        return {'title': script['title'], 'description': script['description'],
                'sources': script.get('sources') or list(facts.load_sources(self.work / 'sources')),
                'profile': self.brief.get('profile', 'landscape_1080p30'), 'language': 'eng', 'fade_out': script.get('fade_out', 30),
                'voice': {'ai_generated': True, 'notice_in_scene': ids.index(script.get('notice_scene', ids[-1])) + 1}, 'scenes': scenes}

    @staticmethod
    def old_clip(name, record):
        """Records of the first gravity clips, made before renderers wrote a ready "clip" value."""
        return {'file': f'{name}.mp4', 'sha256': record['video']['sha256'], 'license': 'Own work', 'source': f'Own Blender scene "{name}"',
                'assets': [{'name': a.get('what') or a['file'], 'source': a['source'], 'license': a.get('licence') or a['license']}
                           for a in record['assets']]}

    def do_film(self):
        data, mix = self.film_data(), self.work / 'sound/mix.wav'
        def make():
            write_json(self.work / 'film.json', data)
            film.produce(data, self.clip_dir(), self.film_dir, self.mode, mix, VOICE_LICENSE)
        self.step('film', digest(data, mix, self.mode, ROOT / 'film.py'), [self.film_dir / 'video.mp4', self.film_dir / 'render.json'], make)

    def do_quality(self):
        report = self.work / f'quality-{self.mode}'
        def make():
            result = quality.inspect(self.film_dir, report, self.whisper)
            for check in result['checks']:
                self.say(f'   {"OK " if check["passed"] else "NAV"} {check["name"]} {check["detail"]}')
            if not result['passed']:
                raise CycleError(f'Quality check failed, see {report / "quality.json"}')
        self.step('quality', digest(self.film_dir / 'video.mp4', bool(self.whisper), ROOT / 'quality.py'),
                  [report / 'quality.json', report / 'kadri.jpg'], make)

    def do_export(self):
        """Copy the finished draft and everything needed to judge it into one folder."""
        name = re.sub(r'[^a-z0-9]+', '-', self.script()['title'].lower()).strip('-')[:60] or 'film'
        target, report = self.out / self.mode, self.work / f'quality-{self.mode}'
        def make():
            target.mkdir(parents=True, exist_ok=True)
            for source, to in ((self.film_dir / 'video.mp4', f'{name}.mp4'), (self.film_dir / 'captions.srt', f'{name}.srt'),
                               (self.film_dir / 'render.json', 'render.json'), (self.work / 'facts.md', 'fakti.md'),
                               (report / 'quality.json', 'quality.json'), (report / 'kadri.jpg', 'kadri.jpg')):
                shutil.copyfile(source, target / to)
            (target / 'LICENCES.md').write_text(self.licences(), encoding='utf-8')
        self.step('export', digest(self.mode, name, self.film_dir / 'video.mp4', report / 'quality.json', self.work / 'facts.md'),
                  [target / f'{name}.mp4', target / 'LICENCES.md'], make)
        self.say(f'Melnraksts gatavs, nav publicēts: {target / (name + ".mp4")}')

    def licences(self):
        manifest = read_json(self.film_dir / 'render.json')
        rows = {('Balss, mūzika un efekti', 'narrate.py, sound.py', VOICE_LICENSE)}
        for scene in manifest['scenes']:
            rows.add((scene['file'], scene['source'], scene['license']))
            rows |= {(a['name'], a['source'], a['license']) for a in scene['assets']}
        return '# Izmantotie materiāli un licences\n\nMelnraksts īpašnieka apskatei, nav publicēts.\n\n| Kas | Avots | Licence |\n|---|---|---|\n' + ''.join(
            '| ' + ' | '.join(cell.replace('|', '/') for cell in row) + ' |\n' for row in sorted(rows))

    def status(self):
        for name in STEPS:
            done = [v['finished'] for k, v in self.state.items() if k == name or k.startswith(name + '-')]
            self.say(f'{TITLES[name]}: {max(done) if done else "-"}')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('command', choices=('run', 'status', 'approve'))
    p.add_argument('project', type=Path)
    p.add_argument('--mode', choices=list(film.MODES), default='preview')
    p.add_argument('--until', choices=STEPS, default=STEPS[-1])
    p.add_argument('--clips', type=Path, help='folder with finished <scene>.mp4 and <scene>.json, instead of rendering')
    p.add_argument('--whisper', type=Path, help='local faster-whisper model folder, to check the speech')
    a = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):     # Windows consoles may not use UTF-8
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    try:
        cycle = Cycle(a.project, a.mode, a.clips, a.whisper, lambda text: print(text, flush=True))
        if a.command == 'run':
            cycle.run(a.until)
        else:
            getattr(cycle, a.command)()
    except (OSError, ValueError, KeyError, ImportError, r.RenderError, subprocess.SubprocessError,
            http.client.HTTPException) as exc:
        print(f'ERROR: {type(exc).__name__ + ": " if isinstance(exc, KeyError) else ""}{exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
