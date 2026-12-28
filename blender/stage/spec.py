"""What a generated scene can show. Plain data and arithmetic: no Blender and no other packages.

A spec is a dict, for example
  {"props": ["wind_turbine", "battery"], "ground": "grass", "look": "gold", "camera": "orbit"}
Optional: "backdrop" (city, trees, mountains, hall; a hall always has a concrete floor), "bars" ([{"label", "value"}, ...] with "unit"), "title" (text
in the picture), "end_card" (lines of text), "objects" (own shapes in the format that prop() returns).
Lengths are metres, angles degrees, spin turns per minute, travel metres per second.
Round shapes stand along Z. ring: a pipe section with the inner diameter "hole" (share of the outer one).
gear: a ring with "teeth". blade: an aerofoil from the root at z = 0, chord along X. tube: follows "path",
points relative to "at", with the thickness size[0]. "light": watts of a lamp that shines down from the part.
"""
import math
import random
import re

SHAPES = ('box', 'cylinder', 'cone', 'sphere', 'torus', 'ring', 'gear', 'blade', 'tube', 'tree', 'group')
MATERIALS = ('concrete', 'steel', 'dark_steel', 'copper', 'white_paint', 'red_paint', 'yellow_paint', 'blue_paint',
             'green_paint', 'glass', 'solar', 'wood', 'leaf', 'brick', 'lit_window', 'glow', 'water', 'rubber', 'cladding', 'lamp')
GROUNDS = ('grass', 'desert', 'concrete', 'water', 'studio')
LOOKS = ('day', 'gold', 'dusk', 'night')
CAMERAS = ('orbit', 'push', 'rise', 'slide')
BACKDROPS = ('city', 'trees', 'mountains', 'hall')
MAX_PROPS, MAX_BARS, MAX_OBJECTS = 4, 6, 400


def part(shape, size, at, material='steel', **more):
    return {'shape': shape, 'size': list(size), 'at': list(at), 'material': material, **more}


def group(at, parts, **more):
    return {'shape': 'group', 'at': list(at), 'parts': parts, **more}


def bolts(count, diameter, at, size=.12, material='steel'):
    """Hexagon heads in a circle on a face that looks along Y."""
    x, y, z = at
    return [part('cylinder', (size, size, size * .8), (x + diameter / 2 * math.cos(a), y, z + diameter / 2 * math.sin(a)), material,
                 rotate=[90, 0, 0], sides=6) for a in (math.tau * (i + .5) / count for i in range(count))]


def tube(points, width, material):
    return part('tube', (width, width, width), (0, 0, 0), material, path=[list(p) for p in points])


def railing(a, b, material='yellow_paint'):
    """Safety rail between two points on the floor."""
    (x0, y0, z), (x1, y1, _) = a, b
    count = max(1, round(math.dist(a, b) / 1.3))
    posts = [(x0 + (x1 - x0) * i / count, y0 + (y1 - y0) * i / count) for i in range(count + 1)]
    return [*(tube([(x0, y0, z + h), (x1, y1, z + h)], .06, material) for h in (.55, 1.05)),
            *(tube([(x, y, z), (x, y, z + 1.05)], .06, material) for x, y in posts)]


def machine(x, y, z, width, length, material='green_paint'):
    """Generator or motor with its axis along Y: body with cooling fins, end covers, terminal box and cable to the floor."""
    fins = [group((x, y, z), [part('box', (.05, length * .8, .16), (0, 0, width / 2 + .05), material)], rotate=[0, a, 0])
            for a in range(-140, 141, 10)]
    ends = [part('ring', (width * 1.08, width * 1.08, .16), (x, y + s * length * .45, z), material, rotate=[90, 0, 0], hole=.3, bevel=.03) for s in (-1, 1)]
    return [part('cylinder', (width, width, length * .9), (x, y, z), material, rotate=[90, 0, 0]), *fins, *ends,
            *bolts(12, width * .96, (x, y - length * .45 - .1, z), .09),
            part('box', (.35, length * .45, width * .3), (x + width * .6, y, z), 'dark_steel', bevel=.03),
            tube([(x + width * .68, y, z), (x + width * .8, y, z - width * .3), (x + width * .8, y, .5), (x + width * .95, y, .1), (x + width * 1.4, y, .06)], .11, 'rubber'),
            *(part('box', (.3, length * .8, z - width * .35), (x + s * width * .3, y, (z - width * .35) / 2), 'dark_steel', bevel=.02) for s in (-1, 1))]


