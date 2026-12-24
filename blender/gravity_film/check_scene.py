"""Blender tests, not part of CI because they need bpy:  cd blender/gravity_film && python -m pytest -q check_scene.py"""

import math, os, re
import numpy as np, OpenEXR, pytest
import frames, physics as P


@pytest.fixture(scope='module')
def sc():
    import bpy, scene

    scene.build()
    scene.configure('preview')
    return bpy


def at(bpy, f):
    s = bpy.context.scene
    s.frame_set(f)
    return bpy.context.evaluated_depsgraph_get()


def test_rope_length_is_conserved():
    for f in (1, 100, P.FRAMES):
        paid_out = P.hanging_rope(f) - P.hanging_rope(1)
        assert paid_out == pytest.approx(-P.sheave_angle(f) * P.SHEAVE_R)  # no slip on the sheave


def test_engineering_limits():
    assert P.MASS == pytest.approx(420e3) and P.power_w() == pytest.approx(8.24e6, rel=0.01)
    assert P.safety_factor() > 5 and 2 * P.SHEAVE_R / P.ROPE_D >= 80


def test_rope_is_tangent():
    a, s, d = P.rope_tangents()
    L = (d[0] - s[0], d[1] - s[1])
    assert abs(L[0] * math.cos(a) + L[1] * math.sin(a)) < 1e-9


def test_shots_cover_every_frame():
    assert [f for a, b in P.SHOTS for f in range(a, b + 1)] == list(range(1, P.FRAMES + 1))


def test_scene_follows_physics(sc):
    for f in (1, 97, P.FRAMES):
        dg = at(sc, f)
        o = {n: sc.data.objects[n].evaluated_get(dg) for n in ('weight', 'sheave_1', 'rope_vertical')}
        assert o['weight'].matrix_world.translation.z == pytest.approx(P.weight_z(f), abs=1e-3)
        assert o['sheave_1'].rotation_euler.y == pytest.approx(P.sheave_angle(f), abs=1e-4)
        assert o['rope_vertical'].scale.z == pytest.approx(P.hanging_rope(f), abs=1e-3)


def test_sheave_turns_with_the_rope(sc):
    from mathutils import Vector

    p = [
        sc.data.objects['sheave_1'].evaluated_get(at(sc, f)).matrix_world @ Vector((-P.SHEAVE_R, 0, 0)) for f in (1, 2)
    ]
    assert (p[1].z - p[0].z) * P.FPS == pytest.approx(
        -P.SPEED, rel=0.01
    )  # the rope side moves down at the speed of the weight


def tree(bpy, dg, n, dz=0.0):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    o = bpy.data.objects[n].evaluated_get(dg)
    m = o.to_mesh()
    t = BVHTree.FromPolygons(
        [o.matrix_world @ v.co + Vector((0, 0, dz)) for v in m.vertices], [tuple(p.vertices) for p in m.polygons]
    )
    o.to_mesh_clear()
    return t


def test_weight_clears_tower_over_30_m_drop(sc):
    """The narration promises a 30 m drop: block centre from 33.5 m to 3.5 m."""
    dg = at(sc, 1)
    tower = [tree(sc, dg, n) for n in ('headframe', 'land', 'shaft')]
    hits = {}
    for z in (33.5, 30, 24, 18, 12, 6, 3.5):
        for n in ('weight_core', 'weight_frame', 'weight_hardware'):
            k = [len(t.overlap(tree(sc, dg, n, z - P.weight_z(1)))) for t in tower]
            if any(k):
                hits[z, n] = k
    assert not hits


def test_ropes_clear_the_tower(sc):
    dg = at(sc, P.FRAMES)
    tower = tree(sc, dg, 'headframe')
    assert not [
        o.name
        for o in sc.data.objects
        if o.name.startswith(('rope_vertical', 'rope_static')) and tower.overlap(tree(sc, dg, o.name))
    ]


def test_walker_feet_match_speed(sc):
    """One or two gait shapes are always active and their weights add up to 1."""
    for f in (1, 33, 77, 150):
        at(sc, f)
        k = [b.value for b in sc.data.objects['worker_walk'].data.shape_keys.key_blocks[1:]]
        assert sum(k) == pytest.approx(1, abs=1e-3) and sum(v > 1e-4 for v in k) <= 2


