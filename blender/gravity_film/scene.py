"""Gravity storage tower and yard. Everything is procedural except the body of the workers (people.py)."""

import math, random
import bpy
from mathutils import Vector, Matrix, noise
import physics as P, people

SUN_AZ = Vector((-0.95, -0.30, 0)).normalized()
HAZE = 1.0
LOOKS = {  # sun elevation (degrees), sun/moon power and colour, sky strength, cloud colour, lamp and dust strength, exposure
    'gold': dict(el=9, sun=8.5, sun_col=(1, 0.54, 0.25), sky=0.10, cloud=(1, 1, 1), lamps=1.0, dust=1.0, exposure=0.15),
    'dusk': dict(
        el=1.6,
        sun=3.2,
        sun_col=(1, 0.36, 0.12),
        sky=0.10,
        cloud=(0.55, 0.33, 0.30),
        lamps=1.3,
        dust=0.30,
        exposure=0.95,
    ),
    'night': dict(
        el=-3.6,
        sun=0.16,
        sun_col=(0.45, 0.62, 1),
        sky=0.10,
        cloud=(0.022, 0.028, 0.045),
        lamps=1.5,
        dust=0.03,
        exposure=2.25,
    ),
}


def set_look(name):
    global LOOK, SUN_EL, SUN_DIR, SKY
    LOOK = LOOKS[name]
    SUN_EL = math.radians(LOOK['el'])
    SKY = LOOK['sky']
    SUN_DIR = Vector((SUN_AZ.x * math.cos(SUN_EL), SUN_AZ.y * math.cos(SUN_EL), math.sin(SUN_EL)))


set_look('gold')
T = "((frame-1)/%d)" % P.FPS  # time in driver expressions


# ---------------------------------------------------------------- node helpers
class N:
    def __init__(s, tree):
        s.t = tree

    def new(s, kind, props=None, **inp):
        n = s.t.nodes.new(kind)
        for k, v in (props or {}).items():
            setattr(n, k, v)
        for k, v in inp.items():
            s.set(n, k, v)
        return n

    def set(s, n, k, v):
        i = n.inputs[int(k[1:])] if k[0] == '_' and k[1:].isdigit() else n.inputs[k.replace('_', ' ')]
        if isinstance(v, bpy.types.NodeSocket):
            s.t.links.new(v, i)
        else:
            i.default_value = v

    def math(s, op, a, b=0.0, c=0.0, clamp=False):
        return s.new('ShaderNodeMath', {'operation': op, 'use_clamp': clamp}, _0=a, _1=b, _2=c).outputs[0]

    def vm(s, op, a, b=(0, 0, 0)):
        n = s.new('ShaderNodeVectorMath', {'operation': op}, _0=a, _1=b)
        return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH') else n.outputs[0]

    def noise(s, vec, scale, detail=5, rough=0.55, stretch=None, dist=0.0):
        if stretch:
            vec = s.vm('MULTIPLY', vec, stretch)
        return s.new(
            'ShaderNodeTexNoise', Vector=vec, Scale=scale, Detail=detail, Roughness=rough, Distortion=dist
        ).outputs[0]

    def ramp(s, x, lo, hi, a=0.0, b=1.0):
        return s.new(
            'ShaderNodeMapRange', {'interpolation_type': 'SMOOTHSTEP'}, _0=x, _1=lo, _2=hi, _3=a, _4=b
        ).outputs[0]

    def mix(s, f, a, b):
        n = s.new('ShaderNodeMix', {'data_type': 'RGBA'})
        for i, v in ((0, f), (6, a), (7, b)):
            if isinstance(v, bpy.types.NodeSocket):
                s.t.links.new(v, n.inputs[i])
            else:
                n.inputs[i].default_value = v if i == 0 else (*v[:3], 1)
        return n.outputs[2]

    def sky(s, vec):
        return s.new(
            'ShaderNodeTexSky',
            {
                'sky_type': 'MULTIPLE_SCATTERING',
                'sun_disc': False,
                'sun_elevation': SUN_EL,
                'sun_rotation': math.atan2(SUN_AZ.x, SUN_AZ.y),
                'aerosol_density': 1.6,
                'altitude': 100,
            },
            Vector=vec,
        ).outputs[0]


def finish(m, n, shader):
    """Aerial perspective inside the material: no noise, and correct with depth of field and motion blur."""
    geo = n.new('ShaderNodeNewGeometry')
    d = n.vm('SCALE', geo.outputs['Incoming'])
    d.node.inputs['Scale'].default_value = -1
    sep = n.new('ShaderNodeSeparateXYZ', Vector=d)
    flat = n.new(
        'ShaderNodeCombineXYZ', X=sep.outputs[0], Y=sep.outputs[1], Z=n.math('MAXIMUM', sep.outputs[2], 0.035)
    ).outputs[0]
    glow = n.math('POWER', n.math('MAXIMUM', n.vm('DOT_PRODUCT', d, tuple(SUN_DIR)), 0), 6)
    dist = n.new('ShaderNodeCameraData').outputs['View Distance']
    z = n.new('ShaderNodeSeparateXYZ', Vector=geo.outputs['Position']).outputs[2]
    k = n.ramp(z, 0, 160, HAZE / 850, HAZE / 1500)
    f = n.math('SUBTRACT', 1, n.math('EXPONENT', n.math('MULTIPLY', n.math('MULTIPLY', dist, k), -1)))
    f = n.math('MULTIPLY', f, n.new('ShaderNodeLightPath').outputs['Is Camera Ray'])
    em = n.new(
        'ShaderNodeEmission',
        Color=n.vm('MULTIPLY', n.sky(flat), (1.14, 0.97, 0.98)),
        Strength=n.math('MULTIPLY', SKY, n.math('ADD', 0.75, n.math('MULTIPLY', glow, 0.8))),
    )
    mx = n.new('ShaderNodeMixShader', _0=f, _1=shader, _2=em.outputs[0])
    n.new('ShaderNodeOutputMaterial', Surface=mx.outputs[0])
    m.cycles.emission_sampling = 'NONE'


def material(name, fn):
    m = bpy.data.materials.new(name)
    m.node_tree.nodes.clear()
    n = N(m.node_tree)
    tc = n.new('ShaderNodeTexCoord').outputs['Object']
    if name in ('dust', 'puff'):
        n.new('ShaderNodeOutputMaterial', Surface=fn(n, tc))
        m.cycles.emission_sampling = 'NONE'  # haze already has its own colour
    else:
        finish(m, n, fn(n, tc))
    return m


def bsdf(n, col, rough, metal=0.0, height=None, bump=0.02, **kw):
    if height is not None:
        kw['Normal'] = n.new('ShaderNodeBump', Height=height, Distance=bump, Strength=0.8).outputs[0]
    if not isinstance(col, bpy.types.NodeSocket):
        col = (*col[:3], 1)
    return n.new('ShaderNodeBsdfPrincipled', Base_Color=col, Roughness=rough, Metallic=metal, **kw).outputs[0]


def painted(col, wear=0.5):
    def f(n, p):
        big, fine = n.noise(p, 0.35, 2), n.noise(p, 3.5, 6, 0.68)
        streak = n.noise(p, 2.2, 5, 0.6, (1, 1, 0.07))
        rust = n.ramp(
            n.math('ADD', n.math('MULTIPLY', fine, 0.6), n.math('MULTIPLY', streak, 0.5)), 0.64 - 0.05 * wear, 0.70
        )
        dirt = n.ramp(streak, 0.42, 0.7)
        c = n.mix(
            n.math('MULTIPLY', dirt, 0.55),
            n.mix(big, [x * 0.75 for x in col], [min(1, x * 1.2) for x in col]),
            (0.045, 0.038, 0.03),
        )
        d = edge_distance(n)
        chip = n.math(
            'MULTIPLY',
            n.ramp(
                n.math(
                    'DIVIDE', d, n.math('MULTIPLY', n.ramp(n.noise(p, 6, 4, 0.75), 0.44, 0.72), 0.05 * wear + 0.012)
                ),
                0.55,
                1,
                1,
                0,
            ),
            n.ramp(fine, 0.38, 0.52),
        )
        run = n.math(
            'MULTIPLY',
            n.ramp(n.noise(p, 3.1, 4, 0.55, (1, 1, 0.045)), 0.56, 0.70),
            n.ramp(n.noise(p, 0.55, 3), 0.42, 0.62),
        )  # rust runs
        c = n.mix(n.math('MULTIPLY', run, 0.55 * min(1, wear + 0.3)), c, (0.13, 0.05, 0.02))
        c = n.mix(rust, c, n.mix(fine, (0.10, 0.032, 0.012), (0.24, 0.085, 0.028)))
        c = n.mix(chip, c, n.mix(n.ramp(fine, 0.5, 0.62), (0.20, 0.19, 0.18), (0.15, 0.058, 0.022)))
        round_ = n.math('MULTIPLY', n.ramp(d, 0, 0.014), 2.2)  # rounded edge for highlights
        peel = n.math('ADD', n.math('MULTIPLY', n.noise(p, 45, 2), 0.25), n.math('MULTIPLY', fine, 0.8))
        r = n.math('ADD', n.ramp(rust, 0, 1, 0.34, 0.85), n.math('MULTIPLY', n.math('SUBTRACT', streak, 0.5), 0.5))
        return bsdf(n, c, r, n.math('MULTIPLY', chip, 0.5), n.math('ADD', peel, round_), 0.004)

    return f


