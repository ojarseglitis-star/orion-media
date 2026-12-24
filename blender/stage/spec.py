"""What a generated scene can show. Plain data and arithmetic: no Blender and no other packages.

A spec is a dict, for example
  {"props": ["wind_turbine", "battery"], "ground": "grass", "look": "gold", "camera": "orbit"}
Optional: "backdrop" (city, trees, mountains), "bars" ([{"label", "value"}, ...] with "unit"), "title" (text
in the picture), "end_card" (lines of text), "objects" (own shapes in the format that prop() returns).
Lengths are metres, angles degrees, spin turns per minute, travel metres per second.
"""
import math
import random
import re

SHAPES = ('box', 'cylinder', 'cone', 'sphere', 'torus', 'group')
MATERIALS = ('concrete', 'steel', 'dark_steel', 'copper', 'white_paint', 'red_paint', 'yellow_paint', 'blue_paint',
             'green_paint', 'glass', 'solar', 'wood', 'leaf', 'brick', 'lit_window', 'glow', 'water')
GROUNDS = ('grass', 'desert', 'concrete', 'water', 'studio')
LOOKS = ('day', 'gold', 'dusk', 'night')
CAMERAS = ('orbit', 'push', 'rise', 'slide')
BACKDROPS = ('city', 'trees', 'mountains')
MAX_PROPS, MAX_BARS, MAX_OBJECTS = 4, 6, 400


def part(shape, size, at, material='steel', **more):
    return {'shape': shape, 'size': list(size), 'at': list(at), 'material': material, **more}


def group(at, parts, **more):
    return {'shape': 'group', 'at': list(at), 'parts': parts, **more}


# props -------------------------------------------------------------------------------------
# Each returns (width along X, parts). They stand on z = 0, centred on x = 0, and face -Y, towards the camera.

def wind_turbine():
    blades = [group((0, 0, 0), [part('cone', (1.5, .35, 15), (0, 0, 8.3), 'white_paint', top=.12)], rotate=[0, a, 0])
              for a in (0, 120, 240)]
    hub = part('sphere', (1.8, 2.2, 1.8), (0, 0, 0), 'white_paint')
    return 18, [part('cylinder', (5, 5, .6), (0, 0, .3), 'concrete'),
                part('cone', (2, 2, 27), (0, 0, 14), 'white_paint', top=.6),
                part('box', (1.9, 5, 1.9), (0, .8, 28), 'white_paint', bevel=.4),
                group((0, -2.4, 28), blades + [hub], spin=[0, 11, 0])]


def solar_field():
    parts = []
    for row in range(3):
        for col in range(4):
            x, y = (col - 1.5) * 5.2, row * 5
            parts.append(group((x, y, 1.9), [part('box', (4.8, 3, .12), (0, 0, 0), 'solar'),
                                             part('box', (4.9, 3.1, .08), (0, 0, -.06), 'steel')], rotate=[32, 0, 0]))
            parts += [part('cylinder', (.14, .14, 1.9), (x + s, y, .95), 'steel') for s in (-1.6, 1.6)]
    return 21, parts


def house():
    roof = [part('box', (9.6, 5.1, .25), (0, s * 2.15, 6.35), 'brick', rotate=[s * -35, 0, 0]) for s in (-1, 1)]
    gable = [part('box', (8.6, w, .5), (0, 0, z), 'white_paint') for w, z in ((6, 5.1), (4.6, 5.6), (3.2, 6.1), (1.8, 6.6))]
    windows = [part('box', (1.3, .1, 1.4), (x, -3.62, z), 'lit_window') for x in (-2.8, 2.8) for z in (1.7, 3.8)]
    door = [part('box', (1.2, .12, 2.3), (0, -3.62, 1.15), 'wood'), part('box', (.9, .9, 2), (2.4, 1, 7.6), 'brick')]
    return 11, [part('box', (8.6, 7.2, 5), (0, 0, 2.5), 'white_paint'), *roof, *gable, *windows, *door]