def lamp_post(x, y, height=6.0, watts=500):
    return [tube([(x, y, 0), (x, y, height - .4), (x, y - .15, height - .1), (x, y - .9, height)], .13, 'dark_steel'),
            part('cylinder', (.4, .4, .3), (x, y, .15), 'concrete'),
            part('box', (.34, .7, .12), (x, y - 1.1, height), 'dark_steel', bevel=.03), part('box', (.26, .56, .04), (x, y - 1.1, height - .07), 'lamp', light=watts)]


# props -------------------------------------------------------------------------------------
# Each returns (width along X, parts). They stand on z = 0, centred on x = 0, and face -Y, towards the camera.

def wind_turbine():
    blades = [group((0, 0, 0), [part('blade', (1.75, .62, 15.2), (0, 0, .6), 'white_paint')], rotate=[0, a, 0]) for a in (0, 120, 240)]
    hub = [part('sphere', (1.9, 2.6, 1.9), (0, 0, 0), 'white_paint'),
           *(group((0, 0, 0), [part('cylinder', (.78, .78, .5), (0, 0, .85), 'steel')], rotate=[0, a, 0]) for a in (0, 120, 240))]
    taper = lambda z: 2.2 - .9 * (z - .6) / 26.6
    seams = [part('ring', (taper(z) + .05, taper(z) + .05, .09), (0, 0, z), 'white_paint', hole=.8, bevel=.02) for z in (9.4, 18.3)]
    door = [part('box', (.8, .3, 1.9), (0, -1.02, 2.5), 'dark_steel', bevel=.05), part('box', (.7, .3, 1.7), (0, -1.05, 2.5), 'white_paint', bevel=.03),
            *(part('box', (1.3, .32, .1), (0, -1.45 - .32 * k, 1.45 - .28 * k), 'steel') for k in range(5)),
            *(tube([(x, -1.1, 2.5), (x, -1.5, 2.5), (x, -2.8, 1.3), (x, -2.8, .3)], .05, 'yellow_paint') for x in (-.65, .65))]
    top = [part('box', (2.1, 5.6, 2.1), (0, .9, 28.2), 'white_paint', bevel=.35), part('cylinder', (1.7, 1.7, .5), (0, 0, 27), 'dark_steel'),
           part('box', (1.7, .5, .9), (0, 3.2, 29.6), 'dark_steel', bevel=.05), tube([(.6, 2, 29.2), (.6, 2, 30.3)], .06, 'steel'),
           part('box', (.5, .08, .08), (.6, 2, 30.2), 'steel'), part('cylinder', (.22, .22, .3), (-.6, 2, 29.4), 'red_paint'),
           part('cylinder', (1.5, 1.5, .5), (0, -2, 28.2), 'dark_steel', rotate=[90, 0, 0])]
    return 18, [part('cylinder', (6, 6, .5), (0, 0, .25), 'concrete', bevel=.06), part('ring', (2.7, 2.7, .16), (0, 0, .58), 'steel', hole=.7),
                *(part('cylinder', (.11, .11, .16), (1.23 * math.cos(a), 1.23 * math.sin(a), .72), 'steel', sides=6)
                  for a in (math.tau * i / 24 for i in range(24))),
                part('cone', (2.2, 2.2, 26.6), (0, 0, 13.9), 'white_paint', top=1.3 / 2.2, sides=64), *seams, *door, *top,
                group((0, -3, 28.2), blades + hub, rotate=[-4, 0, 0], spin=[0, 11, 0])]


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
    parts = [part('box', (13.4, 7.6, .25), (0, 0, .12), 'concrete', bevel=.04)]
    for i in range(3):
        x = (i - 1) * 4.3
        parts += [part('box', (3.6, 6, 3), (x, 0, 2), 'white_paint', bevel=.05), part('box', (3.7, 6.1, .25), (x, 0, .4), 'dark_steel', bevel=.03),
                  part('box', (3.7, 6.1, .16), (x, 0, 3.52), 'dark_steel', bevel=.03)]
        for s in (-.88, .88):       # double doors with rods, hinges and an air grille
            parts += [part('box', (1.66, .08, 2.6), (x + s, -3.02, 2), 'white_paint', bevel=.03),
                      part('box', (1.2, .05, .8), (x + s, -3.07, 1.35), 'dark_steel'),
                      *(part('box', (1.2, .07, .035), (x + s, -3.09, 1.02 + .11 * k), 'steel', rotate=[35, 0, 0]) for k in range(7)),
                      tube([(x + s * .16, -3.1, .75), (x + s * .16, -3.1, 3.25)], .05, 'steel'),
                      part('box', (.1, .1, .3), (x + s * .3, -3.1, 2.1), 'dark_steel', bevel=.02),
                      *(part('box', (.12, .08, .2), (x + s * 1.93, -3.06, z), 'steel') for z in (1, 2, 3))]
        parts += [part('box', (.9, .05, .1), (x - .9, -3.08, 2.75), 'glow'), part('box', (.42, .03, .36), (x + .95, -3.08, 2.65), 'yellow_paint', bevel=.01),
                  *(part('box', (.07, .5, 2.7), (x + side * 1.81, y, 2), 'white_paint', bevel=.02) for side in (-1, 1) for y in (-2.4, -1.5, -.6, .3, 1.2, 2.1))]
        for y in (-1.6, 1.2):       # cooling fans on the roof
            parts += [part('ring', (1.5, 1.5, .4), (x, y, 3.8), 'dark_steel', hole=.86, bevel=.03), part('cylinder', (.3, .3, .3), (x, y, 3.8), 'steel'),
                      group((x, y, 3.82), [part('box', (1.25, .2, .03), (0, 0, 0), 'steel', rotate=[18, 0, a]) for a in (0, 60, 120)], spin=[0, 0, 90])]
        parts.append(tube([(x + 1.2, 3.1, 2.4), (x + 1.2, 3.4, 2.2), (x + 1.2, 3.5, .5)], .14, 'dark_steel'))
    return 14, [*parts, tube([(-6.4, 3.6, .4), (6.4, 3.6, .4)], .2, 'steel'), *lamp_post(-6.4, 3.4, 6, 700), *lamp_post(6.4, 3.4, 6, 700)]