def edge_distance(n):
    a = n.new('ShaderNodeAttribute', {'attribute_name': 'edge'})
    s = n.new('ShaderNodeSeparateXYZ', Vector=a.outputs['Color'])
    u, v, w, h = *s.outputs[:3], a.outputs['Alpha']
    return n.math(
        'MINIMUM', n.math('MINIMUM', u, n.math('SUBTRACT', w, u)), n.math('MINIMUM', v, n.math('SUBTRACT', h, v))
    )


def worn_steel(n, p):
    f = n.noise(p, 7, 5, 0.65)
    return bsdf(n, n.mix(f, (0.10, 0.095, 0.09), (0.42, 0.41, 0.39)), n.ramp(f, 0.3, 0.7, 0.2, 0.5), 0.9, f, 0.002)


def grease(n, p):
    return bsdf(n, (0.012, 0.010, 0.008), 0.22)


def concrete(col=(0.30, 0.285, 0.26), joints=1.75):
    def f(n, p):
        big, mid, fine = n.noise(p, 0.5, 3), n.noise(p, 3, 5, 0.65), n.noise(p, 28, 3, 0.7)
        streak = n.noise(p, 1.6, 6, 0.62, (1, 1, 0.06))
        c = n.mix(mid, [x * 0.62 for x in col], [x * 1.25 for x in col])
        c = n.mix(n.ramp(streak, 0.5, 0.74, 0, 0.7), c, (0.055, 0.046, 0.038))
        c = n.mix(n.ramp(big, 0.55, 0.75, 0, 0.35), c, (0.40, 0.38, 0.34))
        z = n.new('ShaderNodeSeparateXYZ', Vector=p).outputs[2]
        j = n.math('ABSOLUTE', n.math('SUBTRACT', n.math('FRACT', n.math('DIVIDE', z, joints)), 0.5))
        line = n.ramp(j, 0.0, 0.008, 1, 0)
        q = n.vm('SUBTRACT', n.vm('FRACTION', n.vm('SCALE', p)), (0.5, 0.5, 0.5))
        q.node.inputs[0].links[0].from_node.inputs[0].links[0].from_node.inputs['Scale'].default_value = 0.8
        qs = n.new('ShaderNodeSeparateXYZ', Vector=n.vm('ABSOLUTE', q))
        line = n.math(
            'MAXIMUM',
            line,
            n.math('MAXIMUM', n.ramp(qs.outputs[0], 0, 0.005, 1, 0), n.ramp(qs.outputs[1], 0, 0.005, 1, 0)),
        )
        stain = n.math(
            'MULTIPLY', n.ramp(n.noise(p, 1.1, 6, 0.66), 0.54, 0.66), n.ramp(n.noise(p, 8, 5, 0.7), 0.35, 0.6)
        )
        c = n.mix(n.math('MULTIPLY', line, 0.7), c, (0.03, 0.027, 0.024))
        c = n.mix(n.math('MULTIPLY', stain, 0.6), c, (0.085, 0.06, 0.04))
        d = edge_distance(n)
        broken = n.ramp(
            n.math('DIVIDE', d, n.math('MULTIPLY', n.ramp(n.noise(p, 5, 5, 0.7), 0.45, 0.7), 0.09)), 0.6, 1, 1, 0
        )
        c = n.mix(n.math('MULTIPLY', broken, 0.8), c, (0.42, 0.39, 0.35))
        pores = n.ramp(fine, 0.30, 0.38, 1, 0)
        h = n.math(
            'SUBTRACT',
            n.math('ADD', n.math('MULTIPLY', mid, 0.5), n.math('MULTIPLY', fine, 0.22)),
            n.math('ADD', line, n.math('MULTIPLY', pores, 0.5)),
        )
        return bsdf(n, c, 0.82, 0, h, 0.02)

    return f


def hazard(n, p):
    s = n.new('ShaderNodeSeparateXYZ', Vector=p)
    u = n.math('ADD', n.math('ADD', s.outputs[0], s.outputs[1]), s.outputs[2])
    st = n.math('GREATER_THAN', n.math('FRACT', n.math('MULTIPLY', u, 0.9)), 0.5)
    fine, streak = n.noise(p, 5, 7, 0.7), n.noise(p, 2.5, 5, 0.6, (1, 1, 0.08))
    c = n.mix(st, (0.62, 0.33, 0.015), (0.018, 0.018, 0.018))
    c = n.mix(n.ramp(streak, 0.45, 0.75, 0, 0.6), c, (0.05, 0.04, 0.03))
    c = n.mix(n.ramp(fine, 0.60, 0.66), c, (0.13, 0.05, 0.02))
    d = edge_distance(n)
    chip = n.ramp(
        n.math('DIVIDE', d, n.math('MULTIPLY', n.ramp(n.noise(p, 6, 6, 0.72), 0.42, 0.7), 0.08)), 0.55, 1, 1, 0
    )
    c = n.mix(chip, c, (0.17, 0.13, 0.11))
    return bsdf(n, c, n.ramp(fine, 0.4, 0.7, 0.38, 0.8), 0, fine, 0.003)


def ground(n, p):
    big, mid, fine = n.noise(p, 0.055, 5, 0.55), n.noise(p, 0.7, 7, 0.62), n.noise(p, 16, 5, 0.7)
    wet = n.ramp(n.math('ADD', big, n.math('MULTIPLY', mid, 0.22)), 0.575, 0.66)  # 1 = puddle
    damp = n.ramp(n.math('ADD', big, n.math('MULTIPLY', mid, 0.22)), 0.46, 0.60)
    c = n.mix(mid, (0.075, 0.066, 0.056), (0.17, 0.152, 0.13))
    c = n.mix(n.ramp(fine, 0.4, 0.7, 0, 0.5), c, (0.24, 0.22, 0.195))
    c = n.mix(damp, c, (0.032, 0.028, 0.024))
    h = n.math(
        'MULTIPLY',
        n.math('ADD', n.math('MULTIPLY', mid, 1.0), n.math('MULTIPLY', fine, 0.35)),
        n.math('SUBTRACT', 1, wet),
    )
    r = n.math(
        'MAXIMUM',
        n.math('SUBTRACT', n.math('SUBTRACT', 0.88, n.math('MULTIPLY', damp, 0.42)), n.math('MULTIPLY', wet, 0.5)),
        0.03,
    )
    return bsdf(n, c, r, 0, h, 0.05)


def hills(n, p):
    a, b = n.noise(p, 0.012, 6, 0.6), n.noise(p, 0.2, 6, 0.7)
    return bsdf(
        n,
        n.mix(
            a,
            n.mix(b, (0.035, 0.042, 0.018), (0.075, 0.072, 0.032)),
            n.mix(b, (0.06, 0.05, 0.025), (0.13, 0.105, 0.055)),
        ),
        0.95,
    )


def rope(n, p):
    pos = n.new('ShaderNodeNewGeometry').outputs['Position']
    z = n.new('ShaderNodeSeparateXYZ', Vector=pos).outputs[2]
    val = n.new('ShaderNodeValue')
    drive(val.outputs[0], 'default_value', P.drop_expr())
    arc = n.new('ShaderNodeAttribute', {'attribute_name': 'arc'}).outputs[
        'Fac'
    ]  # 0 on the vertical part; arc length + 1 on the static part
    s = n.math(
        'ADD',
        n.math('MULTIPLY', n.math('SUBTRACT', z, P.SHEAVE_Z), n.math('LESS_THAN', arc, 0.5)),
        n.math('MAXIMUM', n.math('SUBTRACT', arc, 1), 0),
    )
    u = n.math('ADD', s, val.outputs[0])  # the pattern moves with the rope: drum -> sheave -> weight
    g = n.new('ShaderNodeTexNoise', {'noise_dimensions': '1D'}, W=u, Scale=1.3, Detail=3).outputs[0]
    mark = n.math('LESS_THAN', n.math('FRACT', n.math('DIVIDE', u, 4.0)), 0.1)
    return bsdf(n, n.mix(mark, n.mix(g, (0.05, 0.047, 0.044), (0.27, 0.26, 0.25)), (0.7, 0.68, 0.62)), 0.42, 0.7)


def cladding(n, p):
    b, s = n.noise(p, 0.3, 5), n.noise(p, 1.6, 6, 0.62, (1, 1, 0.05))
    c = n.mix(b, (0.085, 0.115, 0.125), (0.13, 0.165, 0.175))
    c = n.mix(n.ramp(s, 0.48, 0.72, 0, 0.75), c, (0.12, 0.06, 0.032))
    return bsdf(n, c, 0.48, 0.25)


def windows(n, p):
    q = n.vm('FLOOR', n.vm('DIVIDE', p, (4.05, 4.05, 50)))
    r = n.new('ShaderNodeTexWhiteNoise', Vector=q).outputs[0]
    z = n.new('ShaderNodeSeparateXYZ', Vector=p).outputs[2]
    top = n.math('FRACT', n.math('DIVIDE', n.math('SUBTRACT', z, 2.55), 3.3))
    e = n.math('MULTIPLY', n.ramp(top, 0, 1, 0.35, 1.2), n.ramp(r, 0, 1, 0.45, 1.2))
    em = n.new(
        'ShaderNodeEmission', Color=n.mix(top, (1, 0.40, 0.14), (1, 0.62, 0.32)), Strength=n.math('MULTIPLY', e, 1.6)
    ).outputs[0]
    return n.new('ShaderNodeAddShader', _0=bsdf(n, (0.02, 0.025, 0.03), 0.05), _1=em).outputs[0]