def test_resume_skips_good_and_redoes_broken(tmp_path):
    img = np.ones((8, 8, 3), np.float32)
    OpenEXR.File({'type': OpenEXR.scanlineimage}, {'RGB': img}).write(str(tmp_path / 'f0001.exr'))
    data = (tmp_path / 'f0001.exr').read_bytes()
    (tmp_path / 'f0002.exr').write_bytes(data[: len(data) // 2])
    assert frames.pending([1, 2, 3], tmp_path) == [2, 3]


FILM = {'charge': 300, 'discharge': 240, 'power': 270, 'catch': 300}  # frames from the narration timings


def test_film_scenes_match_narration_and_physics():
    try:
        for name, frames in FILM.items():
            P.use(name)
            z = [P.weight_z(f) for f in range(1, P.FRAMES + 1)]
            v = [(b - a) * P.FPS for a, b in zip(z, z[1:])]
            assert (
                P.FRAMES == frames
                and max(map(abs, v)) <= P.SPEED + 1e-6
                and 3.5 - 1e-6 <= min(z)
                and max(z) <= 33.5 + 1e-6
            )
            assert (
                max(abs(b - a) * P.FPS for a, b in zip(v, v[1:])) <= 0.8 + 1e-6
            )  # no jerks: acceleration up to 0.8 m/s2
        P.use('charge')
        assert P.weight_z(300) == pytest.approx(33.5)
        P.use('catch')
        assert P.weight_z(300) == pytest.approx(3.5) and P.weight_z(160) == pytest.approx(3.5) and P.weight_z(158) > 3.5
    finally:
        P.use('test')


def test_waiting_scenes_have_the_right_length():
    try:
        for name, frames, look in (('hook', 240, 'dusk'), ('scale', 330, 'gold'), ('close', 180, 'night')):
            P.use(name)
            assert (P.FRAMES, P.LOOK) == (frames, look) and 3.5 - 1e-6 <= P.weight_z(frames) <= 33.5
    finally:
        P.use('test')


def test_end_card_names_the_ai_voice():
    import post

    assert 'AI-generated voice' in post.overlay('close', 1080) and post.overlay('charge', 1080) == ''
    for height in (540, 1080):  # the preview is half size; the notice must stay inside the picture
        lines = [int(y) for y in re.findall(r':y=(\d+):', post.overlay('close', height))]
        assert len(lines) == 4 and 0.7 * height < min(lines) and max(lines) < 0.9 * height


def test_post_exposure_matches_looks():
    import post, scene

    assert post.EXPOSURE == {k: v['exposure'] for k, v in scene.LOOKS.items()}


@pytest.mark.parametrize('name', FILM)
def test_film_drivers_follow_physics(name):
    import bpy, scene

    try:
        scene.build('gold', name)
        for f in (1, 40, 120, P.FRAMES):
            dg = at(bpy, f)
            g = lambda n: bpy.data.objects[n].evaluated_get(dg)
            assert g('weight').matrix_world.translation.z == pytest.approx(P.weight_z(f), abs=1e-3)
            assert g('sheave_1').rotation_euler.y == pytest.approx(P.sheave_angle(f), abs=1e-3)
    finally:
        P.use('test')


def test_drum_follows_rope():
    import bpy, hall

    try:
        P.use('discharge')
        hall.build()
        dg = at(bpy, 240)
        assert bpy.data.objects['drum'].evaluated_get(dg).rotation_euler.y * P.DRUM_R == pytest.approx(
            -P.drop(240), abs=1e-3
        )
    finally:
        P.use('test')


def test_encoder_reads_real_frames(tmp_path, monkeypatch):
    """The CI tests replace post.py; this one runs it on real EXR files and reads the clip back."""
    import make_clip, post

    P.use('close')
    monkeypatch.setattr(P, 'FRAMES', 3)
    img = np.full((108, 192, 3), 0.2, np.float32)
    for f in (1, 2, 3):
        OpenEXR.File({'type': OpenEXR.scanlineimage}, {'RGB': img}).write(str(tmp_path / ('f%04d.exr' % f)))
    post.still(tmp_path, 2, tmp_path / 'still.png')
    assert (tmp_path / 'still.png').stat().st_size > 0
    post.encode(tmp_path, tmp_path / 'clip.mp4')
    facts = make_clip.probe(tmp_path / 'clip.mp4')
    P.use('test')
    assert (facts['frames'], facts['width'], facts['height'], facts['pix_fmt']) == (3, 192, 108, 'yuv420p')
