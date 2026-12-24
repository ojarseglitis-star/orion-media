"""Build a film's music and sound effects from code and mix them with the narration.

Usage: python sound.py cues.json NARRATION.wav OUT_DIR
Writes music.wav, effects.wav and mix.wav (48 kHz stereo 16-bit). No samples or recordings are used,
so there is nothing to license. Times in cues.json must match the motion in the picture; plan_cues()
makes a plain set from the narration timings, and docs/RAZOSANAS_CIKLS_LV.md lists every key.
Requires numpy, scipy and ffmpeg.
"""
import json
import subprocess
import sys
import wave
from pathlib import Path

try:
    import numpy as np
    from scipy.signal import butter, fftconvolve, sosfilt, sosfiltfilt
except ImportError:     # plan_cues() works without them
    np = None

RATE = 48000
TARGET_LUFS = -14.0
DUCK_MUSIC, DUCK_EFFECTS = 0.42, 0.5    # gain of each bed while the narrator speaks


# Minor-key progression as MIDI notes; the first note of each chord is the bass.
PROGRESSION = ([38, 45, 53, 57], [34, 46, 53, 62], [41, 48, 57, 60], [36, 48, 55, 64])
RESOLVE = [38, 45, 54, 57, 62]
AMBIENCES = ('wind', 'water', 'none')


def plan_cues(timings, ambience=None):
    """Cues for a film without hand-made ones. ambience maps a scene id to one of AMBIENCES (default wind)."""
    total, scenes = timings['total_seconds'], timings['scenes']
    kinds = [(ambience or {}).get(scene['id'], 'wind') for scene in scenes]
    if any(kind not in AMBIENCES for kind in kinds):
        raise ValueError(f'ambience must be one of {AMBIENCES}')
    chords, count = [], 0
    for number, scene in enumerate(scenes):
        parts = max(1, round(scene['seconds'] / 5))
        level = round(0.55 + 0.4 * number / max(1, len(scenes) - 1), 2)     # grows towards the last scene
        for part in range(parts):
            chords.append({'at': round(scene['start'] + part * scene['seconds'] / parts, 2),
                           'notes': PROGRESSION[count % len(PROGRESSION)], 'level': level})
            count += 1
    chords[-1].update(notes=RESOLVE, level=0.7)
    beds = {'wind': [], 'water': []}
    for scene, kind in zip(scenes, kinds):
        start, stop = scene['start'], scene['start'] + scene['seconds']
        if kind == 'none':
            continue
        if beds[kind] and beds[kind][-1][1] == start:
            beds[kind][-1][1] = stop
        else:
            beds[kind].append([start, stop, 1.0])
    later = [scene['start'] for scene in scenes[1:]]
    return {'total_seconds': total, 'seed': 11, 'chords': chords, **beds,
            'booms': [[at, 0.25] for at in later], 'risers': [[at, 0.05] for at in later]}


def check_cues(cues, timings):
    """Hand-made cues must belong to this narration."""
    if cues.get('total_seconds') != timings['total_seconds']:
        raise ValueError(f'cues.json is for {cues.get("total_seconds")} s, narration is {timings["total_seconds"]} s')
    planned = {scene['id']: scene['start'] for scene in timings['scenes']}
    if 'scene_starts' in cues and cues['scene_starts'] != planned:
        raise ValueError(f'cues.json scene starts {cues["scene_starts"]} differ from the narration {planned}')


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def band(x, low=None, high=None, order=2):
    if low and high:
        sos = butter(order, [low, high], "band", fs=RATE, output="sos")
    else:
        sos = butter(order, low or high, "high" if low else "low", fs=RATE, output="sos")
    return sosfilt(sos, x, axis=0)