def workwear(vest, suit):
    """Vest and overalls with reflective bands; the pattern is fixed to the rest pose."""

    def f(n, p):
        rest = n.new('ShaderNodeAttribute', {'attribute_name': 'rest'}).outputs['Vector']
        torso = n.new('ShaderNodeAttribute', {'attribute_name': 'torso'}).outputs['Fac']
        s = n.new('ShaderNodeSeparateXYZ', Vector=rest)
        x, z = n.math('ABSOLUTE', s.outputs[0]), s.outputs[2]
        band = lambda v, c, w: n.math('LESS_THAN', n.math('ABSOLUTE', n.math('SUBTRACT', v, c)), w)
        body = n.math(
            'MULTIPLY', n.math('GREATER_THAN', z, 0.87), n.math('LESS_THAN', x, n.ramp(z, 1.18, 1.26, 0.26, 0.165))
        )
        body = n.math(
            'MULTIPLY', body, n.math('MAXIMUM', n.math('GREATER_THAN', torso, 0.5), n.math('LESS_THAN', z, 1.15))
        )
        t = n.math(
            'MAXIMUM',
            n.math('MAXIMUM', band(z, 0.98, 0.026), band(z, 1.13, 0.026)),
            n.math('MULTIPLY', band(x, 0.095, 0.024), n.math('GREATER_THAN', z, 1.13)),
        )
        vt = n.math('MULTIPLY', body, t)
        lt = n.math(
            'MULTIPLY', n.math('MAXIMUM', band(z, 0.30, 0.025), band(z, 0.39, 0.025)), n.math('LESS_THAN', x, 0.3)
        )
        tape = n.math('MAXIMUM', vt, lt)
        a, b = n.noise(rest, 9, 4), n.noise(rest, 60, 3)
        c = n.mix(
            body, n.mix(a, [k * 0.7 for k in suit], [k * 1.3 for k in suit]), n.mix(a, [k * 0.8 for k in vest], vest)
        )
        c = n.mix(n.ramp(a, 0.5, 0.75, 0, 0.4), c, (0.06, 0.05, 0.04))
        c = n.mix(tape, c, (0.62, 0.63, 0.62))
        return bsdf(
            n,
            c,
            n.ramp(tape, 0, 1, 0.85, 0.38),
            0,
            n.math('ADD', a, n.math('MULTIPLY', b, 0.15)),
            0.008,
            Sheen_Weight=0.25,
        )

    return f


def glow(col, s):
    return lambda n, p: n.new('ShaderNodeEmission', Color=(*col, 1), Strength=s).outputs[0]


def switched(col, s):
    """Like glow, but the brightness is multiplied by the alpha of the object colour."""
    return lambda n, p: n.new(
        'ShaderNodeEmission',
        Color=(*col, 1),
        Strength=n.math('MULTIPLY', s, n.new('ShaderNodeObjectInfo').outputs['Alpha']),
    ).outputs[0]


# ---------------------------------------------------------------- geometry
class Mesh:
    def __init__(s):
        s.v, s.f, s.m, s.mats, s.e = [], [], [], [], []  # e: (width, height) of box faces for edge wear

    def add(s, vs, fs, mat, edges=None):
        s.e += [None] * (len(s.f) - len(s.e)) + (edges or [None] * len(fs))
        o = len(s.v)
        s.v += [tuple(v) for v in vs]
        if mat not in s.mats:
            s.mats.append(mat)
        i = s.mats.index(mat)
        for f in fs:
            s.f.append([o + k for k in f])
            s.m.append(i)

    def box(s, c, size, mat, rot=None):
        c = Vector(c)
        h = Vector(size) / 2
        vs = [Vector((x * h.x, y * h.y, z * h.z)) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
        s.add(
            [c + (rot @ v if rot else v) for v in vs],
            [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)],
            mat,
            [
                (size[1], size[0]),
                (size[0], size[1]),
                (size[0], size[2]),
                (size[2], size[0]),
                (size[2], size[1]),
                (size[1], size[2]),
            ],
        )

    @staticmethod
    def frame(a, b, up=(0, 0, 1)):
        z = (Vector(b) - Vector(a)).normalized()
        u = Vector(up)
        if abs(z.dot(u)) > 0.98:
            u = Vector((1, 0, 0))
        x = u.cross(z).normalized()
        return Matrix((x, z.cross(x), z)).transposed()

    def beam(s, a, b, w, mat, h=None, kind='H', up=(0, 0, 1)):
        a, b = Vector(a), Vector(b)
        h = h or w
        L = (b - a).length
        R = s.frame(a, b, up)
        c = (a + b) / 2
        t = max(0.012, 0.09 * w)
        if kind == 'H':
            parts = [((0, h / 2, 0), (w, t, L)), ((0, -h / 2, 0), (w, t, L)), ((0, 0, 0), (t * 0.7, h, L))]
        elif kind == 'L':
            parts = [((0, 0, 0), (w, t, L)), ((w / 2, w / 2, 0), (t, w, L))]
        else:
            parts = [((0, 0, 0), (w, h, L))]
        for o, sz in parts:
            s.box(c + R @ Vector(o), sz, mat, R)

    def tube(s, pts, r, mat, seg=10, caps=True):
        pts = [Vector(p) for p in pts]
        vs = []
        for i, p in enumerate(pts):
            R = s.frame(pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)], (0, 1, 0))
            vs += [
                p + R @ Vector((r * math.cos(k * math.tau / seg), r * math.sin(k * math.tau / seg), 0))
                for k in range(seg)
            ]
        fs = [
            (i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k)
            for i in range(len(pts) - 1)
            for k in range(seg)
        ]
        if caps:
            fs += [tuple(reversed(range(seg))), tuple(range(len(vs) - seg, len(vs)))]
        s.add(vs, fs, mat)

    def lathe(s, prof, mat, seg=96):
        """Solid of revolution about Y; prof = closed (r, y) outline."""
        n = len(prof)
        s.add(
            [
                (r * math.cos(k * math.tau / seg), y, r * math.sin(k * math.tau / seg))
                for k in range(seg)
                for r, y in prof
            ],
            [
                (k * n + i, k * n + (i + 1) % n, ((k + 1) % seg) * n + (i + 1) % n, ((k + 1) % seg) * n + i)
                for k in range(seg)
                for i in range(n)
            ],
            mat,
        )

    def rail(s, a, b, mat):
        a, b = Vector(a), Vector(b)
        n = max(1, round((b - a).length / 1.6))
        for h in (0.55, 1.1):
            s.tube([a + Vector((0, 0, h)), b + Vector((0, 0, h))], 0.024, mat, 6)
        for i in range(n + 1):
            p = a.lerp(b, i / n)
            s.tube([p, p + Vector((0, 0, 1.1))], 0.024, mat, 6)
        s.beam(a + Vector((0, 0, 0.08)), b + Vector((0, 0, 0.08)), 0.015, mat, 0.15, 'B')

    def obj(s, name, smooth=False, bevel=0, parent=None):
        me = bpy.data.meshes.new(name)
        me.from_pydata(s.v, [], s.f)
        for m in s.mats:
            me.materials.append(m)
        me.polygons.foreach_set('material_index', s.m)
        ed = []
        for f, e in zip(s.f, s.e + [None] * (len(s.f) - len(s.e))):
            w, h = e or (20, 20)
            ed += [0, 0, w, h, w, 0, w, h, w, h, w, h, 0, h, w, h] if e else [10, 10, w, h] * len(f)
        me.attributes.new('edge', 'FLOAT_COLOR', 'CORNER').data.foreach_set('color', ed)
        if smooth:
            me.shade_smooth()
            me.set_sharp_from_angle(angle=math.radians(35))
        o = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(o)
        o.parent = parent
        if bevel:
            b = o.modifiers.new('bevel', 'BEVEL')
            b.width = bevel
            b.segments = 2
            b.limit_method = 'ANGLE'
            b.harden_normals = False
        return o


def drive(owner, prop, expr, index=-1):
    fc = owner.driver_add(prop, index) if index >= 0 else owner.driver_add(prop)
    fc.driver.type = 'SCRIPTED'
    fc.driver.expression = expr


def lamp(kind, name, loc, energy, col, size=0.3, target=None, **kw):
    l = bpy.data.lights.new(name, kind)
    l.energy = energy * (1 if kind == 'SUN' else LOOK['lamps'])
    l.color = col
    if kind == 'AREA':
        l.size = size
    elif kind != 'SUN':
        l.shadow_soft_size = size
    for k, v in kw.items():
        setattr(l, k, v)
    o = bpy.data.objects.new(name, l)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    if target is not None:
        o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return o


TOP, LEG = 38.0, 5.0
LEVELS = [0, 6.5, 13, 19.5, 26, 32, TOP]


