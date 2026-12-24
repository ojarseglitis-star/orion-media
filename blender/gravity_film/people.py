"""Workers for scale: MakeHuman CC0 body with overalls, vest, boots, gloves and helmet. Poses and gait are computed here."""

import math, os
import numpy as np
import bpy

D = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets/human.npz'))
NAMES = [str(n) for n in D['names']]
IDX = {n: i for i, n in enumerate(NAMES)}
SKIN, WEAR, BOOT, GLOVE, HELMET = range(5)


def _kind():
    """Face material from the dominant bone; body parts under the clothes are dropped."""
    f, part = D['f'], D['part']
    dom = D['bone'][:, 0][f[:, 0]]
    n = np.array(NAMES)[dom]
    has = lambda *k: np.array([any(x in s for x in k) for s in n])
    foot, hand = has('foot', 'toe'), has('wrist', 'finger', 'metacarpal')
    trunk = has('spine', 'clavicle', 'breast', 'shoulder', 'pelvis', 'root', 'arm', 'leg')
    kind = np.full(len(f), -1)
    kind[(part == 0) & ~foot & ~hand & ~trunk] = SKIN
    kind[(part == 0) & hand] = GLOVE
    kind[(part == 1) & foot] = BOOT
    kind[(part == 1) & ~foot] = WEAR
    return kind


def normals(v, f):
    n = np.cross(v[f[:, 2]] - v[f[:, 0]], v[f[:, 3]] - v[f[:, 1]])
    out = np.zeros_like(v)
    for k in range(4):
        np.add.at(out, f[:, k], n)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def dressed():
    """Rest mesh with the thickness and folds of the clothes."""
    f, kind = D['f'], _kind()
    v = D['v'].astype(float).copy()
    n = normals(v, D['f'][D['part'] == 1])
    nb = normals(v, D['f'][D['part'] == 0])
    wear, boot, glove = (np.unique(f[kind == k]) for k in (WEAR, BOOT, GLOVE))
    z = v[:, 2]
    x, y = v[:, 0], v[:, 1]
    fold = np.sin(z * 58 + 9 * np.sin(x * 21) + 5 * y * 14) * 0.5 + np.sin(z * 31 - x * 40 + 4 * np.sin(y * 30)) * 0.5
    joint = (
        np.exp(-(((z - 0.50) / 0.10) ** 2))
        + np.exp(-(((z - 0.16) / 0.09) ** 2))
        + np.exp(-(((z - 0.90) / 0.09) ** 2))
        + 0.8 * np.exp(-(((np.abs(x) - 0.36) / 0.07) ** 2)) * (np.abs(x) > 0.25)
    )
    thick = (
        0.016
        + 0.010 * np.exp(-(((z - 0.22) / 0.16) ** 2))
        + (0.3 + joint) * 0.012 * fold
        + 0.016 * ((z > 0.86) & (np.abs(x) < 0.19) & (z < 1.45))
    )
    v[wear] += n[wear] * thick[wear, None]
    v[boot] += n[boot] * 0.013
    low = boot[v[boot, 2] < 0.012]
    v[low, 2] = -0.004  # flat sole
    v[glove] += nb[glove] * 0.004
    keep = kind >= 0
    return v, f[keep], kind[keep]


def rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if not isinstance(axis, str):  # free axis (Rodrigues' formula)
        x, y, z = axis
        K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
        return np.eye(3) + s * K + (1 - c) * K @ K
    i = 'xyz'.index(axis)
    j, k = (i + 1) % 3, (i + 2) % 3
    m = np.eye(3)
    m[j, j] = m[k, k] = c
    m[j, k] = -s
    m[k, j] = s
    return m


def skin(v, pose, lift=0.0):
    """Linear skinning; pose = {bone: [(axis, degrees), ...]} about world axes in the rest pose."""
    H, par = D['head'].astype(float), D['parent']
    G = [None] * len(NAMES)
    for i, n in enumerate(NAMES):
        R = np.eye(3)
        for ax, deg in pose.get(n, ()):
            R = rot(ax, deg) @ R
        L = np.eye(4)
        L[:3, :3] = R
        L[:3, 3] = H[i] - R @ H[i]
        G[i] = L if par[i] < 0 else G[par[i]] @ L
    G = np.array(G)
    h = np.c_[v, np.ones(len(v))]
    out = np.zeros_like(v)
    for k in range(4):
        out += D['weight'][:, k, None] * np.einsum('nij,nj->ni', G[D['bone'][:, k]], h)[:, :3]
    out[:, 2] += lift
    return out, G


def arms(l=(0, 0), r=(0, 0), spread=36):
    """(shoulder forward, elbow bent) in degrees for each arm."""
    p = {}
    for s, (fwd, bend), q in (('L', l, 1), ('R', r, -1)):
        side = D['head'][IDX['finger5-1.' + s]] - D['head'][IDX['finger2-1.' + s]]
        side = side / np.linalg.norm(side) * q  # finger curl
        for k in range(2, 6):
            for j, g in ((1, 28), (2, 34), (3, 22)):
                p['finger%d-%d.%s' % (k, j, s)] = [(side, g)]
        p['upperarm01.' + s] = [('y', q * spread), ('x', -fwd)]
        p['lowerarm01.' + s] = [('x', -bend)]
    return p