def factory():
    parts = [part('box', (18, 10, 7), (0, 0, 3.5), 'concrete', bevel=.1), part('box', (18.3, 10.3, .4), (0, 0, 7.1), 'dark_steel')]
    parts += [part('box', (1.8, .1, 1.5), (x, -5.05, 4.6), 'lit_window') for x in (-7.2, -4.8, -2.4, 0, 2.4, 4.8, 7.2)]
    parts += [part('cone', (2, 2, 13), (x, 1.5, 13.5), 'brick', top=.7) for x in (-5, -1.6)]
    parts += [part('cylinder', (3, 3, 5), (11.5, 0, 2.5), 'steel'), part('cylinder', (3, 3, 5), (11.5, 3.6, 2.5), 'steel'),
              part('box', (4, .12, 3.6), (6, -5.05, 1.8), 'blue_paint')]
    return 26, parts


def power_line():
    parts = []
    for x in (-13, 13):
        parts += [part('cone', (3, 3, 17), (x, 0, 8.5), 'steel', top=.15, sides=4, wire=.11),
                  *(part('box', (.25, w, .25), (x, 0, z), 'steel') for w, z in ((8, 13), (6, 15.5)))]
        parts += [part('cylinder', (.22, .22, 1), (x, s * y, z - .6), 'glass') for s in (-1, 1) for y, z in ((3.8, 13), (2.8, 15.5))]
    for s in (-1, 1):
        for y, z in ((3.8, 11.9), (2.8, 14.4)):
            sag = [(-13 + 26 * i / 16, z - 1.4 * (1 - (i / 8 - 1) ** 2)) for i in range(17)]
            for (x0, z0), (x1, z1) in zip(sag, sag[1:]):
                parts.append(part('box', (math.hypot(x1 - x0, z1 - z0), .07, .07), ((x0 + x1) / 2, s * y, (z0 + z1) / 2),
                                  'dark_steel', rotate=[0, -math.degrees(math.atan2(z1 - z0, x1 - x0)), 0]))
    return 28, parts


def battery():
    parts = []
    for i in range(3):
        x = (i - 1) * 4.2
        parts += [part('box', (3.8, 6, 3.6), (x, 0, 2.1), 'white_paint', bevel=.08), part('box', (3.9, 6.1, .3), (x, 0, .15), 'dark_steel')]
        parts += [part('box', (3.2, .06, .07), (x, -3.03, z)) for z in (1.1, 1.35, 1.6, 1.85)]
        parts += [part('box', (1.6, .07, .22), (x, -3.04, 3.1), 'glow'), part('cylinder', (.9, .9, .25), (x, 1, 4), 'dark_steel')]
    return 13, parts


def flywheel():
    spokes = [part('box', (5.2, .5, .45), (0, 0, 0), 'dark_steel', rotate=[0, a, 0]) for a in (0, 45, 90, 135)]
    rotor = group((0, 0, 3.9), [part('torus', (6.6, 6.6, .95), (0, 0, 0), 'steel', rotate=[90, 0, 0]), *spokes,
                                part('cylinder', (1.3, 1.3, 1.5), (0, 0, 0), 'copper', rotate=[90, 0, 0]),
                                part('box', (.7, 1.02, .5), (3.05, 0, 0), 'red_paint', bevel=.05)], spin=[0, 24, 0])
    stands = [part('box', (1.3, .5, 3.7), (0, y, 1.85), 'blue_paint', bevel=.05) for y in (-1.3, 1.3)]
    return 9, [part('box', (6, 4.4, .4), (0, 0, .2), 'concrete'), *stands, rotor,
               part('cylinder', (.5, .5, 5.2), (0, .6, 3.9), 'steel', rotate=[90, 0, 0]),
               part('cylinder', (2, 2, 2.4), (0, 3.3, 3.9), 'green_paint', rotate=[90, 0, 0]),
               part('box', (1.8, 2, 2.9), (0, 3.3, 1.5), 'dark_steel')]