def headframe(M, detail=True):
    m, st, br, gr = Mesh(), M['steel'], M['brace'], M['galv']
    c = [(-LEG, -LEG), (LEG, -LEG), (LEG, LEG), (-LEG, LEG)]
    for x, y in c:
        m.beam((x, y, 0), (x, y, TOP + 0.3), 0.62, st, 0.62)
        m.box((x, y, 0.35), (1.5, 1.5, 0.7), M['conc'])
        for z in LEVELS[1:]:
            m.box((x * 1.063, y, z), (0.04, 1.25, 1.1), st)
            m.box((x, y * 1.063, z), (1.25, 0.04, 1.1), st)
            if detail:
                for i in (-0.45, -0.15, 0.15, 0.45):
                    for k in (-0.38, 0, 0.38):
                        m.box((x * 1.07, y + i, z + k), (0.05, 0.07, 0.07), gr)
                        m.box((x + i, y * 1.07, z + k), (0.07, 0.05, 0.07), gr)
    for i in range(4):
        (x0, y0), (x1, y1) = c[i], c[(i + 1) % 4]
        for a, b in zip(LEVELS, LEVELS[1:]):
            m.beam((x0, y0, b), (x1, y1, b), 0.42, st, 0.5)
            mid = ((x0 + x1) / 2, (y0 + y1) / 2, b)
            m.beam((x0, y0, a + 0.3), mid, 0.24, br)
            m.beam((x1, y1, a + 0.3), mid, 0.24, br)
    # back legs and their bracing
    for y in (-1, 1):
        a, b = Vector((LEG, y * 4.4, TOP)), Vector((27, y * 7.5, 0))
        m.beam(a, b, 0.75, st, 0.95)
        m.box(b + Vector((0, 0, 0.5)), (2.6, 2.2, 1.0), M['conc'])
    pts = [
        (
            Vector((LEG, -4.4, TOP)).lerp(Vector((27, -7.5, 0)), k / 6),
            Vector((LEG, 4.4, TOP)).lerp(Vector((27, 7.5, 0)), k / 6),
        )
        for k in range(7)
    ]
    for k in range(1, 6):
        m.beam(*pts[k], 0.36, st)
    for k in range(0, 5):
        m.beam(pts[k][0], pts[k + 1][1], 0.2, br)
        m.beam(pts[k][1], pts[k + 1][0], 0.2, br)
    # sheave deck
    for y in (-4.6, -3.1, 0, 3.1, 4.6):
        m.beam((-LEG - 0.5, y, TOP + 0.55), (9.5, y, TOP + 0.55), 0.4, st, 0.7)
    for x in (-5, -2.6, 3, 6, 9):
        m.beam((x, -5, TOP + 0.2), (x, 5, TOP + 0.2), 0.34, st, 0.5)
    for y in (-4.0, 4.0):
        m.box((2.2, y, TOP + 0.95), (15.4, 2.2, 0.06), M['grate'])
    for y in (-5.1, 5.1):
        m.rail((-5.5, y, TOP + 0.98), (9.9, y, TOP + 0.98), gr)
    for x in (-5.5, 9.9):
        m.rail((x, -5.1, TOP + 0.98), (x, -2.9, TOP + 0.98), gr)
        m.rail((x, 2.9, TOP + 0.98), (x, 5.1, TOP + 0.98), gr)
    for y in (-2.75, 0, 2.75):
        for x in (1.0, 5.0):
            m.beam((x, y, TOP + 0.9), (P.SHEAVE_X + (x - 3) * 0.28, y, P.SHEAVE_Z - 0.45), 0.34, st, 0.42)
        m.box((P.SHEAVE_X, y, P.SHEAVE_Z - 0.1), (1.5, 0.55, 0.8), M['orange'])
        m.box((P.SHEAVE_X, y, P.SHEAVE_Z - 0.47), (1.9, 0.62, 0.07), st)
        m.box((P.SHEAVE_X, y, P.SHEAVE_Z + 0.32), (1.56, 0.61, 0.05), st)
        if detail:
            for q in ((-1, 1) if y == 0 else (math.copysign(1, y),)):
                Y = lambda k: y + q * k
                m.tube([(P.SHEAVE_X, Y(0.27), P.SHEAVE_Z), (P.SHEAVE_X, Y(0.33), P.SHEAVE_Z)], 0.36, st, 32)
                m.tube([(P.SHEAVE_X, Y(0.33), P.SHEAVE_Z), (P.SHEAVE_X, Y(0.42), P.SHEAVE_Z)], 0.23, M['orange'], 32)
                for k in range(8):
                    a = (k + 0.5) * math.tau / 8
                    e = (P.SHEAVE_X + 0.3 * math.cos(a), P.SHEAVE_Z + 0.3 * math.sin(a))
                    m.tube([(e[0], Y(0.33), e[1]), (e[0], Y(0.365), e[1])], 0.028, gr, 6)
                m.box((P.SHEAVE_X + 0.02, Y(0.281), P.SHEAVE_Z - 0.42), (0.10, 0.012, 0.16), M['grease'])
                for x in (-0.6, 0.6):
                    m.box((P.SHEAVE_X + x, Y(0.283), P.SHEAVE_Z - 0.1), (0.09, 0.03, 0.74), M['orange'])
            for x in (-0.85, 0.85):
                for d_ in (-0.2, 0.2):
                    m.tube(
                        [(P.SHEAVE_X + x, y + d_, P.SHEAVE_Z - 0.44), (P.SHEAVE_X + x, y + d_, P.SHEAVE_Z - 0.36)],
                        0.04,
                        gr,
                        6,
                    )
            for x in (-0.45, 0.45):
                m.tube(
                    [
                        (
                            P.SHEAVE_X + x + 0.09 * math.cos(k * math.pi / 8),
                            y,
                            P.SHEAVE_Z + 0.34 + 0.13 * math.sin(k * math.pi / 8),
                        )
                        for k in range(9)
                    ],
                    0.018,
                    gr,
                    8,
                )
    # maintenance crane above the sheaves
    for x in (-3.5, 9):
        for y in (-3.4, 3.4):
            m.beam((x, y, TOP + 0.9), (x, y, 48), 0.32, st)
        m.beam((x, -3.4, 48), (x, 3.4, 48), 0.32, st)
    for y in (-3.4, 3.4):
        m.beam((-3.9, y, 48.2), (9.4, y, 48.2), 0.3, st, 0.45)
    m.beam((3, -3.6, 48.6), (3, 3.6, 48.6), 0.4, M['orange'], 0.6)
    m.box((3, 0.8, 48.1), (0.9, 1.1, 0.7), M['orange'])
    if detail:
        # guides, platforms, stairs, cables
        for y in (-2.95, 2.95):
            m.beam((0, y, 0), (0, y, TOP), 0.22, gr, 0.26)
            for z in LEVELS[1:]:
                m.beam((0, y, z), (0, math.copysign(LEG, y), z), 0.26, st)
        for z in LEVELS[1:-1]:
            m.box((-LEG - 0.95, 0, z + 0.28), (1.4, 11.4, 0.05), M['grate'])
            m.rail((-LEG - 1.6, -5.6, z + 0.3), (-LEG - 1.6, 5.6, z + 0.3), gr)
            for y in (-4.4, 0, 4.4):
                m.beam((-LEG, y, z - 0.7), (-LEG - 1.5, y, z + 0.2), 0.13, st)
        for i, (a, b) in enumerate(zip(LEVELS, LEVELS[1:])):
            y0, y1 = (-4.6, 3.6) if i % 2 == 0 else (3.6, -4.6)
            p, q = Vector((-LEG - 1.15, y0, a + 0.3)), Vector((-LEG - 1.15, y1, b + 0.3))
            for dx in (-0.42, 0.42):
                m.beam(p + Vector((dx, 0, 0)), q + Vector((dx, 0, 0)), 0.04, st, 0.24, 'B')
            for dx in (-0.42, 0.42):
                m.tube([p + Vector((dx, 0, 1)), q + Vector((dx, 0, 1))], 0.024, gr, 6)
            k = int((b - a) / 0.21)
            for j in range(k):
                m.box(p.lerp(q, (j + 0.5) / k), (0.82, 0.26, 0.03), M['grate'])
        for j in range(5):
            m.tube([(4.2 + j * 0.14, -5.45, 0.2), (4.2 + j * 0.14, -5.45, TOP)], 0.035, M['rubber'], 6)
        for z in range(2, 38, 2):
            m.box((4.5, -5.4, z), (0.9, 0.05, 0.08), gr)
        # shaft edge
        for s in (-1, 1):
            m.box((s * 3.7, 0, 0.45), (0.8, 8.2, 0.9), M['conc'])
            m.box((0, s * 3.7, 0.45), (6.6, 0.8, 0.9), M['conc'])
            m.beam(
                (-3.6, s * 0.95, -0.37), (3.6, s * 0.95, -0.37), 0.28, st, 0.5, up=(0, 1, 0)
            )  # support beams on which the weight comes to rest
            m.box((s * 3.7, 0, 0.93), (0.84, 8.24, 0.07), M['hazard'])
            m.box((0, s * 3.7, 0.93), (6.6, 0.84, 0.07), M['hazard'])
    return m.obj('headframe')