STAND = {
    **arms((4, 0), (2, 6)),
    'upperleg01.L': [('y', 4)],
    'upperleg01.R': [('y', -2), ('x', -5)],
    'lowerleg01.R': [('x', 7)],
    'head': [('x', 4)],
}
LOOKUP = {
    **arms((10, 62), (10, 66)),
    'spine05': [('x', -3)],
    'neck01': [('x', -10)],
    'head': [('x', -14), ('z', 8)],
    'upperleg01.R': [('y', -4)],
    'upperleg01.L': [('y', 3)],
}
RAIL = {
    **arms((34, 14), (34, 14), 26),
    'spine04': [('x', 9)],
    'neck01': [('x', -4)],
    'head': [('x', -10), ('z', 14)],
    'upperleg01.R': [('y', -4)],
    'upperleg01.L': [('y', 4), ('x', -9)],
    'lowerleg01.L': [('x', 12)],
}


def walk(ph):
    """Gait phase 0..1 (one double step)."""
    a = ph * math.tau
    p = arms((-20 * math.cos(a), 12), (20 * math.cos(a), 12))
    for s, q in (('L', 0), ('R', math.pi)):
        c = a + q
        p['upperleg01.' + s] = [('y', 5 if s == 'L' else -5), ('x', -(24 * math.cos(c) + 5))]
        knee = 8 + 46 * max(0, math.sin(c + math.pi)) ** 1.5
        p['lowerleg01.' + s] = [('x', knee)]
        p['foot.' + s] = [('x', 24 * math.cos(c) + 5 - knee + 6)]
    p['spine05'] = [('x', 4), ('z', 5 * math.cos(a))]
    return p


def helmet():
    vs, fs, n, m = [], [], 28, 9
    for i in range(m + 1):
        t = i / m * math.pi / 2
        for k in range(n):
            a = k * math.tau / n
            r = math.cos(t) ** 0.75
            ridge = 1 + 0.035 * math.exp(-((math.sin(a) and abs(math.cos(a)) / 0.16) ** 2))
            vs.append((0.112 * r * math.cos(a), 0.136 * r * math.sin(a), 0.128 * math.sin(t) ** 0.9 * ridge))
    o = len(vs)
    for w, z in ((1.0, 0), (1.05, -0.006), (1.045, -0.011)):
        for k in range(n):
            a = k * math.tau / n
            peak = max(0, -math.sin(a)) ** 3 * 0.042 * (w > 1.02)
            vs.append((0.112 * w * math.cos(a), 0.136 * w * math.sin(a) - peak, z - peak * 0.25))
    ring = lambda b, i: [
        (b + i * n + k, b + i * n + (k + 1) % n, b + (i + 1) * n + (k + 1) % n, b + (i + 1) * n + k) for k in range(n)
    ]
    for i in range(m):
        fs += ring(0, i)
    for i in range(2):
        fs += ring(o, i)
    return np.array(vs), fs


def add(name, poses, mats, loc, heading, driver=None, scale=1.0):
    """poses: one pose or several; driver(k) gives the weight expression of shape k. Heading 0 looks along -Y."""
    base, f, kind = dressed()
    hv, hf = helmet()
    hi = IDX['head']
    top = base[np.unique(f[kind == SKIN])]
    top = top[top[:, 2] > 1.62]
    c = np.array([0, (top[:, 1].min() + top[:, 1].max()) / 2 + 0.004, 1.668])
    used = np.unique(f)
    re = -np.ones(len(base), int)
    re[used] = range(len(used))

    def shape(p):
        v, G = skin(base, p)
        v = v[used]
        h = (hv @ rot('x', 6).T) + c
        h = (G[hi] @ np.c_[h, np.ones(len(h))].T).T[:, :3]
        soles = v[:, 2].min()
        r = np.r_[v, h]
        r[:, 2] -= soles
        return r

    S = [shape(p) for p in poses]
    faces = [tuple(dict.fromkeys(q)) for q in re[f].tolist()] + [tuple(int(i) + len(used) for i in q) for q in hf]
    me = bpy.data.meshes.new(name)
    me.from_pydata(S[0].tolist(), [], faces)
    for m in mats:
        me.materials.append(m)
    me.polygons.foreach_set('material_index', np.r_[kind, np.full(len(hf), HELMET)])
    me.shade_smooth()
    rest = np.r_[D['v'][used], hv + c]
    at = me.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
    at.data.foreach_set('vector', rest.astype('f4').ravel())
    dom = np.array(NAMES)[D['bone'][used, 0]]
    torso = np.array([any(k in s for k in ('spine', 'clavicle', 'breast', 'shoulder', 'neck')) for s in dom], 'f4')
    me.attributes.new('torso', 'FLOAT', 'POINT').data.foreach_set('value', np.r_[torso, np.zeros(len(hv), 'f4')])
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    o.rotation_euler.z = math.radians(heading)
    o.scale = (scale,) * 3
    if len(S) > 1:
        o.shape_key_add(name='Basis')
        for k, s in enumerate(S):
            sk = o.shape_key_add(name='p%d' % k)
            sk.data.foreach_set('co', s.astype('f4').ravel())
            fc = sk.driver_add('value')
            fc.driver.type = 'SCRIPTED'
            fc.driver.expression = driver(k)
    return o