def flywheel():
    axis = 3.9
    spokes = [group((0, 0, 0), [part('box', (.62, .16, 2.3), (0, 0, 1.6), 'dark_steel', bevel=.03), part('box', (.16, .62, 2.3), (0, 0, 1.6), 'dark_steel', bevel=.03),
                                part('box', (1.15, .5, .3), (0, 0, 2.55), 'dark_steel', bevel=.08)], rotate=[0, a, 0]) for a in range(0, 360, 60)]
    rim = [part('ring', (6.6, 6.6, 1.15), (0, 0, 0), 'steel', rotate=[90, 0, 0], hole=.82, bevel=.07, sides=128),
           *(part('ring', (6.2, 6.2, .1), (0, y, 0), 'dark_steel', rotate=[90, 0, 0], hole=.93, bevel=.02, sides=128) for y in (-.6, .6)),
           *bolts(36, 6, (0, -.66, 0), .13), part('box', (.42, .06, .62), (0, -.6, 3), 'red_paint', bevel=.02), part('box', (.42, .9, .04), (0, 0, 3.29), 'red_paint')]
    hub = [part('ring', (1.7, 1.7, .9), (0, 0, 0), 'copper', rotate=[90, 0, 0], hole=.4, bevel=.06), part('cylinder', (1.05, 1.05, 1.2), (0, 0, 0), 'dark_steel', rotate=[90, 0, 0]),
           *bolts(12, 1.4, (0, -.48, 0), .13), part('cylinder', (.5, .5, 5.2), (0, .6, 0), 'steel', rotate=[90, 0, 0]),
           *bolts(4, .28, (0, -2.02, 0), .07, 'dark_steel')]
    rotor = group((0, 0, axis), [*rim, *spokes, *hub], spin=[0, 24, 0])
    stands = []
    for y in (-1.45, 1.45):         # welded A-frames with bearing housings
        lean = math.degrees(math.atan2(1.15, axis - .9))
        stands += [part('box', (.42, .5, 3.3), (s * .85, y, .4 + 1.45), 'blue_paint', rotate=[0, -s * lean, 0], bevel=.03) for s in (-1, 1)]
        stands += [part('box', (1.9, .36, .26), (0, y, 1.5), 'blue_paint', bevel=.03), part('box', (3.4, .8, .14), (0, y, .52), 'blue_paint', bevel=.02),
                   part('ring', (1.3, 1.3, .62), (0, y, axis), 'blue_paint', rotate=[90, 0, 0], hole=.42, bevel=.05),
                   part('ring', (.92, .92, .74), (0, y, axis), 'steel', rotate=[90, 0, 0], hole=.58, bevel=.03), part('box', (1.5, .6, .3), (0, y, axis - .6), 'blue_paint', bevel=.04),
                   *bolts(8, 1.12, (0, y - .34, axis), .11), *(part('cylinder', (.16, .16, .16), (x, y - .25, .66), 'steel', sides=6) for x in (-1.5, -1.1, 1.1, 1.5))]
    cabinet = [part('box', (1.1, .8, 2.1), (3.5, 2.6, 1.45), 'white_paint', bevel=.03), part('box', (.95, .05, 1.9), (3.5, 2.19, 1.45), 'white_paint', bevel=.02),
               part('box', (.6, .03, .36), (3.5, 2.16, 2.1), 'glow'), *(part('cylinder', (.07, .07, .04), (3.3 + .14 * k, 2.16, 1.75), c, rotate=[90, 0, 0])
                                                                     for k, c in enumerate(('red_paint', 'green_paint', 'yellow_paint', 'white_paint')))]
    return 9, [part('box', (8.6, 7.4, .3), (0, 1, .15), 'concrete', bevel=.04), part('box', (4, 4.2, .2), (0, 0, .38), 'dark_steel', bevel=.03), *stands, rotor,
               part('ring', (1.15, 1.15, .5), (0, 2.05, axis), 'copper', rotate=[90, 0, 0], hole=.4, bevel=.04), *machine(0, 3.45, axis, 2.1, 2.2), *cabinet,
               *railing((-4.1, -1.2, .3), (-4.1, 4.4, .3)), *railing((-4.1, 4.4, .3), (4.1, 4.4, .3))]