def gears():
    def wheel(x, z, teeth, material, rpm, phase):
        r = teeth * .16
        rim = [part('box', (.32, .8, .5), (r * math.sin(a), 0, r * math.cos(a)), material, rotate=[0, math.degrees(a), 0], bevel=.04)
               for a in (math.tau * i / teeth + phase for i in range(teeth))]
        return group((x, 0, z), [part('cylinder', (2 * r, 2 * r, .8), (0, 0, 0), material, rotate=[90, 0, 0]), *rim,
                                 part('cylinder', (r, r, .9), (0, 0, 0), 'dark_steel', rotate=[90, 0, 0]),
                                 part('cylinder', (.5, .5, 2.4), (0, 0, 0), 'steel', rotate=[90, 0, 0])], spin=[0, rpm, 0])
    big, small, gap = 20, 12, .32
    reach = (big + small) * .16 + gap
    return 10, [part('box', (10, 1.2, .5), (0, .3, .25), 'dark_steel'), part('box', (8.4, .4, 4.2), (0, .9, 2.3), 'blue_paint', bevel=.1),
                wheel(-1.9, 4, big, 'copper', 6, 0), wheel(-1.9 + reach, 4, small, 'steel', -10, math.pi / small)]


def turbine():
    runner = [group((0, 0, 0), [part('box', (.7, .16, 2.1), (0, 0, 1.7), 'copper', rotate=[0, 0, 32], bevel=.05)], rotate=[0, a, 0])
              for a in range(0, 360, 24)]
    return 9, [part('torus', (7.4, 7.4, 1.1), (0, 0, 4), 'blue_paint', rotate=[90, 0, 0]),
               group((0, 0, 4), [*runner, part('sphere', (1.7, 2.6, 1.7), (0, -.1, 0), 'steel')], spin=[0, 20, 0]),
               part('cylinder', (.6, .6, 5), (0, 2.7, 4), 'steel', rotate=[90, 0, 0]),
               part('cylinder', (3, 3, 3), (0, 4.6, 4), 'green_paint', rotate=[90, 0, 0]),
               *(part('box', (.8, 1.2, 1.4), (x, 0, .7), 'concrete') for x in (-2.4, 2.4)), part('box', (8, 8, .3), (0, 2, .1), 'concrete')]


def tank():
    rings = [part('torus', (6.05, 6.05, .14), (0, 0, z), 'dark_steel') for z in (1, 3.5, 6)]
    pipe = [part('cylinder', (.5, .5, 6), (3.7, 0, 3), 'copper'), part('cylinder', (.5, .5, 1.4), (3.2, 0, 6), 'copper', rotate=[0, 90, 0])]
    return 9, [part('cylinder', (6, 6, 7), (0, 0, 3.7), 'white_paint'), part('sphere', (6, 6, 2), (0, 0, 7.2), 'white_paint'),
               part('cylinder', (7, 7, .4), (0, 0, .2), 'concrete'), *rings, *pipe]


def lifted_weight():
    legs = [part('box', (.7, .7, 14), (x, y, 7), 'yellow_paint') for x in (-4, 4) for y in (-2, 2)]
    beams = [part('box', (9, .7, .8), (0, y, 14.2), 'yellow_paint') for y in (-2, 2)]
    braces = [part('box', (.3, 4, .3), (x, 0, z), 'yellow_paint') for x in (-4, 4) for z in (4, 8, 12)]
    load = group((0, 0, 3), [part('box', (4.4, 2.8, 3.6), (0, 0, 0), 'concrete', bevel=.12), part('box', (4.5, 2.9, .3), (0, 0, 1.2), 'dark_steel'),
                             *(part('cylinder', (.1, .1, 14), (x, 0, 8.5), 'dark_steel') for x in (-1.2, 1.2))], travel=[0, 0, .5])
    return 11, [part('box', (10, 6, .4), (0, 0, .2), 'concrete'), *legs, *beams, *braces, load,
                part('box', (3.4, 3, 6), (0, 0, 17.4), 'dark_steel', bevel=.1)]