class Studio:
    def __init__(self, cues):
        self.cues = cues
        self.rng = np.random.default_rng(cues["seed"])
        self.n = cues["total_seconds"] * RATE
        self.t = np.arange(self.n) / RATE

    def noise(self, n=None):
        """Stereo noise with partly shared content, so it sounds wide but stays mono compatible."""
        n = n or self.n
        shared = self.rng.standard_normal((n, 1))
        return 0.6 * shared + 0.8 * self.rng.standard_normal((n, 2))

    def drift(self, period, low, high):
        """Slow random movement between two values."""
        points = self.rng.uniform(low, high, int(self.cues["total_seconds"] / period) + 3)
        return np.interp(self.t / period, np.arange(len(points)), points)[:, None]

    def window(self, start, stop, fade_in, fade_out):
        up = np.clip((self.t - start) / fade_in, 0, 1)
        down = np.clip((stop - self.t) / fade_out, 0, 1)
        return (np.sin(np.minimum(up, down) * np.pi / 2) ** 2)[:, None]

    def add(self, track, at, sound):
        start = int(at * RATE)
        end = min(self.n, start + len(sound))
        track[start:end] += sound[:end - start]

    def reverb(self, x, seconds, wet):
        n = int(seconds * RATE)
        tail = self.noise(n) * np.exp(-6.9 * np.arange(n) / n)[:, None]
        tail = band(band(tail, high=5000), low=150)
        tail /= np.sqrt((tail ** 2).sum(axis=0))
        return x + wet * np.stack([fftconvolve(x[:, c], tail[:, c])[:self.n] for c in (0, 1)], axis=1)

    # music ---------------------------------------------------------------------------------

    def music(self):
        chords = self.cues["chords"]
        ends = [c["at"] for c in chords[1:]] + [self.cues["total_seconds"] + 2]
        pad, bass, keys, pulse = (np.zeros((self.n, 2)) for _ in range(4))
        for chord, end in zip(chords, ends):
            env = chord["level"] * self.window(chord["at"] - 0.8, end + 1.2, 2.0, 2.0)
            for note in chord["notes"]:
                for side, cents in ((0, -6), (1, 6), (0, 3), (1, -3)):
                    phase = 2 * np.pi * hz(note) * 2 ** (cents / 1200) * self.t + self.rng.uniform(0, 6.28)
                    pad[:, side] += sum(np.sin(k * phase) / k ** 1.6 for k in range(1, 7)) * env[:, 0]
            root = chord["notes"][0]
            bass += (np.sin(2 * np.pi * hz(root) * self.t) + 0.4 * np.sin(4 * np.pi * hz(root) * self.t))[:, None] * env
            # A slow broken chord on a soft struck string.
            for i, at in enumerate(np.arange(chord["at"], min(end, self.cues["total_seconds"] - 3), 1.0)):
                note = chord["notes"][1:][(i * 2) % (len(chord["notes"]) - 1)] + 12
                self.add(keys, at, self.key(note, 0.7 + 0.3 * chord["level"], (i % 3 - 1) * 0.4))
        # Eighth-note pulse, for example under a working machine.
        beat = self.cues.get("pulse")
        for i, at in enumerate(np.arange(beat["start"], beat["stop"] - 0.3, 0.5) if beat else ()):
            root = [c for c in chords if c["at"] <= at + 1e-6][-1]["notes"][0]
            t = np.arange(int(0.4 * RATE)) / RATE
            hit = np.sin(2 * np.pi * hz(root + 12) * t) * np.exp(-t * 11) * (1 - np.exp(-t * 400))
            grow = np.interp(at, *zip(*beat["level"]))
            self.add(pulse, at, np.repeat(hit[:, None], 2, axis=1) * grow * (1.0 if i % 4 == 0 else 0.6))
        pad = band(pad, high=1500) * (0.8 + 0.2 * np.sin(2 * np.pi * 0.11 * self.t))[:, None]
        mix = 0.040 * pad + 0.10 * bass + 0.10 * keys + 0.16 * pulse
        return self.reverb(mix, 3.5, 0.35) * self.window(-0.1, self.cues["total_seconds"], 1.5, 3.0)

    def key(self, note, level, pan):
        t = np.arange(int(3.0 * RATE)) / RATE
        tone = sum(np.sin(2 * np.pi * hz(note) * k * (1 + 0.0004 * k * k) * t) * np.exp(-t * (1.3 + 0.9 * k)) / k ** 1.8
                   for k in range(1, 7)) * (1 - np.exp(-t * 180)) * level
        return np.stack([tone * (1 - pan) / 2, tone * (1 + pan) / 2], axis=1) * np.clip((3.0 - t) / 0.2, 0, 1)[:, None]

    # effects -------------------------------------------------------------------------------

    def speed(self):
        """Block speed from 0 to 1 while it rises and while it falls."""
        moves = [self.cues[k] for k in ("rise", "fall")]
        return [np.interp(self.t, [m["start"], m["full"], m["slow"], m["stop"]], [0, 1, 1, 0]) for m in moves]

    def machine(self):
        rise, fall = self.speed()
        total = np.zeros((self.n, 2))
        rumble = band(self.noise(), 35, 140)
        grit = band(self.noise(), 500, 2200)
        for v, pitch, load in ((rise, 96, 1.0), (fall, 74, 0.8)):
            phase = 2 * np.pi * np.cumsum(pitch * (0.25 + 0.75 * v)) / RATE
            hum = sum(np.sin(k * phase + k) * a for k, a in ((1, 1), (2, 0.6), (3, 0.35), (5, 0.2), (8, 0.10)))
            turn = 2 * np.pi * np.cumsum(v * 2.0 / 3.0 / (2 * np.pi) * 8) / RATE    # eight ropes pass per turn
            flutter = (0.65 + 0.35 * np.sin(turn))[:, None]
            total += 1.4 * load * v[:, None] * (0.05 * hum[:, None] + 0.10 * rumble * flutter + 0.020 * grit * flutter ** 2)
        # Closer to the machine in the generator and under-block shots.
        near = np.interp(self.t, *zip(*self.cues.get("near", [[0, 1.0]])))
        return total * (near + 0.45 * self.indoors())[:, None]

    def indoors(self):
        """1 while the picture is inside the generator hall; switches fast, on the cut."""
        hall = self.cues.get("indoors")
        if not hall:
            return np.zeros(self.n)
        return self.window(hall["start"] - 0.05, hall["stop"] + 0.05, 0.1, 0.1)[:, 0]

    def struck(self, freqs, decays, seconds, bite):
        """Struck metal or concrete as a sum of decaying modes."""
        t = np.arange(int(seconds * RATE)) / RATE
        out = np.zeros((len(t), 2))
        for f, d in zip(freqs, decays):
            for side in (0, 1):
                out[:, side] += np.sin(2 * np.pi * f * (1 + self.rng.uniform(-.002, .002)) * t
                                       + self.rng.uniform(0, 6.28)) * np.exp(-t * d) / len(freqs)
        knock = band(self.noise(len(t)), 80, 1800) * np.exp(-t * 28)[:, None]
        return (out + bite * knock) * (1 - np.exp(-t * 300))[:, None]

    def groan(self, seconds, f0):
        """Loaded steel: a slowly bending tone with a rough edge."""
        n = int(seconds * RATE)
        t = np.arange(n) / n
        phase = 2 * np.pi * np.cumsum(f0 * (1 + 0.10 * np.sin(np.pi * t) + 0.012 * np.sin(2 * np.pi * 7 * t * seconds))) / RATE
        tone = sum(np.sin(phase * k) / k for k in (1, 2.76, 4.07, 5.4)) * (0.7 + 0.3 * np.sin(phase / 9))
        return np.repeat((tone * np.sin(np.pi * t) ** 2)[:, None], 2, axis=1)

    def boom(self):
        t = np.arange(int(2.6 * RATE)) / RATE
        drop = np.sin(2 * np.pi * np.cumsum(34 + 40 * np.exp(-t * 9)) / RATE) * np.exp(-t * 2.2)
        return np.repeat(drop[:, None], 2, axis=1) * np.clip(t / 0.005, 0, 1)[:, None]

    def riser(self, seconds):
        n = int(seconds * RATE)
        t = (np.arange(n) / n)[:, None]
        x = self.noise(n)
        return (band(x, 200, 900) * (1 - t) + band(x, 900, 4500) * t) * t ** 3 * np.clip((1 - t) * 25, 0, 1)

    def effects(self):
        cues, end = self.cues, self.cues["total_seconds"]
        gust = self.drift(1.7, 0.45, 1.0)
        breeze = 0.16 * band(self.noise(), 120, 600) * gust + 0.03 * band(self.noise(), 900, 3000) * gust ** 3
        wind = breeze * self.bed("wind", 0.5, 0.5, 1)
        wind *= 1 - 0.75 * self.indoors()[:, None]
        roar = 0.15 * band(self.noise(), 90, 700) + 0.05 * band(self.noise(), 700, 5000) * self.drift(0.25, 0.7, 1.0)
        water = roar * self.bed("water", 0.4, 0.5, 1.2)

        hits = np.zeros((self.n, 2))
        if "fall" in cues:
            self.moves(hits, cues["rise"], cues["fall"])
        for at, seconds, f0 in cues.get("groans", []):
            self.add(hits, at, 0.045 * self.groan(seconds, f0))
        for at, level in cues.get("booms", []):
            self.add(hits, at, level * self.boom())
        for at, level in cues.get("risers", []):    # ends at the given time
            self.add(hits, at - 1.6, level * self.riser(1.6))
        machine = self.machine() if "fall" in cues else 0
        return self.reverb(wind + water + machine + hits, 1.8, 0.18) * self.window(-0.1, end, 0.8, 2.5)

    def bed(self, name, lead, trail, fade):
        """Level of a continuous sound over the film; a bed that touches the start or end has no fade there."""
        level = np.zeros((self.n, 1))
        for start, stop, gain in self.cues.get(name, []):
            first = -fade if start <= 0 else start - lead
            last = stop + 3 if stop >= self.cues["total_seconds"] else stop + trail
            level = level + gain * self.window(first, last, fade, fade)
        return level

    def moves(self, hits, rise, fall):
        """Brake, landing and dust of a weight that is lifted and lowered."""
        latch = self.struck([182, 311, 467, 742, 1130], [7, 9, 12, 16, 22], 1.5, 0.5)
        for move in (rise, fall):
            if move["brake_release"]:
                self.add(hits, move["start"] - 0.15, 0.22 * latch)
        self.add(hits, rise["stop"], 0.22 * latch)    # the brake holds the block at the top
        landing = self.struck([41, 58, 83, 127, 205, 333], [2.2, 2.6, 3.5, 5, 8, 12], 4, 0.9)
        self.add(hits, fall["stop"] - 0.05, 0.75 * landing)
        n = int(3.5 * RATE)
        dust = band(self.noise(n), 1200, 6000) * np.exp(-np.arange(n) / RATE * 1.6)[:, None]
        self.add(hits, fall["stop"], 0.035 * dust)