def gears():
    module, axis = .16, 4.15

    def wheel(x, teeth, material, rpm, phase):
        size, width = module * (teeth + 2), .9
        inner = size * .8
        arms = 6 if teeth > 30 else 5
        web = [group((0, 0, 0), [part('box', (.2 * inner / 2, .26, inner * .4), (0, 0, inner * .29), material, bevel=.05)], rotate=[0, 360 * k / arms, 0]) for k in range(arms)]
        return group((x, 0, axis), [part('gear', (size, size, width), (0, 0, 0), 'steel', rotate=[90, 0, 0], teeth=teeth, hole=.8, bevel=.03), *web,
                                    part('ring', (inner * 1.02, inner * 1.02, .5), (0, 0, 0), material, rotate=[90, 0, 0], hole=.86, bevel=.05, sides=96),
                                    part('ring', (1.3, 1.3, 1.1), (0, 0, 0), material, rotate=[90, 0, 0], hole=.4, bevel=.06), *bolts(8, .98, (0, -.58, 0), .11),
                                    part('cylinder', (.55, .55, 3), (0, .55, 0), 'steel', rotate=[90, 0, 0]), part('box', (.13, .1, .3), (0, -.95, .2), 'dark_steel')],
                     rotate=[0, phase, 0], spin=[0, rpm, 0])
    big, small = 40, 24
    x0 = -1.95
    x1 = x0 + module * (big + small) / 2
    plate = [part('box', (9.2, .35, 6.6), (.1, 1.25, 3.9), 'green_paint', bevel=.12), *(part('box', (.2, .5, 6.4), (x, 1.6, 3.9), 'green_paint') for x in (-4.2, -1.95, 1, 3.17, 4.4)),
             *(part('cylinder', (.16, .16, .14), (x, 1.03, z), 'steel', rotate=[90, 0, 0], sides=6) for x in (-4.2, -2.6, -1, .6, 2.2, 4.4) for z in (.95, 6.9))]
    bearings = [p for x in (x0, x1) for p in (part('ring', (1.7, 1.7, .4), (x, .98, axis), 'green_paint', rotate=[90, 0, 0], hole=.34, bevel=.05), *bolts(8, 1.4, (x, .75, axis), .12))]
    oil = [tube([(x1, .95, .7), (x1, .95, 1.4)], .1, 'copper'), tube([(4.5, .9, .7), (4.5, .9, 6.6), (4.2, .9, 6.95), (.4, .7, 6.95), (.25, .3, 6.9), (.25, .1, 6.6)], .1, 'copper'),
           part('cylinder', (.42, .42, .16), (4.5, .85, 3.1), 'white_paint', rotate=[90, 0, 0]), part('ring', (.5, .5, .2), (4.5, .85, 3.1), 'dark_steel', rotate=[90, 0, 0], hole=.8)]
    return 10.4, [part('box', (10.4, 6, .3), (0, 1.6, .15), 'concrete', bevel=.04), part('box', (9.8, 2.6, .35), (0, .9, .47), 'dark_steel', bevel=.05),
                  *(part('cylinder', (.2, .2, .2), (x, -.25, .7), 'steel', sides=6) for x in (-4.6, -2.3, 0, 2.3, 4.6)), *plate, *bearings, *oil,
                  *machine(x1, 3.1, axis, 1.9, 2.2, 'blue_paint'), wheel(x0, big, 'red_paint', 6, 0), wheel(x1, small, 'yellow_paint', -10, 180 / small)]