def weight(M):
    e = bpy.data.objects.new('weight', None)
    bpy.context.scene.collection.objects.link(e)
    drive(e, 'location', "%g-%s" % (P.Z0, P.drop_expr()), 2)
    w, d, h = P.W, P.D, P.H
    b = Mesh()
    b.box((0, 0, 0), (w - 0.24, d - 0.24, h - 0.2), M['conc'])
    b.obj('weight_core', bevel=0.05, parent=e)
    f = Mesh()
    s = M['orange']
    for x in (-1, 1):
        for y in (-1, 1):
            f.box((x * (w / 2 - 0.19), y * (d / 2 - 0.19), 0), (0.42, 0.42, h), s)
    for z in (-h / 2 + 0.45, h / 2 - 0.3):
        mat, hh = (M['hazard'], 0.9) if z < 0 else (s, 0.6)
        for q in (-1, 1):
            f.box((0, q * (d / 2 - 0.1), z), (w - 0.78, 0.24, hh), mat)
            f.box((q * (w / 2 - 0.1), 0, z), (0.24, d - 0.78, hh), mat)
    for z in (-0.95, 1.05):
        for q in (-1, 1):
            f.box((0, q * (d / 2 - 0.1), z), (w - 0.78, 0.18, 0.26), s)
            f.box((q * (w / 2 - 0.1), 0, z), (0.18, d - 0.78, 0.26), s)
    f.box((0, 0, h / 2 + 0.06), (w - 0.1, d - 0.1, 0.14), M['steel'])
    # yoke
    for y in (-0.95, 0.95):
        f.box((0, y, h / 2 + 0.5), (4.2, 0.16, 0.85), s)
    for x in (-1.9, -0.95, 0.95, 1.9):
        f.box((x, 0, h / 2 + 0.45), (0.14, 1.9, 0.7), s)
    f.box((0, 0, h / 2 + 0.98), (1.3, 3.9, 0.16), s)
    for q in (-1, 1):
        f.box((q * 0.95, 0, -h / 2 + 0.05), (0.30, d - 0.7, 0.12), M['steel'])
        f.box((0, q * 0.95, -h / 2 + 0.045), (w - 0.7, 0.30, 0.10), M['steel'])
        for r in (-1, 1):
            f.box((q * 0.95, r * 0.95, -h / 2 - 0.02), (0.62, 0.62, 0.05), s)
    f.obj('weight_frame', bevel=0.018, parent=e)
    g = Mesh()
    gal = M['galv']
    for z in (-h / 2 + 0.45, -0.95, 1.05, h / 2 - 0.3):
        for q in (-1, 1):
            for i in range(9):
                u = (i - 4) * 0.5
                for p, a in (((u, q * (d / 2 + 0.02), z), (0, 0.06, 0)), ((q * (w / 2 + 0.02), u, z), (0.06, 0, 0))):
                    p, a = Vector(p), Vector(a)
                    g.tube([p - a, p + a], 0.05, gal, 6)
    for z in (-h / 2 + 0.7, h / 2 - 0.6):  # guide rollers
        for q in (-1, 1):
            g.box((0, q * (d / 2 + 0.12), z), (0.75, 0.2, 0.55), s)
            for x in (-0.297, 0.297):
                g.tube([(x, q * (d / 2 + 0.36) - 0.14, z), (x, q * (d / 2 + 0.36) + 0.14, z)], 0.15, M['rubber'], 20)
    for q in (-1, 1):
        for r in (-1, 1):
            g.tube([(q * 0.95, r * 0.95, -h / 2 - 0.04), (q * 0.95, r * 0.95, -h / 2 - 0.22)], 0.2, M['rubber'], 24)
            for i, j in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
                g.tube(
                    [
                        (q * 0.95 + i * 0.25, r * 0.95 + j * 0.25, -h / 2 - 0.04),
                        (q * 0.95 + i * 0.25, r * 0.95 + j * 0.25, -h / 2 - 0.08),
                    ],
                    0.03,
                    gal,
                    6,
                )
    for y in rope_ys():  # rope sockets
        g.tube([(0, y, h / 2 + 1.0), (0, y, h / 2 + 1.35)], 0.085, gal, 16)
        g.tube([(0, y, h / 2 + 1.35), (0, y, h / 2 + P.YOKE + 0.15)], 0.055, gal, 16)
    g.obj('weight_hardware', smooth=True, parent=e)
    for y in (-2.1, 2.1):
        l = Mesh()
        l.box((-1.9, y, h / 2 + 0.25), (0.3, 0.12, 0.16), M['led'])
        l.obj('weight_led', parent=e)
    return e


def rope_ys():
    return [s * 1.375 + (i - 1.5) * 0.17 for s in (-1, 1) for i in range(4)]


def ropes_and_sheaves(M):
    a1, ps, pd = P.rope_tangents()
    for y in rope_ys():
        m = Mesh()
        m.tube([(0, 0, 0), (0, 0, -1)], P.ROPE_D / 2, M['rope'], 12)
        o = m.obj('rope_vertical', True)
        o.location = (0, y, P.SHEAVE_Z)
        drive(o, 'scale', "%g+%s" % (P.hanging_rope(1), P.drop_expr()), 2)
        m = Mesh()
        n = 40
        arc = [
            (
                P.SHEAVE_X + P.SHEAVE_R * math.cos(math.pi + (a1 - math.pi) * k / n),
                y,
                P.SHEAVE_Z + P.SHEAVE_R * math.sin(math.pi + (a1 - math.pi) * k / n),
            )
            for k in range(n + 1)
        ]
        path = [Vector(q) for q in arc + [(pd[0], y, pd[1])]]
        m.tube(path, P.ROPE_D / 2, M['rope'], 12)
        o = m.obj('rope_static', True)
        L = 1.0
        vals = []
        for k, q in enumerate(path):
            L += (q - path[k - 1]).length if k else 0
            vals += [L] * 12
        o.data.attributes.new('arc', 'FLOAT', 'POINT').data.foreach_set('value', vals)
    r = P.SHEAVE_R
    for s in (-1, 1):
        m = Mesh()
        g = r - P.ROPE_D / 2
        m.lathe(
            [
                (g, -0.36),
                (g + 0.2, -0.40),
                (g + 0.2, -0.46),
                (g - 0.3, -0.42),
                (g - 0.3, 0.42),
                (g + 0.2, 0.46),
                (g + 0.2, 0.40),
                (g, 0.36),
            ],
            M['steel'],
        )
        m.lathe([(0.55, -0.55), (0.55, 0.55), (0.2, 0.55), (0.2, -0.55)], M['orange'], 48)
        m.lathe([(0.2, -1.0), (0.2, 1.0), (0.01, 1.0), (0.01, -1.0)], M['galv'], 24)
        for k in range(8):
            a = k * math.tau / 8
            v = Vector((math.cos(a), 0, math.sin(a)))
            for y in (-0.24, 0.24):
                m.beam(
                    v * 0.45 + Vector((0, y, 0)),
                    v * (g - 0.25) + Vector((0, y, 0)),
                    0.2,
                    M['orange'],
                    0.13,
                    up=(0, 1, 0),
                )
        m.lathe(
            [(g + 0.004, -0.355), (g + 0.004, 0.355), (g - 0.01, 0.355), (g - 0.01, -0.355)], M['worn']
        )  # groove polished by the ropes
        for q in (-1, 1):
            m.lathe(
                [(g + 0.06, q * 0.463), (g + 0.06, q * 0.475), (g - 0.02, q * 0.475), (g - 0.02, q * 0.463)], M['worn']
            )
            for k in range(32):
                a = (k + 0.5) * math.tau / 32
                e = Vector((math.cos(a), 0, math.sin(a))) * (g - 0.2)
                m.tube([e + Vector((0, q * 0.425, 0)), e + Vector((0, q * 0.465, 0))], 0.035, M['galv'], 6)
            for k in range(12):
                a = k * math.tau / 12
                e = Vector((math.cos(a), 0, math.sin(a))) * 0.44
                m.tube([e + Vector((0, q * 0.55, 0)), e + Vector((0, q * 0.60, 0))], 0.04, M['galv'], 6)
        for k in range(8):  # spoke stiffener plates
            a = k * math.tau / 8
            R = Matrix.Rotation(-a, 3, 'Y')
            v = Vector((math.cos(a), 0, math.sin(a)))
            for y in (-0.24, 0.24):
                m.box(v * (g - 0.48) + Vector((0, y, 0)), (0.34, 0.03, 0.42), M['orange'], R)
                m.box(v * 0.72 + Vector((0, y, 0)), (0.42, 0.03, 0.36), M['orange'], R)
        o = m.obj('sheave_%d' % s, True)
        o.location = (P.SHEAVE_X, s * 1.375, P.SHEAVE_Z)
        drive(o, 'rotation_euler', "-%s/%g" % (P.drop_expr(), P.SHEAVE_R), 1)


def corrugated(m, a, b, z0, z1, mat):
    """Corrugated metal wall."""
    a, b = Vector((a[0], a[1], 0)), Vector((b[0], b[1], 0))
    L = (b - a).length
    u = (b - a) / L
    nrm = Vector((u.y, -u.x, 0))
    k = int(L / 0.1)
    prof = [0, 0.05, 0.05, 0]
    vs = []
    for i in range(k + 1):
        p = a + u * (i * L / k) + nrm * prof[i % 4]
        vs += [(p.x, p.y, z0), (p.x, p.y, z1)]
    m.add(vs, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(k)], mat)


def winder_house(M):
    m = Mesh()
    x0, x1, y, h = 43.0, 61.0, 9.0, 14.0

    def wall(a, b, z0, z1):
        corrugated(m, a, b, z0, z1, M['clad'])

    wall((x0, -y, 0), (x1, -y, 0), 1.2, h)
    wall((x1, -y, 0), (x1, y, 0), 1.2, h)
    wall((x1, y, 0), (x0, y, 0), 1.2, h)
    wall((x0, y, 0), (x0, -y, 0), 1.2, h)
    m.box(((x0 + x1) / 2, 0, 0.6), (x1 - x0 + 0.3, 2 * y + 0.3, 1.2), M['conc'])
    m.box(((x0 + x1) / 2, 0, h + 0.2), (x1 - x0 + 1.0, 2 * y + 1.0, 0.4), M['steel'])
    for zz, hh in ((4.2, 3.3), (9.6, 2.2)):
        m.box((52, -y - 0.06, zz), (13.5, 0.12, hh), M['window'])
        for i in range(11):
            m.box((52 - 6.75 + i * 1.35, -y - 0.14, zz), (0.09, 0.1, hh + 0.15), M['steel'])
        for s in (-1, 1):
            m.box((52, -y - 0.14, zz + s * hh / 2), (13.7, 0.12, 0.14), M['steel'])
    m.box((x0 - 0.06, 4.5, 3.6), (0.12, 5, 5), M['window'])
    for k in range(5):
        m.box((x0 - 0.14, 2 + k * 1.25, 3.6), (0.1, 0.09, 5.1), M['steel'])
    for zz in (1.1, 3.6, 6.1):
        m.box((x0 - 0.14, 4.5, zz), (0.1, 5.2, 0.1), M['steel'])
    m.box((44.0, 0, h + 0.75), (3.2, 4.6, 0.9), M['steel'])
    m.box((42.9, 0, h + 0.75), (1.2, 4.0, 0.6), M['rubber'])  # rope entry in the roof
    for i in range(3):
        m.tube([(47 + i * 4.5, 3, h), (47 + i * 4.5, 3, h + 2.4)], 0.8, M['galv'], 24)
    m.obj('winder_house')