def dam():
    wall = [part('box', (4.1, 3 + 5 * (1 - k / 8), 2), (x, 5 - abs(x) ** 2 / 90 + (1 - k / 8) * -2.5, 1 + 2 * k), 'concrete')
            for x in range(-18, 19, 4) for k in range(8)]
    front = lambda x, k: 3.4 - x * x / 90 - 5 * (1 - k / 8)
    falls = [part('box', (2.4, .3, 2.02), (x, front(x, k), 1 + 2 * k), 'water') for x in (-6, 2) for k in range(7)]
    return 38, [*wall, *falls, part('box', (36, 24, .5), (0, 16.5, 15), 'water'), part('box', (44, 10, .2), (0, -6, .1), 'water')]


PROPS = {f.__name__: f for f in (wind_turbine, solar_field, house, factory, power_line, battery, flywheel, gears, turbine, tank,
                                 lifted_weight, dam)}


def backdrop(name, clear):
    """Scenery behind and beside a circle of radius clear. The same every time."""
    rng, parts = random.Random(name), []
    if name == 'city':
        for i in range(90):
            x, y = rng.uniform(-260, 260), clear + rng.uniform(60, 240)
            w, d, h = rng.uniform(10, 22), rng.uniform(10, 22), rng.uniform(12, 55) * (1.6 if abs(x) < 80 else 1)
            parts.append(part('box', (w, d, h), (x, y, h / 2), 'concrete' if i % 3 else 'glass'))
            parts += [part('box', (w * .8, .3, 1), (x, y - d / 2 - .1, z), 'lit_window') for z in range(5, int(h) - 2, 9) if rng.random() < .6]
    elif name == 'trees':
        for _ in range(130):
            angle, r, h = rng.uniform(-.35, math.pi + .35), clear + 12 + 130 * rng.random() ** 1.4, rng.uniform(6, 13)
            x, y = r * math.cos(angle), r * math.sin(angle)
            parts += [part('cylinder', (.5, .5, h * .3), (x, y, h * .15), 'wood'),
                      *(part('cone', (h * w, h * w, h * .42), (x, y, h * z), 'leaf', top=.02, sides=9) for w, z in ((.5, .4), (.4, .6), (.27, .8)))]
    return parts                    # mountains are a terrain mesh, made in make_clip.py


# spec --------------------------------------------------------------------------------------

def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _vector(value, name, low=-1000.0, high=1000.0):
    _need(isinstance(value, list) and len(value) == 3 and all(type(v) in (int, float) and low <= v <= high for v in value),
          f'{name} must be three numbers from {low} to {high}')


def _check_objects(objects, depth=0):
    _need(isinstance(objects, list) and depth < 5, 'objects must be a list, at most five levels deep')
    count = 0
    for o in objects:
        _need(isinstance(o, dict) and o.get('shape') in SHAPES, f'object shape must be one of {SHAPES}')
        _vector(o.get('at'), 'at')
        for key in ('rotate', 'spin', 'travel'):
            if key in o:
                _vector(o[key], key)
        if o['shape'] == 'group':
            count += _check_objects(o.get('parts'), depth + 1)
        else:
            _vector(o.get('size'), 'size', 0.001)
            _need(o.get('material') in MATERIALS, f'material must be one of {MATERIALS}')
            for key in ('top', 'bevel', 'wire'):
                _need(type(o.get(key, 0)) in (int, float) and 0 <= o.get(key, 0) <= 1000, f'{key} must be a positive number')
            _need(type(o.get('sides', 48)) is int and 3 <= o.get('sides', 48) <= 128, 'sides must be 3 to 128')
        count += 1
    _need(count <= MAX_OBJECTS, f'at most {MAX_OBJECTS} own objects')
    return count