def turbine():
    axis, seat = 4.2, lambda z: z / 2
    runner = [group((0, 0, 0), [part('blade', (1.25, .3, 1.75), (0, 0, .62), 'copper', twist=42)], rotate=[0, a, 0]) for a in range(0, 360, 40)]
    gates = [group((0, 0, axis), [part('box', (.1, .5, .62), (0, -.1, 2.72), 'steel', rotate=[0, 0, 35], bevel=.02), part('cylinder', (.16, .16, .16), (0, -.72, 2.78), 'steel', rotate=[90, 0, 0], sides=6)],
                   rotate=[0, a, 0]) for a in range(0, 360, 15)]
    casing = [part('torus', (8, 8, 1.35), (0, .15, axis), 'blue_paint', rotate=[90, 0, 0]),
              *(group((0, .15, axis), [part('ring', (1.52, 1.52, .1), (3.32, 0, 0), 'blue_paint', hole=.8, bevel=.02)], rotate=[0, a, 0]) for a in range(0, 360, 45)),
              part('ring', (6.5, 6.5, .22), (0, -.55, axis), 'steel', rotate=[90, 0, 0], hole=.87, bevel=.04, sides=128), *bolts(36, 6.1, (0, -.7, axis), .13, 'dark_steel'),
              part('ring', (5.2, 5.2, 1.3), (0, .3, axis), 'dark_steel', rotate=[90, 0, 0], hole=.93, bevel=.04, sides=96),
              tube([(0, .15, axis + 3.32), (2.2, .15, axis + 3.32), (4.3, .15, axis + 3.32)], 1.35, 'blue_paint'),
              *(part('ring', (1.95, 1.95, .16), (x, .15, axis + 3.32), 'steel', rotate=[0, 90, 0], hole=.7, bevel=.03) for x in (3.1, 3.3)),
              *(part('cylinder', (.14, .14, .5), (3.2, .15 + .83 * math.cos(a), axis + 3.32 + .83 * math.sin(a)), 'steel', rotate=[0, 90, 0], sides=6)
                for a in (math.tau * i / 12 for i in range(12)))]
    feet = [part('box', (1.3, 1.7, 1.3), (x, .2, seat(1.3) + .2), 'concrete', bevel=.06) for x in (-2.7, 2.7)]
    feet += [part('box', (1, 1.2, .5), (x, .2, 1.6), 'blue_paint', bevel=.05, rotate=[0, -math.copysign(35, x), 0]) for x in (-2.55, 2.55)]
    return 9.4, [part('box', (9.4, 8.6, .3), (0, 2.6, .15), 'concrete', bevel=.04), *feet, *casing, *gates,
                 group((0, 0, axis), [*runner, part('sphere', (1.6, 2.7, 1.6), (0, -.1, 0), 'steel'), part('ring', (1.63, 1.63, .1), (0, .1, 0), 'dark_steel', rotate=[90, 0, 0], hole=.9)], spin=[0, 20, 0]),
                 part('cylinder', (.6, .6, 3.4), (0, 2.2, axis), 'steel', rotate=[90, 0, 0]), part('ring', (1.3, 1.3, .5), (0, 2.6, axis), 'copper', rotate=[90, 0, 0], hole=.4, bevel=.04),
                 *machine(0, 4.9, axis, 3.2, 3.2), *railing((-4.5, 1.6, .3), (-4.5, 6.7, .3)), *railing((4.5, 1.6, .3), (4.5, 6.7, .3))]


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