def yard(M, rnd):
    m = Mesh()
    # transformers, containers, pipelines, barriers
    for i, x in enumerate((30, 35.5)):
        m.box((x, -13, 1.9), (3.2, 2.4, 2.6), M['brace'])
        m.box((x, -13, 0.3), (4.2, 3.4, 0.6), M['conc'])
        for k in range(12):
            m.box((x - 1.4 + k * 0.25, -14.5, 1.9), (0.05, 0.6, 2.1), M['galv'])
        for k in (-1, 0, 1):
            m.tube([(x + k, -13, 3.2), (x + k, -13, 4.5)], 0.13, M['ceramic'], 14)
    for x, y, z, r, c in (
        (-23, 10, 1.3, 0.2, 'cont1'),
        (-22.6, 13.2, 1.3, 0.16, 'cont2'),
        (-23, 11.4, 3.9, 0.25, 'cont2'),
        (70, -20, 1.3, 1.2, 'cont1'),
    ):
        R = Matrix.Rotation(r, 3, 'Z')
        m.box((x, y, z), (12.2, 2.44, 2.59), M[c], R)
        for i in range(40):
            for s in (-1, 1):
                m.box(Vector((x, y, z)) + R @ Vector((-5.9 + i * 0.3, s * 1.24, 0)), (0.14, 0.06, 2.4), M[c], R)
    for i in range(9):
        p = (-11 + i * 3.4 + rnd.uniform(-0.1, 0.1), -11.5 + rnd.uniform(-0.1, 0.1))
        R = Matrix.Rotation(rnd.uniform(-0.05, 0.05), 3, 'Z')
        m.box((*p, 0.15), (3.0, 0.62, 0.3), M['conc'], R)
        m.box((*p, 0.55), (3.0, 0.3, 0.6), M['conc'], R)
    for z in (1.0, 1.6):
        m.tube([(-60, 16, z), (43, 16, z)], 0.22, M['galv'], 16)
    for x in range(-60, 44, 6):
        m.beam((x, 16, 0), (x, 16, 1.9), 0.2, M['steel'])
    m.obj('yard', bevel=0)
    # lamp posts
    for i, (x, y) in enumerate(((-13, -14), (16, -17), (38, -19), (-30, 4))):
        q = Mesh()
        q.tube([(x, y, 0), (x, y, 9.5)], 0.09, M['galv'], 10)
        q.tube([(x, y, 9.5), (x + 1.4, y + 0.4, 9.7)], 0.05, M['galv'], 8)
        q.box((x + 1.6, y + 0.45, 9.68), (0.8, 0.3, 0.12), M['steel'])
        q.box((x + 1.6, y + 0.45, 9.6), (0.66, 0.22, 0.04), M['lampglow'])
        q.obj('mast')
        lamp(
            'SPOT',
            'mast_light',
            (x + 1.6, y + 0.45, 9.5),
            2600,
            (1, 0.60, 0.28),
            0.3,
            (x + 1.8, y + 0.5, 0),
            spot_size=2.3,
            spot_blend=0.8,
        )
    # stones
    stones = []
    for k in range(4):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1)
        o = bpy.context.object
        for v in o.data.vertices:
            v.co *= 1 + 0.55 * noise.noise(v.co * 1.3 + Vector((k * 9, 0, 0))) + 0.15 * noise.noise(v.co * 4)
        for v in o.data.vertices:
            v.co.z *= 0.6
        o.data.materials.append(M['stone'])
        stones.append(o.data)
        bpy.data.objects.remove(o)
    for i in range(2600):
        near = i < 1700
        x, y = (rnd.gauss(-14, 11), rnd.gauss(-41, 7)) if near else (rnd.uniform(-60, 70), rnd.uniform(-45, 60))
        if abs(x) < 6 and abs(y) < 6:
            continue
        o = bpy.data.objects.new('stone', stones[i % 4])
        s = 0.012 + 0.05 * rnd.random() ** 4
        o.scale = (s, s, s)
        o.location = (x, y, s * 0.2)
        o.rotation_euler = (0, 0, rnd.random() * 6.3)
        bpy.context.scene.collection.objects.link(o)


def height(x, y):
    r = math.hypot(x - 15, y)
    k = max(0, min(1, (r - 130) / 750))
    k = k * k * (3 - 2 * k)
    c = max(0, ((x - 15) * SUN_AZ.x + y * SUN_AZ.y) / (r + 1e-6))
    k *= 1 - 0.8 * c**3  # valley on the sun side
    return k * (55 + 190 * (noise.fractal(Vector((x / 620, y / 620, 3.1)), 1, 2, 6) * 0.5 + 0.28)) + (
        min(1, max(0, (r - 110) / 60)) * 2.5 * noise.noise(Vector((x / 40, y / 40, 0)))
    )


def tree_meshes(M):
    trees = []
    for k in range(4):
        t = Mesh()
        r2 = random.Random(k)
        H = 1.0
        t.tube([(0, 0, 0), (0, 0, 0.9)], 0.012, M['bark'], 5)
        for j in range(13):
            z = 0.10 + j * 0.068
            R = 0.21 * (1 - j / 13.5) ** 0.85 * r2.uniform(0.85, 1.15)
            n = 16
            vs = [(0, 0, z + 0.10)] + [
                (
                    R * (1 if i % 2 else 0.55) * r2.uniform(0.8, 1.15) * math.cos(i * math.tau / n + j),
                    R * (1 if i % 2 else 0.55) * math.sin(i * math.tau / n + j) * r2.uniform(0.8, 1.15),
                    z - (0.035 if i % 2 else 0),
                )
                for i in range(n)
            ]
            t.add(vs, [(0, i + 1, (i + 1) % n + 1) for i in range(n)], M['needle'])
        o = t.obj('tree%d' % k)
        trees.append(o.data)
        bpy.data.objects.remove(o)
    return trees


def landscape(M, rnd):
    m = Mesh()
    radii = [0, 60, 110, 130] + [130 * 1.045**k for k in range(1, 66)]
    seg = 260
    vs = [(15, 0, 0)] + [
        (15 + r * math.cos(a * math.tau / seg), r * math.sin(a * math.tau / seg), 0)
        for r in radii[1:]
        for a in range(seg)
    ]
    vs = [(x, y, height(x, y)) for x, y, _ in vs]
    ring = lambda i, a: 1 + (i - 1) * seg + a % seg
    m.add(vs, [], M['ground'])
    m.mats.append(M['hills'])
    for i in range(1, len(radii) - 1):
        for a in range(seg):
            m.f.append([ring(i, a), ring(i + 1, a), ring(i + 1, a + 1), ring(i, a + 1)])
            m.m.append(0 if i < 4 else 1)
    # inner yard with a square opening for the shaft
    b = len(m.v)
    sq = 3.4
    m.v += [(-sq, -sq, 0), (sq, -sq, 0), (sq, sq, 0), (-sq, sq, 0)]
    for a in range(seg):

        def corner(k):
            an = (k % seg) * math.tau / seg
            X, Y = 15 + 60 * math.cos(an), 60 * math.sin(an)
            return 0 if X < 0 and Y < 0 else 1 if Y < 0 else 2 if X >= 0 else 3

        c0, c1 = corner(a), corner(a + 1)
        m.f.append([ring(1, a), ring(1, a + 1), b + c0])
        m.m.append(0)
        if c0 != c1:
            m.f.append([ring(1, a + 1), b + c1, b + c0])
            m.m.append(0)
    m.obj('land', True)
    s = Mesh()  # shaft
    for q in (-1, 1):
        s.box((q * 3.65, 0, -30), (0.5, 7.8, 60), M['conc'])
        s.box((0, q * 3.65, -30), (7.8, 0.5, 60), M['conc'])
    for z in range(-28, 0, 4):
        for q in (-1, 1):
            s.box((q * 3.36, 0, z), (0.06, 5, 0.08), M['lampglow'])
    s.obj('shaft')
    trees = tree_meshes(M)
    n = 0
    while n < 9000:
        r = 135 + 900 * rnd.random() ** 1.3
        a = rnd.random() * math.tau
        x, y = 15 + r * math.cos(a), r * math.sin(a)
        if y < -60 or noise.noise(Vector((x / 130, y / 130, 7))) < -0.08 + (0.25 if r < 190 else 0):
            continue
        o = bpy.data.objects.new('tree', trees[n % 4])
        s = rnd.uniform(9, 21) * (0.6 if ((x - 15) * SUN_AZ.x + y * SUN_AZ.y) / r > 0.8 else 1)
        o.scale = (s, s, s * rnd.uniform(0.9, 1.2))
        o.rotation_euler.z = rnd.random() * 6
        o.location = (x, y, height(x, y) - 0.3)
        bpy.context.scene.collection.objects.link(o)
        n += 1