def _text(value, name, limit):
    _need(isinstance(value, str) and 0 < len(value.strip()) <= limit and not re.search(r'[\x00-\x1f\x7f]', value),
          f'{name} must be one line of 1 to {limit} characters')


def validate(spec):
    """Returns the spec with defaults filled in."""
    _need(isinstance(spec, dict), 'spec must be an object')
    known = {'props', 'ground', 'look', 'camera', 'backdrop', 'bars', 'unit', 'title', 'end_card', 'objects'}
    _need(set(spec) <= known, f'unknown spec keys: {sorted(set(spec) - known)}')
    spec = {'props': [], 'ground': 'grass', 'look': 'gold', 'camera': 'orbit', 'backdrop': None, 'bars': [], 'unit': '', 'title': '',
            'end_card': [], 'objects': [], **spec}
    _need(isinstance(spec['props'], list) and len(spec['props']) <= MAX_PROPS and all(p in PROPS for p in spec['props']),
          f'props: up to {MAX_PROPS} of {sorted(PROPS)}')
    for key, allowed in (('ground', GROUNDS), ('look', LOOKS), ('camera', CAMERAS), ('backdrop', (None, *BACKDROPS))):
        _need(spec[key] in allowed, f'{key} must be one of {allowed}')
    _need(isinstance(spec['bars'], list) and len(spec['bars']) <= MAX_BARS and len(spec['bars']) != 1, f'bars: none or 2 to {MAX_BARS}')
    for bar in spec['bars']:
        _need(isinstance(bar, dict) and set(bar) == {'label', 'value'} and type(bar['value']) in (int, float)
              and 0 < bar['value'] < 1e15, 'a bar needs a label and a positive value')
        _text(bar['label'], 'bar label', 24)
    if spec['unit']:
        _text(spec['unit'], 'unit', 16)
    if spec['title']:
        _text(spec['title'], 'title', 60)
    _need(isinstance(spec['end_card'], list) and len(spec['end_card']) <= 5, 'end_card: up to five lines')
    for line in spec['end_card']:
        _text(line, 'end card line', 90)
    _check_objects(spec['objects'])
    _need(spec['props'] or spec['objects'] or spec['bars'], 'spec needs props, bars or objects')
    return spec


def layout(spec):
    """Objects in the middle of the picture: props side by side, then own objects."""
    built = [PROPS[name]() for name in spec['props']]
    gap = 2.0
    x = -(sum(width for width, _ in built) + gap * (len(built) - 1)) / 2 if built else 0
    placed = []
    for width, parts in built:
        placed.append(group((x + width / 2, 0, 0), parts))
        x += width + gap
    return placed + spec['objects']


def bar_heights(bars, tallest=9.0):
    top = max(bar['value'] for bar in bars)
    return [tallest * bar['value'] / top for bar in bars]


def model_schema():
    """JSON schema of the choices that a language model may make. Text and figures in the picture are left to people."""
    def choice(values):
        return {'type': 'string', 'enum': list(values)}
    return {'type': 'object', 'additionalProperties': False, 'required': ['props', 'ground', 'backdrop'],
            'properties': {'props': {'type': 'array', 'minItems': 1, 'maxItems': 2, 'items': choice(PROPS)},
                           'ground': choice(GROUNDS), 'backdrop': choice(BACKDROPS)}}


def direct(specs, look='gold'):
    """Fill in light and camera for a whole film: one light, dusk at the end, and never the same move twice in a row."""
    for i, spec in enumerate(specs):
        spec.setdefault('look', 'dusk' if i and i == len(specs) - 1 else look)
        spec.setdefault('camera', ('push', 'orbit', 'slide', 'rise')[i % 4])
