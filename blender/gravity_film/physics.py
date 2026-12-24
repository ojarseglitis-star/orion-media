"""Physical model and shot list. The only source of motion: the scene and the tests use exactly these values."""

import math

G = 9.81
FPS = 30

# Scenes: shots (camera, frames); motion = (start height m, direction +1 down / -1 up, phases).
# Phases (t0, ta, t1, tb): speed rises to SPEED in ta seconds from t0 and falls to 0 in tb seconds from t1.
# Scene lengths follow the approved narration, so other timings need new shots here.
CRUISE = (-60, 1, 1e4, 1)
SCENES = {
    'test': dict(shots=[('cam_wide', 105), ('cam_sheave', 60), ('cam_under', 75)], motion=(27.0, 1, CRUISE)),
    'charge': dict(shots=[('charge_wide', 150), ('charge_top', 150)], motion=(22.0, -1, (-60, 1, 4.5, 2.5))),
    'discharge': dict(shots=[('discharge_sheave', 135), ('discharge_hall', 105)], motion=(33.5, 1, (0.5, 2.5, 1e4, 1))),
    'power': dict(shots=[('power_under', 150), ('power_ground', 120)], motion=(26.0, 1, CRUISE)),
    'catch': dict(shots=[('catch_land', 210), ('catch_wide', 90)], motion=(11.6, 1, (-60, 1, 2.8, 2.5))),
    'hook': dict(shots=[('hook_dusk', 135), ('hook_weight', 105)], motion=(31.0, 1, CRUISE), look='dusk'),
    'scale': dict(shots=[('reservoir', 330)], motion=(3.5, 1, (1e4, 1, 2e4, 1))),
    'close': dict(shots=[('close_night', 180)], motion=(26.0, 1, CRUISE), look='night'),
}

# Weight: concrete block in a steel frame
W, D, H = 5.0, 5.0, 7.0  # m
DENSITY = 2400.0  # kg/m3, ordinary concrete
MASS = W * D * H * DENSITY  # kg
SPEED = 2.0  # m/s, steady lowering
YOKE = 1.6  # rope attachment above the top of the block, m

# Ropes and sheaves
ROPES = 8
ROPE_D = 0.06  # m
ROPE_BREAK_N = 2.9e6  # approximate breaking load of a 60 mm steel rope
SHEAVE_R = 3.0
DRUM_R = 2.5
SHEAVE_X, SHEAVE_Z = SHEAVE_R, 43.0  # the rope falls exactly above the centre of the weight (x=0)
DRUM_X, DRUM_Z = 50.0, 6.0


def t(frame):
    return (frame - 1) / FPS


def _travel(x):
    q = lambda y: max(0.0, y) ** 2 / 2
    t0, ta, t1, tb = PHASE
    return SPEED * ((q(x - t0) - q(x - t0 - ta)) / ta - (q(x - t1) - q(x - t1 - tb)) / tb)


def drop(frame):
    """Metres down since frame 1 of the scene (negative when the weight rises)."""
    return DIR * (_travel(t(frame)) - _travel(0.0))


def drop_expr():
    """The same formula as drop(), as a Blender driver expression."""
    T = '((frame-1)/%d)' % FPS
    q = lambda s: 'pow(max(0,%s-%g),2)/2' % (T, s)
    t0, ta, t1, tb = PHASE
    return '(%d*(%g*((%s-%s)/%g-(%s-%s)/%g)-%.9g))' % (
        DIR,
        SPEED,
        q(t0),
        q(t0 + ta),
        ta,
        q(t1),
        q(t1 + tb),
        tb,
        _travel(0.0),
    )


def weight_z(frame):
    return Z0 - drop(frame)


def yoke_z(frame):
    return weight_z(frame) + H / 2 + YOKE


def hanging_rope(frame):
    return SHEAVE_Z - yoke_z(frame)


def sheave_angle(frame):
    return -drop(frame) / SHEAVE_R  # about +Y; the left side moves down


def power_w():
    return MASS * G * SPEED


def safety_factor():
    return ROPES * ROPE_BREAK_N / (MASS * G)


def rope_tangents():
    """Common outer tangent of the sheave and the drum, both from above."""
    dx, dz = DRUM_X - SHEAVE_X, DRUM_Z - SHEAVE_Z
    L = math.hypot(dx, dz)
    a = math.atan2(dz, dx) + math.acos((SHEAVE_R - DRUM_R) / L)
    n = (math.cos(a), math.sin(a))
    return (
        a,
        (SHEAVE_X + SHEAVE_R * n[0], SHEAVE_Z + SHEAVE_R * n[1]),
        (DRUM_X + DRUM_R * n[0], DRUM_Z + DRUM_R * n[1]),
    )


def camera(frame):
    return next(c for c, (a, b) in zip(CAMERAS, SHOTS) if a <= frame <= b)


def use(name):
    """Select a scene: frame count, shots and motion."""
    global SCENE, FRAMES, SHOTS, CAMERAS, Z0, DIR, PHASE, LOOK
    c = SCENES[name]
    SCENE = name
    SHOTS, CAMERAS, a = [], [], 1
    for cam, n in c['shots']:
        SHOTS.append((a, a + n - 1))
        CAMERAS.append(cam)
        a += n
    FRAMES = a - 1
    LOOK = c.get('look', 'gold')
    Z0, DIR, PHASE = c['motion']


use('test')
