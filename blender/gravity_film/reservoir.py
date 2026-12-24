"""Pumped storage landscape: upper reservoir on a hill, penstocks, power station and dam in the valley. Not a real place."""

import math, random
import bpy
from mathutils import Vector, noise
import scene as S

UP, RIM, CREST, WATER = (
    (70, 640),
    135,
    236,
    231,
)  # upper reservoir centre, radius, rim, water level (m); lower water = 0
DAM_X = 270


def smooth(x, a, b):
    t = max(0, min(1, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def ground(x, y):
    n = noise.fractal(Vector((x / 330, y / 330, 1.7)), 0.9, 2.1, 6)
    d = noise.fractal(Vector((x / 60, y / 60, 5)), 1, 2, 4)
    north, south = smooth(y + 45 * n, 40, 540), smooth(-y + 60 * n, 170, 620)
    floor = -16 - 38 * smooth(x, DAM_X + 5, DAM_X + 60)
    h = (
        floor
        + (222 - floor) * north
        + 150 * south
        + (n * 46 + d * 7) * (north * (1 - 0.75 * smooth(y, 430, 560)) + south + 0.12)
        + 120 * smooth(y, 860, 1500) * (0.6 + n)
        + 90 * smooth(-x, 420, 1100)
    )
    r = math.hypot(x - UP[0], y - UP[1])
    if r < RIM + 70:
        if r > RIM:
            h = max(h, CREST - (r - RIM - 5) * 0.5) if r > RIM + 5 else CREST
        else:
            h = CREST - min(24, (RIM - r) * 0.42)
    pw = math.hypot(x - 60, (y - 108) * 1.3)
    return h + (7 - h) * (1 - smooth(pw, 42, 75))  # power station yard


def water(n, p):
    a = n.noise(p, 0.10, 5, 0.6, (1, 0.55, 1))
    b = n.noise(p, 1.1, 3)
    return S.bsdf(n, (0.008, 0.028, 0.030), 0.05, 0, n.math('ADD', a, n.math('MULTIPLY', b, 0.12)), 0.10)


def land(n, p):
    g = n.new('ShaderNodeNewGeometry').outputs['Normal']
    steep = n.new('ShaderNodeSeparateXYZ', Vector=g).outputs[2]
    a, b, c = n.noise(p, 0.009, 5, 0.6), n.noise(p, 0.12, 5, 0.7), n.noise(p, 0.7, 4, 0.7)
    grass = n.mix(
        a, n.mix(b, (0.030, 0.040, 0.014), (0.075, 0.078, 0.030)), n.mix(b, (0.075, 0.062, 0.026), (0.15, 0.12, 0.058))
    )
    rock = n.mix(n.noise(p, 0.16, 7, 0.72, (1, 1, 2.6)), (0.045, 0.042, 0.040), (0.21, 0.195, 0.175))
    z = n.new('ShaderNodeSeparateXYZ', Vector=p).outputs[2]
    col = n.mix(
        n.ramp(n.math('ADD', steep, n.math('MULTIPLY', n.math('SUBTRACT', b, 0.5), 0.25)), 0.60, 0.73), rock, grass
    )
    shore = n.math('MULTIPLY', n.ramp(z, 1.5, 4.5, 1, 0), n.ramp(z, -4, -1))
    shore = n.math('MULTIPLY', shore, n.math('LESS_THAN', n.new('ShaderNodeSeparateXYZ', Vector=p).outputs[0], DAM_X))
    return S.bsdf(n, n.mix(shore, col, (0.22, 0.19, 0.15)), 0.92, 0, n.math('ADD', c, n.math('MULTIPLY', b, 4)), 0.8)


def lining(n, p):
    b = n.noise(p, 0.3, 5, 0.65)
    return S.bsdf(n, n.mix(b, (0.035, 0.036, 0.038), (0.075, 0.074, 0.072)), 0.75)


def build(look='gold'):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    S.set_look(look)
    S.LOOK = {**S.LOOK, 'exposure': S.LOOK['exposure'] + 0.5}
    S.HAZE = 0.13
    rnd = random.Random(8)
    M = S.materials()
    for k, f in dict(water=water, land=land, lining=lining, damc=S.concrete((0.36, 0.345, 0.315), 3.0)).items():
        M[k] = S.material(k, f)
    S.world()
    S.sun()
    m = S.Mesh()
    nx, ny = 420, 420
    X = lambda i: -1100 + 2400 * i / nx
    Y = lambda j: -640 + 2300 * j / ny
    vs = [(X(i), Y(j), ground(X(i), Y(j))) for j in range(ny + 1) for i in range(nx + 1)]
    m.add(vs, [], M['land'])
    w = nx + 1
    m.add(
        [],
        [
            (j * w + i - len(vs), j * w + i + 1 - len(vs), (j + 1) * w + i + 1 - len(vs), (j + 1) * w + i - len(vs))
            for j in range(ny)
            for i in range(nx)
        ],
        M['land'],
    )
    m.obj('land', True)
    ring = lambda r, z, k=160: [
        (UP[0] + r * math.cos(a * math.tau / k), UP[1] + r * math.sin(a * math.tau / k), z) for a in range(k)
    ]
    m = S.Mesh()
    q = 160
    prof = [
        (RIM + 9, CREST - 1.6),
        (RIM + 6, CREST + 0.5),
        (RIM, CREST + 0.5),
        (RIM - 50, CREST - 20),
    ]  # rim and asphalt lining
    m.add(
        [v for r, z in prof for v in ring(r, z)],
        [
            (i * q + a, i * q + (a + 1) % q, (i + 1) * q + (a + 1) % q, (i + 1) * q + a)
            for i in range(3)
            for a in range(q)
        ],
        M['lining'],
    )
    for a in range(q):
        b = a * math.tau / q
        m.box(
            (UP[0] + (RIM + 0.5) * math.cos(b), UP[1] + (RIM + 0.5) * math.sin(b), CREST + 1.0),
            (0.4, 5.4, 1.1),
            M['damc'],
            S.Matrix.Rotation(b, 3, 'Z'),
        )
    m.obj('upper_lining')
    m = S.Mesh()
    m.add(ring(RIM - (CREST - WATER) * 2.5, WATER), [tuple(range(q))], M['water'])
    m.add([(-1100, -640, 0), (DAM_X, -640, 0), (DAM_X, 700, 0), (-1100, 700, 0)], [(0, 1, 2, 3)], M['water'])
    m.obj('water')
    m = S.Mesh()
    m.box((UP[0], UP[1] - 96, CREST - 1), (11, 11, 14), M['damc'])
    m.box((UP[0], UP[1] - 96, CREST + 6.6), (13, 13, 1), M['steel'])
    m.box((UP[0], UP[1] - 118, CREST + 1.2), (3, 40, 0.8), M['damc'])  # water intake tower
    # dam with pilasters
    prof = [(-4, 6), (4, 6), (4, 0), (38, -62), (-4, -62)]
    y0, y1 = -330, 300
    m.add(
        [(DAM_X + x, y, z) for y in (y0, y1) for x, z in prof],
        [(k, (k + 1) % 5, 5 + (k + 1) % 5, 5 + k) for k in range(5)] + [(4, 3, 2, 1, 0), (5, 6, 7, 8, 9)],
        M['damc'],
    )
    for y in range(y0, y1, 15):
        m.box((DAM_X, y, 6.6), (8.6, 0.5, 1.2), M['damc'])
    for x in (-3.8, 3.8):
        m.rail((DAM_X + x, y0, 6), (DAM_X + x, y1, 6), M['galv'])
    for y in (-60, -30, 0):
        m.box((DAM_X - 3, y, 9), (9, 7, 7), M['damc'])
        m.box((DAM_X - 3, y, 12.8), (10.5, 8.4, 0.6), M['steel'])
    m.obj('dam')
    m = S.Mesh()  # penstocks down the slope
    for dx in (-9, 0, 9):
        ys = [118 + 5 * k for k in range(77)]
        pts = [Vector((60 + dx + (y - 118) * 0.02, y, ground(60 + dx, y) + 2.6)) for y in ys]
        for _ in range(12):
            pts = (
                [pts[0]]
                + [Vector((b.x, b.y, max(b.z, (a.z + c.z) / 2))) for a, b, c in zip(pts, pts[1:], pts[2:])]
                + [pts[-1]]
            )
        m.tube(pts, 2.2, M['galv'], 20)
        for p in pts[::4]:
            m.box((p.x, p.y, p.z - 2.6), (6, 2.2, 5), M['damc'])
    m.box((60, 96, 15), (74, 24, 17), M['clad'])
    m.box((60, 96, 24), (76, 26, 1.2), M['steel'])
    m.box((60, 83.9, 14), (64, 0.3, 6), M['window'])
    m.box((60, 80, 2), (90, 12, 11), M['damc'])
    for i in range(6):
        m.box((25 + i * 14, 83.6, 14), (0.7, 0.5, 7), M['steel'])
    for i in range(4):
        m.box((104 + 9 * (i % 2), 104 + 10 * (i // 2), 10), (6, 5, 6), M['brace'])
    for i in range(3):  # outgoing line supports
        x = 118 + 6 * i
        for y in (92, 122):
            m.beam((x, y, 7), (x, y, 24), 0.5, M['galv'])
        m.beam((x, 92, 24), (x, 122, 24), 0.5, M['galv'])
    m.obj('station', smooth=True)
    trees = S.tree_meshes(M)
    n = 0
    while n < 42000:
        x, y = rnd.uniform(-1000, 1150), rnd.uniform(-560, 1500)
        z = ground(x, y)
        if (
            z < 5
            or (x > DAM_X - 12 and abs(y) < 330 and z < 12)
            or math.hypot(x - UP[0], y - UP[1]) < RIM + 62
            or math.hypot(x - 62, (y - 105) * 1.2) < 72
            or (abs(x - 62) < 26 and 90 < y < 520)
        ):
            continue
        if noise.noise(Vector((x / 120, y / 120, 9))) < -0.24 + 0.3 * rnd.random() ** 3:
            continue
        o = bpy.data.objects.new('tree', trees[n % 4])
        s = rnd.uniform(9, 19)
        o.scale = (s, s, s * rnd.uniform(0.9, 1.25))
        o.rotation_euler.z = rnd.random() * 6
        o.location = (x, y, z - 0.4)
        bpy.context.scene.collection.objects.link(o)
        n += 1
    c = bpy.data.cameras.new('reservoir')
    o = bpy.data.objects.new('reservoir', c)
    bpy.context.scene.collection.objects.link(o)
    c.lens = 28
    c.clip_end = 9000
    u = "(frame-1)/330"
    loc, tgt = Vector((-250, -330, 480)), Vector((95, 300, 62))
    for i, d in enumerate((90, 30, 22)):
        S.drive(o, 'location', "%g+%g*%s" % (loc[i], d, u), i)
    o.rotation_euler = (tgt - loc).to_track_quat('-Z', 'Y').to_euler()
    return M
