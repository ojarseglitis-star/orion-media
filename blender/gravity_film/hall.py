"""Generator hall: drum, gearbox and generator. The shaft position and drum radius match physics.py."""

import math, random
import bpy
from mathutils import Vector
import physics as P, scene as S, people

FLOOR, X0, X1, Y, TOP = 3.0, 41.0, 62.0, 10.0, 14.0


def rope_wraps(n, p):
    """Wound ropes: one turn every 7.5 cm, with lighter wear stripes that turn with the drum."""
    s = n.new('ShaderNodeSeparateXYZ', Vector=p)
    w = n.math('ABSOLUTE', n.math('SUBTRACT', n.math('FRACT', n.math('DIVIDE', s.outputs[1], 0.075)), 0.5))
    a = n.noise(p, 1.6, 4, 0.6, (1, 6, 1))
    c = n.mix(a, (0.05, 0.046, 0.042), (0.30, 0.285, 0.265))
    c = n.mix(n.ramp(w, 0.30, 0.5), c, (0.012, 0.011, 0.010))
    return S.bsdf(n, c, 0.38, 0.75, n.ramp(w, 0.5, 0.1), 0.02)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    S.set_look('gold')
    M = S.materials()
    M['wraps'] = S.material('wraps', rope_wraps)
    S.world()
    S.sun()
    M['green'] = S.material('green', S.painted((0.045, 0.13, 0.10), 0.5))
    M['floor'] = S.material(
        'floor',
        lambda n, p: S.bsdf(
            n,
            n.mix(n.noise(p, 0.9, 6, 0.65), (0.10, 0.10, 0.098), (0.21, 0.205, 0.195)),
            n.ramp(n.noise(p, 0.5, 5), 0.35, 0.65, 0.12, 0.5),
            0,
            n.noise(p, 9, 4),
            0.002,
        ),
    )
    m = S.Mesh()
    cx = (X0 + X1) / 2
    m.box((cx, 0, FLOOR - 0.2), (X1 - X0, 2 * Y, 0.4), M['floor'])
    m.box((cx + 1.8, 0, TOP + 0.15), (X1 - X0 - 3.6, 2 * Y, 0.3), M['clad'])
    m.box((X0 + 1.8, 0, TOP + 0.15), (3.6, 0.0001, 0.0001), M['clad'])
    for s in (-1, 1):
        m.box((X0 + 1.8, s * (Y / 2 + 1.5), TOP + 0.15), (3.6, Y - 3, 0.3), M['clad'])  # gap in the roof for the ropes

    def wall(a, b, z0, z1):
        S.corrugated(m, a, b, z0, z1, M['clad'])

    wall((X1, -Y), (X1, Y), FLOOR, TOP)
    wall((X1, Y), (X0, Y), FLOOR, TOP)
    wall((X0, -Y), (X1, -Y), FLOOR, TOP)
    wall((X0, Y), (X0, -Y), FLOOR, 4.6)
    wall((X0, Y), (X0, -Y), 12.2, TOP)
    for k in range(9):  # glazed wall on the sun side: frames that let the light in
        y = -Y + k * 2.5
        m.box((X0, y, 8.4), (0.28, 0.22, 7.8), M['steel'])
    for z in (6.5, 8.4, 10.3):
        m.box((X0, 0, z), (0.16, 2 * Y, 0.12), M['steel'])
    for x in (44.5, 49.5, 54.5, 59.5):  # columns and trusses
        for s in (-1, 1):
            m.beam((x, s * (Y - 0.35), FLOOR), (x, s * (Y - 0.35), TOP), 0.4, M['steel'])
        m.beam((x, -Y, TOP - 0.4), (x, Y, TOP - 0.4), 0.35, M['steel'], 0.5)
        m.beam((x, -Y, TOP - 1.7), (x, Y, TOP - 1.7), 0.25, M['steel'])
        for k in range(8):
            m.beam(
                (x, -Y + k * 2.5, TOP - (1.7 if k % 2 else 0.4)),
                (x, -Y + (k + 1) * 2.5, TOP - (0.4 if k % 2 else 1.7)),
                0.14,
                M['brace'],
            )
    for s in (-1, 1):
        m.beam((X0, s * (Y - 1), 11.4), (X1, s * (Y - 1), 11.4), 0.4, M['orange'], 0.6)
    # foundations and bearings
    for y in (-3.5, 3.5):
        m.box((P.DRUM_X, y, FLOOR + 1.0), (2.6, 1.1, 2.0), M['conc'])
        m.box((P.DRUM_X, y, FLOOR + 2.55), (1.9, 0.8, 1.1), M['orange'])
        m.tube([(P.DRUM_X, y - 0.5, P.DRUM_Z), (P.DRUM_X, y + 0.5, P.DRUM_Z)], 0.75, M['orange'], 40)
        for k in range(10):
            a = k * math.tau / 10
            e = (P.DRUM_X + 0.6 * math.cos(a), P.DRUM_Z + 0.6 * math.sin(a))
            m.tube([(e[0], y - 0.55, e[1]), (e[0], y + 0.55, e[1])], 0.045, M['galv'], 6)
    m.box((P.DRUM_X, 5.3, FLOOR + 0.9), (3.4, 1.9, 1.8), M['conc'])
    m.box((P.DRUM_X, 5.3, P.DRUM_Z), (2.9, 1.5, 2.5), M['green'])  # gearbox
    for x in (-1.1, 1.1):
        for z in (-0.9, 0, 0.9):
            m.box((P.DRUM_X + x * 1.34, 5.3, P.DRUM_Z + z), (0.12, 1.6, 0.12), M['green'])
    m.box((P.DRUM_X, 8.2, FLOOR + 0.75), (3.6, 3.0, 1.5), M['conc'])
    m.tube([(P.DRUM_X, 7.0, P.DRUM_Z), (P.DRUM_X, 9.5, P.DRUM_Z)], 1.35, M['green'], 64)
    for k in range(36):
        a = k * math.tau / 36
        v = Vector((math.cos(a), 0, math.sin(a)))
        m.box(
            Vector((P.DRUM_X, 8.25, P.DRUM_Z)) + v * 1.42, (0.16, 2.1, 0.03), M['green'], S.Matrix.Rotation(-a, 3, 'Y')
        )
    m.box((P.DRUM_X + 1.5, 8.2, P.DRUM_Z + 0.6), (0.7, 1.2, 1.0), M['steel'])
    for j in range(4):
        m.tube(
            [
                (P.DRUM_X + 1.7, 7.8 + j * 0.25, P.DRUM_Z + 0.2),
                (P.DRUM_X + 1.9, 7.8 + j * 0.25, FLOOR + 0.3),
                (P.DRUM_X + 5, 7.8 + j * 0.25, FLOOR + 0.12),
                (X1 - 0.5, 7.8 + j * 0.25, FLOOR + 0.12),
            ],
            0.06,
            M['rubber'],
            8,
        )
    # railings, cabinets, brakes
    for a, b in (((46.2, -4.6), (53.6, -4.6)), ((53.6, -4.6), (53.6, 4.4)), ((46.2, -4.6), (46.2, 4.4))):
        m.rail((*a, FLOOR), (*b, FLOOR), M['hazard'] if False else M['orange'])
    for k in range(6):
        m.box((X1 - 0.6, -7.5 + k * 1.05, FLOOR + 1.1), (0.8, 1.0, 2.2), M['brace'])
        m.box((X1 - 1.02, -7.5 + k * 1.05, FLOOR + 1.75), (0.03, 0.5, 0.3), M['led'] if k % 3 == 0 else M['steel'])
    for y in (-2.95, 2.95):
        m.box((P.DRUM_X - 2.95, y, FLOOR + 1.4), (0.9, 0.5, 2.8), M['orange'])
    m.obj('hall')
    # drum
    d = S.Mesh()
    r = P.DRUM_R - P.ROPE_D / 2
    d.lathe([(r, -2.45), (r, 2.45), (r - 0.3, 2.45), (r - 0.3, -2.45)], M['wraps'], 128)
    for s in (-1, 1):
        d.lathe([(r + 0.45, s * 2.45), (r + 0.45, s * 2.62), (0.35, s * 2.62), (0.35, s * 2.45)], M['orange'], 96)
        d.lathe([(r + 0.46, s * 2.62), (r + 0.46, s * 2.70), (r + 0.05, s * 2.70), (r + 0.05, s * 2.62)], M['worn'], 96)
        for k in range(10):
            a = k * math.tau / 10
            v = Vector((math.cos(a), 0, math.sin(a)))
            d.beam(
                v * 0.5 + Vector((0, s * 2.68, 0)),
                v * (r - 0.1) + Vector((0, s * 2.68, 0)),
                0.22,
                M['orange'],
                0.16,
                up=(0, 1, 0),
            )
        for k in range(30):
            a = k * math.tau / 30
            v = Vector((math.cos(a), 0, math.sin(a))) * (r + 0.26)
            d.tube([v + Vector((0, s * 2.70, 0)), v + Vector((0, s * 2.74, 0))], 0.04, M['galv'], 6)
    d.lathe([(0.35, -4.2), (0.35, 4.6), (0.01, 4.6), (0.01, -4.2)], M['worn'], 40)
    o = d.obj('drum', True)
    o.location = (P.DRUM_X, 0, P.DRUM_Z)
    S.drive(o, 'rotation_euler', "-%s/%g" % (P.drop_expr(), P.DRUM_R), 1)
    q = S.Mesh()
    q.lathe([(0.55, 6.15), (0.55, 6.85), (0.01, 6.85), (0.01, 6.15)], M['worn'], 40)
    q.box((0, 6.5, 0.5), (0.22, 0.72, 0.16), M['hazard'])
    o = q.obj('coupling', True)
    o.location = (P.DRUM_X, 0, P.DRUM_Z)
    S.drive(o, 'rotation_euler', "-5*%s/%g" % (P.drop_expr(), P.DRUM_R), 1)
    # ropes from the roof gap to the drum
    a, ps, pd = P.rope_tangents()
    for y in S.rope_ys():
        t = S.Mesh()
        path = [Vector((ps[0], y, ps[1])), Vector((pd[0], y, pd[1]))]
        t.tube(path, P.ROPE_D / 2, M['rope'], 12)
        o = t.obj('rope', True)
        L = (path[1] - path[0]).length
        arc0 = 1 + P.SHEAVE_R * abs(a - math.pi)
        o.data.attributes.new('arc', 'FLOAT', 'POINT').data.foreach_set('value', [arc0] * 12 + [arc0 + L] * 12)
    mats = [M['skin'], M['wear1'], M['boot'], M['glove'], M['helmet']]
    people.add(
        'worker_hall',
        [
            {**people.STAND, 'head': [('x', -8)]},
            {**people.STAND, **people.arms((8, 20), (4, 12)), 'head': [('x', -12), ('z', 8)]},
        ],
        mats,
        (55.0, 3.2, FLOOR),
        -60,
        lambda k: ("0", ".5+.5*sin(%s*1.3)" % S.T)[k],
    )
    for x, y in ((47, -6), (57, -5), (52, 6), (58, 5)):
        g = S.Mesh()
        g.box((x, y, TOP - 2.0), (0.5, 1.6, 0.14), M['steel'])
        g.box((x, y, TOP - 2.08), (0.4, 1.5, 0.03), M['lampglow'])
        g.obj('hall_lamp')
        S.lamp(
            'SPOT', 'hall_light', (x, y, TOP - 2.2), 900, (1, 0.74, 0.48), 0.5, (x, y, 0), spot_size=2.5, spot_blend=0.8
        )
    S.lamp('AREA', 'sky_fill', (X0 + 0.4, 0, 8.4), 900, (0.55, 0.72, 1), 7, (50, 0, 6))
    u = "(frame-%d)/%d" % (P.SHOTS[1][0], P.SHOTS[1][1] - P.SHOTS[1][0])
    S.cam(
        'discharge_hall',
        24,
        2.8,
        ("59.6-1.6*%s" % u, "-7.6+.8*%s" % u, "5.0+.5*%s" % u),
        ("50.2", "1.6", "6.1"),
        bpy.data.objects['drum'],
    )