def workers(M):
    mats = [M['skin'], M['wear1'], M['boot'], M['glove'], M['helmet']]
    mats2 = [M['skin'], M['wear2'], M['boot'], M['glove'], M['helmet2']]
    z = TOP + 0.98
    sway = lambda per: lambda k: ("0", ".5+.5*sin(%s*%g)" % (T, math.tau / per))[k]
    people.add(
        'worker_look',
        [people.LOOKUP, {**people.LOOKUP, **people.arms((10, 72), (12, 58))}],
        mats,
        (-7.2, -14.4, 0),
        172,
        sway(3.1),
    )
    people.add(
        'worker_talk',
        [people.STAND, {**people.STAND, **people.arms((8, 30), (2, 6))}],
        mats2,
        (-5.9, -14.0, 0),
        -70,
        sway(4.0),
        0.98,
    )
    people.add(
        'worker_yard',
        [people.STAND, {**people.STAND, 'head': [('x', 2), ('z', -16)]}],
        mats2,
        (26.5, -15.6, 0),
        150,
        sway(5.0),
        1.02,
    )
    people.add(
        'worker_deck',
        [
            {**people.STAND, 'head': [('x', -8)]},
            {**people.STAND, **people.arms((6, 10), (6, 16)), 'head': [('x', -12), ('z', 10)]},
        ],
        mats,
        (6.9, -4.2, z),
        -115,
        sway(5.5),
        1.02,
    )
    n, stride, speed = 10, 1.45, 1.3  # walker: the step matches the speed, so the feet do not slide
    w = people.add(
        'worker_walk',
        [people.walk(k / n) for k in range(n)],
        mats,
        (6, -16.2, 0),
        90,
        lambda k: "max(0,1-abs(fmod(%s*%g+%g,1)-.5)*%d)" % (T, speed / stride, 1.5 - k / n, n),
    )
    drive(w, 'location', "6+%g*%s" % (speed, T), 0)


def dust(M):
    """Wind-blown dust sheets above the yard; soft edges, no volume rendering."""
    for i, (x, y, w, h, r) in enumerate(
        ((2, -7.5, 44, 5, 0), (18, 7, 60, 8, 0.1), (-6, 20, 70, 9, -0.1), (34, -9.8, 34, 4, 0.05), (-20, 2, 40, 6, 0.2))
    ):
        m = Mesh()
        m.add([(-w / 2, 0, 0), (w / 2, 0, 0), (w / 2, 0, h), (-w / 2, 0, h)], [(0, 1, 2, 3)], M['dust'])
        o = m.obj('dust')
        o.location = (x, y, 0.02)
        o.rotation_euler.z = r
        o.visible_shadow = False
        o.visible_diffuse = False
        o.visible_glossy = False


def landing_dust(M):
    """Cloud of dust around the shaft when the weight stops."""
    for i, (x, y, r) in enumerate(
        ((0, -5.6, 0), (0, 5.4, 0), (-5.6, 0, 1.57), (5.4, 0, 1.57), (0, -8.4, 0.05), (-8.2, -3, 1.4))
    ):
        m = Mesh()
        w, h = (15, 3.4) if i < 4 else (22, 2.6)
        m.add([(-w / 2, 0, 0), (w / 2, 0, 0), (w / 2, 0, h), (-w / 2, 0, h)], [(0, 1, 2, 3)], M['puff'])
        o = m.obj('puff')
        o.location = (x, y, 0.05)
        o.rotation_euler.z = r
        o.visible_shadow = False
        o.visible_diffuse = False
        o.visible_glossy = False
        drive(o, 'scale', ".25+.75*smoothstep(4.1,7.3,%s)" % T, 2)


def dust_shader(n, p, puff=False):
    g = n.new('ShaderNodeSeparateXYZ', Vector=n.new('ShaderNodeTexCoord').outputs['Generated'])
    val = n.new('ShaderNodeValue')
    drive(val.outputs[0], 'default_value', "1.6*%s" % T)
    pos = n.vm(
        'SUBTRACT',
        n.new('ShaderNodeNewGeometry').outputs['Position'],
        n.new('ShaderNodeCombineXYZ', X=val.outputs[0]).outputs[0],
    )
    a = n.ramp(n.noise(pos, 0.20, 5, 0.6, (1, 1, 1.7), 0.6), 0.42, 0.78)
    fade = n.math(
        'MULTIPLY',
        n.math('MULTIPLY', n.ramp(g.outputs[0], 0, 0.25), n.ramp(g.outputs[0], 0.75, 1, 1, 0)),
        n.ramp(g.outputs[2], 0, 1, 1, 0),
    )
    if puff:
        on = n.new('ShaderNodeValue')
        drive(on.outputs[0], 'default_value', "smoothstep(4.0,5.4,%s)*(1-.7*smoothstep(5.8,10,%s))" % (T, T))
        a = n.math('MULTIPLY', n.ramp(n.noise(pos, 0.55, 5, 0.62), 0.30, 0.72), on.outputs[0])
    em = n.new('ShaderNodeEmission', Color=(1, 0.70, 0.47, 1), Strength=0.55 * LOOK['dust']).outputs[0]
    return n.new(
        'ShaderNodeMixShader',
        _0=n.math('MULTIPLY', n.math('MULTIPLY', a, fade), 0.85),
        _1=n.new('ShaderNodeBsdfTransparent').outputs[0],
        _2=em,
    ).outputs[0]


def world():
    w = bpy.data.worlds.new('sky')
    bpy.context.scene.world = w
    w.node_tree.nodes.clear()
    n = N(w.node_tree)
    d = n.new('ShaderNodeTexCoord').outputs['Generated']
    s = n.new('ShaderNodeSeparateXYZ', Vector=d)
    z = n.math('MAXIMUM', s.outputs[2], 0.0)
    up = n.new('ShaderNodeCombineXYZ', X=s.outputs[0], Y=s.outputs[1], Z=n.math('MAXIMUM', s.outputs[2], 0.01)).outputs[
        0
    ]
    sky = n.sky(up)
    q = n.math('DIVIDE', 1, n.math('ADD', z, 0.12))
    uv = n.new(
        'ShaderNodeCombineXYZ', X=n.math('MULTIPLY', s.outputs[0], q), Y=n.math('MULTIPLY', s.outputs[1], q)
    ).outputs[0]
    c1 = n.noise(uv, 0.85, 9, 0.58, (0.75, 1.5, 1), 0.35)
    c2 = n.noise(uv, 0.32, 3, 0.5)
    dens = n.math(
        'MULTIPLY',
        n.ramp(n.math('ADD', n.math('MULTIPLY', c1, 0.7), n.math('MULTIPLY', c2, 0.4)), 0.47, 0.70),
        n.ramp(z, 0.02, 0.16),
    )
    g = n.math('POWER', n.math('MAXIMUM', n.vm('DOT_PRODUCT', d, tuple(SUN_DIR)), 0), 5)
    lit = n.mix(g, (7.2, 5.0, 4.2), (17, 9.0, 4.4))
    core = n.mix(g, (2.6, 2.4, 2.8), (6.5, 3.8, 2.6))
    cloud = n.vm('MULTIPLY', n.mix(n.ramp(dens, 0.25, 1), lit, core), LOOK['cloud'])
    col = n.mix(n.math('MULTIPLY', dens, 0.85), sky, cloud)
    n.new('ShaderNodeOutputWorld', Surface=n.new('ShaderNodeBackground', Color=col, Strength=SKY).outputs[0])


def cam(name, lens, fstop, loc, tgt, focus):
    """loc and tgt: three expressions of the frame number; focus = object or distance in metres."""
    sc = bpy.context.scene
    c = bpy.data.cameras.new(name)
    o = bpy.data.objects.new(name, c)
    sc.collection.objects.link(o)
    t = bpy.data.objects.new(name + '_target', None)
    sc.collection.objects.link(t)
    for i in range(3):
        drive(o, 'location', loc[i], i)
        drive(t, 'location', tgt[i], i)
    k = o.constraints.new('TRACK_TO')
    k.target = t
    k.track_axis = 'TRACK_NEGATIVE_Z'
    k.up_axis = 'UP_Y'
    c.lens = lens
    c.clip_end = 6000
    c.dof.use_dof = True
    c.dof.aperture_fstop = fstop
    if isinstance(focus, (int, float)):
        c.dof.focus_distance = focus
    else:
        c.dof.focus_object = focus
    return o


def film_cameras():
    w = bpy.data.objects['weight']
    sh = bpy.data.objects['sheave_-1']
    mv = lambda a, d, u: "%g+%g*%s" % (a, d, u)
    U = {c: "(frame-%d)/%d" % (x, y - x) for c, (x, y) in zip(P.CAMERAS, P.SHOTS)}
    Z = lambda k, off=0: "%g-%g*%s" % (P.Z0 + off, k, P.drop_expr())
    for c, u in U.items():
        if c == 'charge_wide':
            cam(c, 26, 2.8, (mv(-32, 5, u), mv(-59, 3, u), mv(2.0, 5.5, u)), ("12", "0", mv(23.6, 1.6, u)), w)
        elif c == 'charge_top':
            cam(c, 34, 2.2, (mv(-7.5, 1.6, u), mv(-20, 1.2, u), mv(30.2, 2.4, u)), (".6", "0", Z(0.85, 0.8)), w)
        elif c == 'discharge_sheave':
            cam(c, 34, 2.0, (mv(-8.4, 2.2, u), mv(-9.8, 0.4, u), mv(42.2, 0.9, u)), ("3.0", "0", "43.1"), sh)
        elif c == 'power_under':
            cam(c, 20, 4.0, ("-4.05", "-4.05", mv(6.2, -1.6, u)), ("-1.3", "-1.3", Z(0.55, -9)), w)
        elif c == 'power_ground':
            cam(
                c,
                23,
                2.8,
                (mv(-10.6, 1.0, u), mv(-23.0, 0.8, u), mv(1.35, 0.2, u)),
                ("-2.2", "-5", mv(7.0, -1.9, u)),
                17,
            )
        elif c == 'catch_land':
            cam(c, 22, 2.8, (mv(-3.7, 1.0, u), mv(-10.8, 0.4, u), mv(1.25, 0.35, u)), ("0", "0", mv(5.2, -1.4, u)), w)
        elif c == 'hook_dusk':
            cam(c, 28, 2.8, (mv(-34, 5, u), mv(-66, 5, u), mv(3.0, 5.0, u)), ("15", "0", mv(21.5, 0.6, u)), w)
        elif c == 'hook_weight':
            cam(c, 32, 2.2, (mv(-15, 2.0, u), mv(-24, 1.5, u), mv(15.5, 1.0, u)), ("0", "0", Z(0.8, -0.5)), w)
        elif c == 'close_night':
            cam(c, 30, 5.6, (mv(-40, -20, u), mv(-78, -30, u), mv(8, 10, u)), ("16", "0", "21"), w)
        elif c == 'catch_wide':
            cam(c, 28, 2.8, (mv(-30, -5, u), mv(-60, -8, u), mv(8, 6, u)), ("11", "0", mv(20.5, 0.5, u)), w)


