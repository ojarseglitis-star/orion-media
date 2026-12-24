"""One-time import: MakeHuman CC0 base mesh -> assets/human.npz.  python tools/import_human.py <makehuman/makehuman folder>"""

import json, os, sys
import numpy as np

SRC = sys.argv[1]
verts, faces, group = [], {}, None
for l in open(os.path.join(SRC, 'data/3dobjs/base.obj')):
    p = l.split()
    if not p:
        continue
    if p[0] == 'v':
        verts.append([float(x) for x in p[1:4]])
    elif p[0] == 'g':
        group = p[1]
    elif p[0] == 'f':
        faces.setdefault(group, []).append([int(x.split('/')[0]) - 1 for x in p[1:]])
v = np.array(verts)


def target(name, w):
    for l in open(os.path.join(SRC, 'data/targets/macrodetails', name + '.target')):
        p = l.split()
        if len(p) == 4 and p[0][0] != '#':
            v[int(p[0])] += w * np.array([float(x) for x in p[1:]])


target('caucasian-male-young', 1.0)
target('universal-male-young-averagemuscle-averageweight', 1.0)
rig = json.load(open(os.path.join(SRC, 'data/rigs/default.mhskel')))
wj = json.load(open(os.path.join(SRC, 'data/rigs/default_weights.mhw')))
joint = lambda n: v[rig['joints'][n]].mean(0)
names = list(rig['bones'])
order = []
while len(order) < len(names):
    order += [
        n for n in names if n not in order and (rig['bones'][n]['parent'] in order or not rig['bones'][n]['parent'])
    ]
head = np.array([joint(rig['bones'][n]['head']) for n in order])
parent = [order.index(rig['bones'][n]['parent']) if rig['bones'][n]['parent'] else -1 for n in order]
W = np.zeros((len(v), len(order)), np.float32)
for n, l in wj['weights'].items():
    for i, w in l:
        W[i, order.index(n)] += w

quad = lambda g: np.array([f if len(f) == 4 else f + f[-1:] for f in faces[g]])
F, part = (
    np.concatenate([quad('body'), quad('helper-tights')]),
    np.r_[np.zeros(len(faces['body'])), np.ones(len(faces['helper-tights']))],
)
used = np.unique(F)
remap = -np.ones(len(v), int)
remap[used] = range(len(used))
W = W[used]
bad = np.flatnonzero(W.sum(1) < 0.5)
good = np.flatnonzero(W.sum(1) >= 0.5)
P = v[used]
for i in bad:
    W[i] = W[good[((P[good] - P[i]) ** 2).sum(1).argmin()]]  # helper vertices: weights of the nearest weighted vertex
print('without weights:', int((W.sum(1) < 0.5).sum()), 'of', len(used))
W /= np.maximum(W.sum(1, keepdims=True), 1e-6)
top4 = np.argsort(-W, 1)[:, :4]
w4 = np.take_along_axis(W, top4, 1)
w4 /= np.maximum(w4.sum(1, keepdims=True), 1e-6)
conv = lambda a: np.stack([a[:, 0], -a[:, 2], a[:, 1]], 1) * 0.1  # dm, Y up -> m, Z up; face towards -Y
V, H = conv(v[used]), conv(head)
z0 = V[:, 2].min()
V[:, 2] -= z0
H[:, 2] -= z0
print('height %.2f m, vertices %d, faces %d' % (V[:, 2].max(), len(V), len(F)))
np.savez_compressed(
    'assets/human.npz',
    v=V.astype('f4'),
    f=remap[F].astype('i4'),
    part=part.astype('i1'),
    bone=top4.astype('i2'),
    weight=w4.astype('f4'),
    head=H.astype('f4'),
    parent=np.array(parent, 'i2'),
    names=np.array(order),
)