def hall(clear, tall):
    """Machine hall that is open towards the camera: glazing on the sun side and in the back wall, columns, trusses, a crane."""
    left, right, back, front, top = -clear * 1.25 - 5, clear * 1.25 + 5, clear + 7, -clear * 1.15, max(12, tall * 1.45)
    wide, deep, sill, head = right - left, back - front, 1.4, top * .74
    middle = (left + right) / 2, (front + back) / 2
    parts = [part('box', (wide, .3, sill), (middle[0], back, sill / 2), 'concrete'), part('box', (wide, .25, top - head), (middle[0], back, (top + head) / 2), 'cladding'),
             part('box', (.3, deep, .8), (left, middle[1], .4), 'concrete'), part('box', (.25, deep, top - head), (left, middle[1], (top + head) / 2), 'cladding'),
             part('box', (.25, deep, top), (right, middle[1], top / 2), 'cladding'), part('box', (wide, deep, .25), (*middle, top + .1), 'cladding')]
    for k in range(round(wide / 1.6) + 1):          # window frames
        parts.append(part('box', (.09, .16, head - sill), (left + wide * k / round(wide / 1.6), back, (head + sill) / 2), 'dark_steel'))
    for k in range(round(deep / 2.4) + 1):
        parts.append(part('box', (.16, .1, head - .8), (left, front + deep * k / round(deep / 2.4), (head + .8) / 2), 'dark_steel'))
    for k in range(1, 4):
        parts += [part('box', (wide, .12, .08), (middle[0], back, sill + (head - sill) * k / 4), 'dark_steel'),
                  part('box', (.12, deep, .08), (left, middle[1], .8 + (head - .8) * k / 4), 'dark_steel')]
    bays = round(deep / 6.5)
    panels = round(wide / 2.4)
    for k in range(bays + 1):
        y = back - .6 - (deep - .8) * k / bays
        for x in (left + .5, right - .5):           # H-section columns
            parts += [part('box', (.42, .05, top), (x, y + s * .22, top / 2), 'green_paint') for s in (-1, 1)] + [part('box', (.04, .42, top), (x, y, top / 2), 'green_paint')]
        parts += [part('box', (wide, .24, .24), (middle[0], y, z), 'green_paint') for z in (top - .1, top - 1.6)]
        for i in range(panels):                     # truss diagonals
            step = wide / panels
            parts.append(part('box', (math.hypot(step, 1.5), .11, .11), (left + step * (i + .5), y, top - .85), 'green_paint',
                              rotate=[0, math.degrees(math.atan2(1.5, step)) * (-1) ** i, 0]))
    for x in (left + 1.1, right - 1.1):
        parts.append(part('box', (.3, deep, .55), (x, middle[1], top - 2.3), 'yellow_paint'))
    y = back - 3.4                                  # overhead crane
    parts += [part('box', (wide - 2, .45, .9), (middle[0], y + s, top - 2.5), 'yellow_paint', bevel=.03) for s in (-.8, .8)]
    parts += [part('box', (1.8, 2.2, .7), (right * .45, y, top - 1.9), 'dark_steel', bevel=.05), tube([(right * .45, y, top - 2.2), (right * .45, y, top - 4.4)], .07, 'dark_steel'),
              part('box', (.5, .3, .6), (right * .45, y, top - 4.6), 'yellow_paint', bevel=.06), part('torus', (.5, .5, .12), (right * .45, y, top - 5.05), 'steel', rotate=[90, 0, 0])]
    for x in (left * .5, 0, right * .5):            # lamps
        for y in (back - 5.5, back - 5.5 - deep * .4):
            parts += [part('box', (.7, 2.2, .14), (x, y, top - 2), 'dark_steel'), part('box', (.56, 2, .04), (x, y, top - 2.09), 'lamp', light=900),
                      tube([(x, y, top - 2), (x, y, top - .4)], .04, 'dark_steel')]
    for k in range(7):                              # switchgear along the back wall
        x = left + 3 + k * 1.05
        parts += [part('box', (1, .8, 2.3), (x, back - .8, 1.25), 'white_paint', bevel=.03), part('box', (.55, .04, .3), (x, back - 1.21, 1.9), 'glow' if k % 3 == 0 else 'dark_steel'),
                  part('box', (.05, .06, .3), (x + .38, back - 1.22, 1.3), 'dark_steel')]
    parts += [tube([(left + .5, back - .35, z), (right - .5, back - .35, z)], w, m) for z, w, m in ((3.1, .28, 'steel'), (3.6, .2, 'copper'))]
    x = right - 4                                   # crates, barrels, cable drum
    parts += [part('box', (1.5, 1.2, 1), (x, back - 2.2, .5), 'wood'), part('box', (1.2, 1, .8), (x + .1, back - 2.2, 1.4), 'wood', rotate=[0, 0, 9]),
              *(part('cylinder', (.62, .62, .92), (x - 1.8 - .7 * (i % 2), back - 2.2 - .66 * (i // 2), .46), 'blue_paint') for i in range(3)),
              part('cylinder', (1.7, 1.7, .1), (x - 4.4, back - 2.6, .86), 'wood', rotate=[90, 0, 0]), part('cylinder', (1.7, 1.7, .1), (x - 4.4, back - 1.7, .86), 'wood', rotate=[90, 0, 0]),
              part('cylinder', (1.3, 1.3, .8), (x - 4.4, back - 2.15, .86), 'rubber', rotate=[90, 0, 0])]
    rng = random.Random('hall')                     # trees behind the windows
    for i in range(90):
        h = rng.uniform(6, 12)
        parts.append(part('tree', (h * .45, h * .45, h), (rng.uniform(left - 40, right + 40), back + rng.uniform(22, 80), -.1), 'leaf', kind=i % 5))
    edge = clear * .95 + 1.5                        # floor markings
    parts += [part('box', (edge * 2, .12, .006), (0, y, .012), 'yellow_paint') for y in (-edge * .62, back - 3.2)]
    parts += [part('box', (.12, back - 3.2 + edge * .62, .006), (s * edge, (back - 3.2 - edge * .62) / 2, .012), 'yellow_paint') for s in (-1, 1)]
    return parts


def backdrop(name, clear, tall=8.0):
    """Scenery behind and beside a circle of radius clear, for subjects of height tall. The same every time."""
    if name == 'hall':
        return hall(clear, tall)
    rng, parts = random.Random(name), []
    if name == 'city':
        for i in range(90):
            x, y = rng.uniform(-260, 260), clear + rng.uniform(60, 240)
            w, d, h = rng.uniform(10, 22), rng.uniform(10, 22), rng.uniform(12, 55) * (1.6 if abs(x) < 80 else 1)
            parts.append(part('box', (w, d, h), (x, y, h / 2), 'concrete' if i % 3 else 'glass'))
            parts += [part('box', (w * .8, .3, 1), (x, y - d / 2 - .1, z), 'lit_window') for z in range(5, int(h) - 2, 9) if rng.random() < .6]
    elif name == 'trees':
        for i in range(620):        # a dense edge of the wood, thinner towards the camera
            angle, r, h = rng.uniform(-.15, math.pi + .15), clear + 14 + 190 * rng.random() ** 1.2, rng.uniform(7, 15)
            x, y, w = r * math.cos(angle), r * math.sin(angle), h * rng.uniform(.38, .5)
            parts.append(part('tree', (w, w, h), (x, y, -.1), 'leaf', rotate=[0, 0, rng.uniform(0, 360)], kind=i % 5))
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
            for key, low, high in (('sides', 3, 128), ('teeth', 6, 120), ('kind', 0, 4)):
                _need(type(o.get(key, low)) is int and low <= o.get(key, low) <= high, f'{key} must be a whole number from {low} to {high}')
            for key, low, high in (('hole', .05, .98), ('twist', -90, 90), ('light', 0, 5000)):
                _need(type(o.get(key, low)) in (int, float) and low <= o.get(key, low) <= high, f'{key} must be a number from {low} to {high}')
            path = o.get('path', [[0, 0, 0], [0, 0, 1]])
            _need(isinstance(path, list) and 2 <= len(path) <= 64 and (o['shape'] == 'tube') == ('path' in o), 'a tube, and nothing else, needs a path of 2 to 64 points')
            for point in path:
                _vector(point, 'path point')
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