def cameras():
    w = bpy.data.objects['weight']
    u = ["(frame-%d)/%d" % (x, y - x) for x, y in P.SHOTS]  # 0..1 in each shot
    cam(
        'cam_wide',
        26,
        2.8,
        ("-23+8*%s" % u[0], "-63+4.5*%s" % u[0], "1.1+1.7*%s" % u[0]),
        ("14.2+.8*%s" % u[0], "0", "23.4+.4*%s" % u[0]),
        w,
    )
    cam(
        'cam_sheave',
        34,
        2.0,
        ("-8.2+1.3*%s" % u[1], "-9.8+.5*%s" % u[1], "42.4+.5*%s" % u[1]),
        ("3.0", "0", "43.1"),
        bpy.data.objects['sheave_-1'],
    )
    cam('cam_end', 30, 5.6, ("-46-14*%s" % u[2], "-88-20*%s" % u[2], "9+7*%s" % u[2]), ("16", "0", "21"), w)
    cam('cam_under', 20, 4.0, ("-4.05", "-4.05", "5.6-1.2*%s" % u[2]), ("-1.3", "-1.3", "14.0-3.2*%s" % u[2]), w)


def materials():
    return {
        k: material(k, f)
        for k, f in dict(
            steel=painted((0.085, 0.10, 0.105)),
            brace=painted((0.13, 0.15, 0.15)),
            orange=painted((0.40, 0.105, 0.014), 1.3),
            galv=painted((0.33, 0.34, 0.34), 0.1),
            grate=painted((0.10, 0.10, 0.10), 0.2),
            conc=concrete(),
            hazard=hazard,
            ground=ground,
            hills=hills,
            rope=rope,
            clad=cladding,
            window=windows,
            cont1=painted((0.30, 0.055, 0.03), 0.9),
            cont2=painted((0.03, 0.11, 0.17), 0.7),
            worn=worn_steel,
            grease=grease,
            dust=dust_shader,
            puff=lambda n, p: dust_shader(n, p, True),
            wear1=workwear((0.80, 0.60, 0.02), (0.025, 0.035, 0.07)),
            wear2=workwear((0.85, 0.20, 0.015), (0.05, 0.055, 0.06)),
            skin=lambda n, p: bsdf(n, (0.40, 0.23, 0.16), 0.5),
            boot=lambda n, p: bsdf(n, (0.03, 0.02, 0.014), 0.5),
            glove=lambda n, p: bsdf(n, (0.10, 0.09, 0.075), 0.8),
            helmet=lambda n, p: bsdf(n, (0.72, 0.72, 0.70), 0.28),
            helmet2=lambda n, p: bsdf(n, (0.75, 0.45, 0.02), 0.28),
            rubber=lambda n, p: bsdf(n, (0.015, 0.015, 0.016), 0.6),
            ceramic=lambda n, p: bsdf(n, (0.22, 0.07, 0.035), 0.15),
            stone=lambda n, p: bsdf(n, (0.11, 0.098, 0.085), 0.75),
            bark=lambda n, p: bsdf(n, (0.05, 0.035, 0.025), 0.9),
            needle=lambda n, p: bsdf(n, (0.022, 0.038, 0.017), 0.8),
            lampglow=glow((1, 0.62, 0.30), 30),
            town_warm=switched((1, 0.55, 0.22), 14),
            town_cool=switched((0.8, 0.9, 1), 12),
            led=glow((0.75, 0.88, 1), 25),
            red=glow((1, 0.03, 0.01), 40),
        ).items()
    }


def sun():
    d = (
        SUN_DIR if LOOK['el'] > 0 else Vector((-0.55, -0.60, 0.58))
    )  # at night a weak moon instead of a sun below the horizon
    lamp('SUN', 'sun', (0, 0, 100), LOOK['sun'], LOOK['sun_col'], target=Vector((0, 0, 100)) - d).data.angle = (
        math.radians(1.2)
    )


def town(M):
    """Lights of a town in the valley behind the tower, visible at dusk and at night."""
    r = random.Random(5)
    groups = [Mesh() for _ in range(12)]
    for i in range(520):
        x, y = r.choice((60, 150, 175, 260)) + r.gauss(0, 34), 330 + abs(r.gauss(0, 80))
        s = 0.16 + 0.42 * r.random() ** 3
        groups[i % 12].box(
            (x, y, height(x, y) + r.uniform(13, 21)), (s, s, s), M['town_warm' if r.random() < 0.8 else 'town_cool']
        )
    for i, m in enumerate(groups):
        o = m.obj('town')
        if P.SCENE == 'hook':
            drive(
                o, 'color', "smoothstep(%g,%g,%s)" % (0.5 + 0.27 * i, 0.75 + 0.27 * i, T), 3
            )  # lights come on in groups, 0.5-3.7 s


def build(look='gold', name='test'):
    P.use(name)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    set_look(look)
    rnd = random.Random(2026)
    M = materials()
    world()
    sun()
    if look != 'gold':
        town(M)
    landscape(M, rnd)
    headframe(M)
    weight(M)
    ropes_and_sheaves(M)
    winder_house(M)
    yard(M, rnd)
    workers(M)
    dust(M)
    hf = bpy.data.objects['headframe'].data  # other storage towers in the background
    for x, y, r in ((-95, 205, 0.3), (60, 260, -0.2), (165, 215, 0.15)):
        o = bpy.data.objects.new('far_headframe', hf)
        o.location = (x, y, height(x, y) - 0.5)
        o.rotation_euler.z = r
        bpy.context.scene.collection.objects.link(o)
    for x, y, z in (
        (-5.7, -2.5, 13.0),
        (-5.7, 2.5, 26),
        (0, -5.5, 19.0),
        (0, -5.5, 32),
        (2, -5.4, 37.6),
    ):  # tower floodlights
        q = Mesh()
        q.box((x, y, z), (0.42, 0.30, 0.14), M['steel'])
        q.box((x, y, z - 0.09), (0.34, 0.22, 0.05), M['lampglow'])
        q.obj('tower_lamp')
        lamp(
            'SPOT',
            'tower_light',
            (x, y, z - 0.15),
            1500,
            (1, 0.66, 0.36),
            0.15,
            (x * 0.55, y * 0.55, z - 8),
            spot_size=2.2,
            spot_blend=0.7,
        )
    for x, y in ((-3.5, -3.4), (9, 3.4)):
        q = Mesh()
        q.tube([(x, y, 48.3), (x, y, 48.7)], 0.13, M['red'], 12)
        q.obj('beacon')
    lamp('POINT', 'shaft_light', (0, -3, -4), 1500, (1, 0.62, 0.30), 0.5)
    if name == 'test':
        cameras()
    else:
        film_cameras()
    if name == 'catch':
        landing_dust(M)


MODES = {  # samples, scale %, noise threshold, bounces
    'preview': dict(samples=6, scale=50, threshold=0, bounces=3),
    'production': dict(samples=8, scale=100, threshold=0, bounces=3),
    'cinematic': dict(samples=256, scale=100, threshold=0.015, bounces=8),
}


def configure(mode):
    s = bpy.context.scene
    q = MODES[mode]
    r, c = s.render, s.cycles
    r.engine = 'CYCLES'
    c.device = 'CPU'
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, q['scale']
    r.fps = P.FPS
    s.frame_start, s.frame_end = 1, P.FRAMES
    c.samples = q['samples']
    c.use_adaptive_sampling = q['threshold'] > 0
    c.adaptive_threshold = q['threshold']
    c.adaptive_min_samples = min(16, q['samples'])
    c.max_bounces = q['bounces']
    c.transparent_max_bounces = 8
    c.diffuse_bounces = min(3, q['bounces'])
    c.glossy_bounces = min(3, q['bounces'])
    c.sample_clamp_indirect = 4
    c.sample_clamp_direct = 0
    c.use_light_tree = True
    c.caustics_reflective = False
    c.use_denoising = True
    c.denoiser = 'OPENIMAGEDENOISE'
    c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    c.denoising_prefilter = 'ACCURATE'
    r.use_motion_blur = True
    r.motion_blur_shutter = 0.5
    r.use_persistent_data = True
    r.film_transparent = False
    r.image_settings.file_format = 'OPEN_EXR'
    r.image_settings.color_depth = '16'
    r.image_settings.exr_codec = 'ZIP'
    r.use_file_extension = False