def read_mono(path):
    with wave.open(str(path)) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise ValueError("Narration must be 48 kHz mono 16-bit PCM")
        return np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768


def write(path, x):
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 2, RATE, 0, "NONE", ""))
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def duck(voice, gain):
    """Gain curve that drops just before speech and recovers slowly after it."""
    speaking = (np.abs(voice) > 0.01).astype(float)
    hold = np.convolve(speaking, np.ones(RATE // 100), "same")[::RATE // 100] > 0
    wide = np.convolve(hold, np.ones(51), "same") > 0    # 0.25 s before and after
    smooth = np.convolve(np.pad(wide.astype(float), 15, "edge"), np.ones(31) / 31, "valid")
    return np.interp(np.arange(len(voice)), np.arange(len(smooth)) * (RATE // 100), 1 - (1 - gain) * smooth)[:, None]


def main(cues_path, narration_path, out_dir):
    if np is None:
        raise ValueError("sound.py needs numpy and scipy: pip install -r requirements-media.txt")
    cues = json.loads(Path(cues_path).read_text(encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    studio = Studio(cues)
    voice = read_mono(narration_path)
    if len(voice) > studio.n:
        raise ValueError("Narration is longer than total_seconds")
    voice = np.pad(voice, (0, studio.n - len(voice)))
    music = studio.music()
    effects = studio.effects()
    bed = music * duck(voice, DUCK_MUSIC) + effects * duck(voice, DUCK_EFFECTS)
    # Leave room for consonants and vowels while the narrator speaks.
    presence = sosfiltfilt(butter(1, [900, 3500], "band", fs=RATE, output="sos"), bed, axis=0)
    bed -= 0.45 * presence * (1 - duck(voice, 0.0))
    write(out / "music.wav", music)
    write(out / "effects.wav", effects)
    write(out / "bed.wav", bed)
    raw = out / "raw.wav"
    write(raw, 0.7 * (bed + voice[:, None]))
    # One fixed gain and a peak limiter, so the balance between speech and music is not altered.
    report = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(raw), "-af", "loudnorm=print_format=json",
                             "-f", "null", "-"], check=True, capture_output=True, text=True).stderr
    measured = float(json.loads(report[report.rindex("{"):report.rindex("}") + 1])["input_i"])
    chain = f"volume={TARGET_LUFS - measured:.2f}dB,aresample=192000,alimiter=limit=0.80:attack=2:release=60:level=disabled"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", chain, "-ar", str(RATE), "-c:a", "pcm_s16le",
                    "-t", str(cues["total_seconds"]), str(out / "mix.wav")], check=True)
    raw.unlink()


if __name__ == "__main__":
    main(*sys.argv[1:4])
