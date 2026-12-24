"""Three-frame 1920x1080 Cycles test of an original gravity-storage scene (issue #22).

    blender -b --python-exit-code 1 -P blender/g01_frame_test.py -- OUT --samples 32 128
    python blender/g01_frame_test.py OUT --samples 32 128        # Python 3.11 with bpy 4.5.18

    ... OUT --samples 32 --animation        # all 120 frames; run again to resume
    ... OUT --samples 32 --frames 58 59 60  # only these frames, if not done yet

Writes PNG stills and frames.json (times, samples, versions, hashes, licences).
No downloads, no external assets. Nothing is published.
"""
import argparse
import hashlib
import json
import math
import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

FPS, FRAMES = 24, 120
TEST_FRAMES = (0, 60, 119)
WIDTH, HEIGHT = 1920, 1080
DRUM_RADIUS, DRUM_Z = 0.6, 7.0
ROPE_RADIUS = 0.035
ROPE_X = (-0.7, 0.7)                    # two ropes, one near each end of the drum
WEIGHT_SIZE = (2.2, 1.6, 1.6)
TOP_Z, BOTTOM_Z = 5.0, 1.4              # centre of the weight
GEAR_MODULE, GEAR_TEETH, PINION_TEETH = 0.05, 36, 12        # pitch radius = module * teeth / 2
PRESSURE_ANGLE = math.radians(25)       # 12 teeth would be undercut at the usual 20 degrees
BACKLASH = 0.002                        # tooth thickness taken off at the pitch circle
GEAR_RATIO = GEAR_TEETH / PINION_TEETH  # generator turns per drum turn
GEAR_DISTANCE = GEAR_MODULE * (GEAR_TEETH + PINION_TEETH) / 2
ROPE_PITCH = 2.2 * ROPE_RADIUS          # sideways step of the winding per drum turn
ROPE_TURNS = 5.25                       # turns on the drum at frame 0
WIND = math.hypot(DRUM_RADIUS + ROPE_RADIUS, ROPE_PITCH / math.tau)     # rope length per radian of winding
MARK_EVERY, MARK_LENGTH = 0.5, 0.12     # painted bands on the rope, measured from the weight


def weight_z(frame):
    """Controlled lowering: smooth start and stop, never upwards."""
    u = min(max(frame / (FRAMES - 1), 0.0), 1.0)
    return TOP_Z + (BOTTOM_Z - TOP_Z) * u * u * (3 - 2 * u)


def rope_shift(angle):
    """Outward distance from the lug to the point where the rope leaves the drum; centred over the cycle."""
    full = (TOP_Z - BOTTOM_Z) / WIND
    return ROPE_PITCH * (angle - full / 2) / math.tau


def hanging_length(frame, angle):
    """Straight rope from the drum to the top of the weight."""
    return math.hypot(DRUM_Z - weight_z(frame) - WEIGHT_SIZE[2] / 2, rope_shift(angle))


def drum_angle(frame):
    """Radians unwound, so that the rope neither stretches nor slips on the drum."""
    angle = 0.0
    for _ in range(8):      # the sideways shift changes the length by under 1 mm, so this converges at once
        angle = (hanging_length(frame, angle) - hanging_length(0, 0.0)) / WIND
    return angle


def rope_length():
    return ROPE_TURNS * math.tau * WIND + hanging_length(0, 0.0)


def rope_point(s, frame, x):
    """Centre of the rope at length s from its clamp on the drum. x is the lug; the clamp is on the outer side."""
    angle = drum_angle(frame)
    out = math.copysign(1, x)
    on_drum = rope_length() - hanging_length(frame, angle)
    if s <= on_drum:
        a = (on_drum - s) / WIND        # back from the tangent point, up over the drum
        r = DRUM_RADIUS + ROPE_RADIUS
        return x + out * (rope_shift(angle) + ROPE_PITCH * a / math.tau), -r * math.cos(a), DRUM_Z + r * math.sin(a)
    u = (s - on_drum) / hanging_length(frame, angle)
    bottom = weight_z(frame) + WEIGHT_SIZE[2] / 2
    return x + out * rope_shift(angle) * (1 - u), rope_y(), DRUM_Z + (bottom - DRUM_Z) * u


def rope_y():
    """The weight hangs directly under the tangent point, so the ropes hang straight down in this axis."""
    return -(DRUM_RADIUS + ROPE_RADIUS)


def gear_outline(teeth, phase=0.0, steps=6):
    """Counter-clockwise outline of an involute spur gear; with phase 0 a tooth is centred on angle 0."""
    pitch = GEAR_MODULE * teeth / 2
    base, tip, root = pitch * math.cos(PRESSURE_ANGLE), pitch + GEAR_MODULE, pitch - 1.25 * GEAR_MODULE

    def involute(angle):
        return math.tan(angle) - angle

    def half_width(radius):
        return (math.pi / (2 * teeth) - BACKLASH / (2 * pitch) + involute(PRESSURE_ANGLE)
                - involute(math.acos(min(base / radius, 1))))

    start = max(base, root)
    flank = [(start + (tip - start) * i / steps, half_width(start + (tip - start) * i / steps)) for i in range(steps + 1)]
    if root < base:
        flank.insert(0, (root, half_width(base)))       # straight down from the base circle to the root
    points = []
    for k in range(teeth):
        centre = phase + k * math.tau / teeth
        points += [(radius, centre - half) for radius, half in flank]
        points += [(radius, centre + half) for radius, half in reversed(flank)]
    return [(radius * math.cos(a), radius * math.sin(a)) for radius, a in points]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def image_sha256(path):
    """Hash of a PNG's size and pixel data only; None if it is damaged.

    Some storage adds metadata chunks to PNG files, which changes the file hash but not the image.
    """
    data, digest, i = Path(path).read_bytes(), hashlib.sha256(), 8
    while data[:8] == b'\x89PNG\r\n\x1a\n' and i + 12 <= len(data):
        length, kind = struct.unpack('>I4s', data[i:i + 8])
        body = data[i + 8:i + 8 + length]
        if data[i + 8 + length:i + 12 + length] != struct.pack('>I', zlib.crc32(kind + body)):
            return None
        if kind in (b'IHDR', b'IDAT'):
            digest.update(body)
        if kind == b'IEND':
            return digest.hexdigest()
        i += 12 + length
    return None


def pending(rows, output, frames, samples):
    """Frames still to render: a frame counts as done only if its image matches the recorded hash."""
    done = {r['frame'] for r in rows if r['samples'] == samples and (output / r['file']).is_file()
            and image_sha256(output / r['file']) == r['image_sha256']}
    return [f for f in frames if f not in done]


def write_json(path, value):
    part = path.with_suffix('.part')
    part.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    part.replace(path)


def build(bpy):
    from mathutils import Matrix, Vector
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    def material(name, color, metallic, roughness, emission=0.0):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        s = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs
        s['Base Color'].default_value = (*color, 1)
        s['Metallic'].default_value = metallic
        s['Roughness'].default_value = roughness
        if emission:
            s['Emission Color'].default_value = (*color, 1)
            s['Emission Strength'].default_value = emission
        return m

    def concrete_material(name, panel=None):
        """Cast concrete in metres: stains, grain, air holes and, with panel=(axes, width, height), joints."""
        m = material(name, (0.22, 0.22, 0.21), 0, 0.85)
        nodes, link = m.node_tree.nodes, m.node_tree.links.new
        shader = next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')
        position = nodes.new('ShaderNodeTexCoord').outputs['Object']

        def ramp(value, low, high, dark, light):
            n = nodes.new('ShaderNodeMapRange')
            for key, v in zip(('From Min', 'From Max', 'To Min', 'To Max'), (low, high, dark, light)):
                n.inputs[key].default_value = v
            link(value, n.inputs['Value'])
            return n.outputs['Result']

        def math_node(a, b, operation='MULTIPLY'):
            n = nodes.new('ShaderNodeMath')
            n.operation = operation
            link(a, n.inputs[0])
            link(b, n.inputs[1])
            return n.outputs[0]

        def noise(scale, detail):
            n = nodes.new('ShaderNodeTexNoise')
            n.inputs['Scale'].default_value, n.inputs['Detail'].default_value = scale, detail
            link(position, n.inputs['Vector'])
            return n.outputs[0]

        cells = nodes.new('ShaderNodeTexVoronoi')
        cells.inputs['Scale'].default_value = 5
        link(position, cells.inputs['Vector'])
        holes = math_node(ramp(cells.outputs['Distance'], 0.06, 0.12, 0, 1),      # only in some areas
                          ramp(noise(1.7, 2), 0.42, 0.52, 1, 0), 'MAXIMUM')
        grain = noise(14, 6)
        shade = math_node(ramp(noise(0.9, 5), 0.3, 0.7, 0.6, 1.3), ramp(grain, 0.3, 0.7, 0.8, 1.2))
        shade = math_node(shade, ramp(holes, 0, 1, 0.45, 1))
        height = math_node(ramp(grain, 0, 1, 0.6, 1), holes)
        if panel:
            axes, width, tall = panel
            split, flat = nodes.new('ShaderNodeSeparateXYZ'), nodes.new('ShaderNodeCombineXYZ')
            link(position, split.inputs[0])
            for i, axis in enumerate(axes):
                link(split.outputs[axis], flat.inputs[i])
            joints = nodes.new('ShaderNodeTexBrick')
            joints.offset = 0
            for key, v in (('Scale', 1), ('Brick Width', width), ('Row Height', tall), ('Mortar Size', 0.018)):
                joints.inputs[key].default_value = v
            link(flat.outputs[0], joints.inputs['Vector'])
            shade = math_node(shade, ramp(joints.outputs['Fac'], 0, 1, 1, 0.4))
            height = math_node(height, ramp(joints.outputs['Fac'], 0, 1, 1, 0))
        tint = nodes.new('ShaderNodeVectorMath')
        tint.operation = 'SCALE'
        tint.inputs[0].default_value = (0.22, 0.22, 0.21)
        link(shade, tint.inputs['Scale'])
        link(tint.outputs[0], shader.inputs['Base Color'])
        bump = nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value, bump.inputs['Distance'].default_value = 1, 0.03
        link(height, bump.inputs['Height'])
        link(bump.outputs[0], shader.inputs['Normal'])
        return m

    concrete = concrete_material('concrete')
    wall = concrete_material('wall concrete', ('XZ', 2.4, 1.2))
    ground = concrete_material('floor concrete', ('XY', 4, 4))
    steel = material('steel', (0.45, 0.47, 0.5), 1, 0.35)
    dark = material('dark steel', (0.06, 0.07, 0.08), 1, 0.45)
    yellow = material('safety yellow', (0.8, 0.42, 0.03), 0, 0.5)
    green = material('generator green', (0.03, 0.25, 0.14), 0.2, 0.45)
    rope_steel = material('rope steel', (0.3, 0.31, 0.33), 1, 0.45)
    paint = material('rope mark', (0.85, 0.8, 0.7), 0, 0.6)
    lamp = material('indicator', (0.1, 1.0, 0.35), 0, 0.5, 8)

    def finish(obj, name, mat, parent=None, bevel=0.0):
        obj.name = name
        obj.data.materials.append(mat)
        if bevel:
            b = obj.modifiers.new('bevel', 'BEVEL')
            b.width, b.segments = bevel, 3
        if parent:
            obj.parent = parent
        return obj

    def box(name, size, at, mat, parent=None, bevel=0.02):
        bpy.ops.mesh.primitive_cube_add(size=1, location=at)
        obj = bpy.context.object
        obj.scale = size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        return finish(obj, name, mat, parent, bevel)

    def cylinder(name, radius, length, at, mat, axis='X', parent=None, bevel=0.01):
        turn = {'X': (0, math.pi / 2, 0), 'Y': (math.pi / 2, 0, 0), 'Z': (0, 0, 0)}[axis]
        bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=length, vertices=64, location=at, rotation=turn)
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
        obj = bpy.context.object
        for face in obj.data.polygons:
            face.use_smooth = len(face.vertices) == 4
        return finish(obj, name, mat, parent, bevel)

    def empty(name, at):
        obj = bpy.data.objects.new(name, None)
        obj.location = at
        scene.collection.objects.link(obj)
        return obj

    # Hall and frame
    box('floor', (60, 40, 0.2), (0, 0, -0.1), ground, bevel=0)
    box('back wall', (60, 0.3, 14), (0, 5, 7), wall, bevel=0)
    for x in (-2.6, 2.6):
        for y in (-1.6, 1.0):
            box('column', (0.3, 0.3, 6.4), (x, y, 3.2), yellow)
        box('side beam', (0.35, 3.2, 0.35), (x, -0.3, 6.3), yellow)
        box('bearing', (0.3, 0.6, 1.0), (x, 0, 6.9), dark)
    box('rear beam', (5.5, 0.3, 0.35), (0, 1.0, 6.3), yellow)
    for x in (-1.25, 1.25):
        box('guide rail', (0.08, 0.12, 6.2), (x, rope_y(), 3.1), steel)

    # Drum, gears and generator. Every rotating part has off-axis marks, so rotation is visible.
    drum = empty('drum axis', (0, 0, DRUM_Z))
    cylinder('drum', DRUM_RADIUS, 3.2, (0, 0, 0), steel, parent=drum)
    cylinder('drum shaft', 0.12, 6.6, (0, 0, 0), dark, parent=drum)
    for x in (-1.6, 1.6):
        cylinder('flange', 0.9, 0.1, (x, 0, 0), dark, parent=drum)
        for k in range(6):
            a = k * math.tau / 6
            cylinder('flange bolt', 0.06, 0.16, (x, 0.72 * math.cos(a), 0.72 * math.sin(a)), yellow, parent=drum)

    def circle(radius, at=(0, 0), points=64):
        return [(at[0] + radius * math.cos(k * math.tau / points), at[1] + radius * math.sin(k * math.tau / points))
                for k in range(points)]

    def plate(name, outlines, thickness, mat, parent, chamfer=0.006):
        """Flat part across the X axis; the first outline is the edge, the others are holes."""
        curve = bpy.data.curves.new(name, 'CURVE')
        curve.dimensions, curve.fill_mode = '2D', 'BOTH'
        curve.extrude, curve.bevel_depth, curve.offset = thickness / 2 - chamfer, chamfer, -chamfer
        for outline in outlines:
            spline = curve.splines.new('POLY')
            spline.points.add(len(outline) - 1)
            for point, (y, z) in zip(spline.points, outline):
                point.co = (y, z, 0, 1)
            spline.use_cyclic_u = True
        curve.materials.append(mat)
        obj = bpy.data.objects.new(name, curve)
        obj.rotation_euler = Matrix(((0, 0, 1), (1, 0, 0), (0, 1, 0))).to_euler()      # drawn (x, y) becomes (Y, Z)
        obj.parent = parent
        scene.collection.objects.link(obj)

    gear_y = GEAR_DISTANCE
    big_gear, pinion = empty('drum gear axis', (3.1, 0, DRUM_Z)), empty('generator pinion axis', (3.1, gear_y, DRUM_Z))
    plate('drum gear rim', [gear_outline(GEAR_TEETH), circle(0.7)], 0.22, steel, big_gear)
    windows = [circle(0.135, (0.46 * math.cos(a), 0.46 * math.sin(a)), 48) for a in (k * math.tau / 6 for k in range(6))]
    plate('drum gear web', [circle(0.71), *windows], 0.08, dark, big_gear)
    cylinder('drum gear hub', 0.24, 0.28, (0, 0, 0), steel, parent=big_gear)
    for k in range(6):
        a = (k + 0.5) * math.tau / 6
        cylinder('drum gear bolt', 0.022, 0.32, (0, 0.18 * math.cos(a), 0.18 * math.sin(a)), dark, parent=big_gear, bevel=0.004)
    cylinder('drum gear mark', 0.045, 0.24, (0, 0.765, 0), yellow, parent=big_gear)
    # The pinion lies towards +Y, so it needs a gap at angle pi where the drum gear has a tooth at angle 0.
    plate('generator pinion', [gear_outline(PINION_TEETH, math.pi / PINION_TEETH)], 0.24, steel, pinion)
    cylinder('generator pinion hub', 0.17, 0.32, (0, 0, 0), dark, parent=pinion)
    cylinder('generator pinion mark', 0.03, 0.34, (0, 0.12, 0), yellow, parent=pinion)
    cylinder('generator', 0.55, 1.5, (4.7, gear_y, DRUM_Z), green, bevel=0.05)
    for k in range(5):
        cylinder('cooling fin', 0.6, 0.05, (4.2 + 0.25 * k, gear_y, DRUM_Z), green)
    cylinder('generator shaft', 0.08, 1.4, (3.6, gear_y, DRUM_Z), steel)
    box('generator base', (1.9, 1.4, 0.2), (4.7, 1.2, 6.3), dark)
    box('generator column', (0.3, 0.3, 6.2), (4.7, 1.2, 3.1), yellow)
    box('indicator', (0.2, 0.06, 0.2), (4.7, gear_y - 0.62, 7.3), lamp)

    # Weight and ropes. Each rope is one tube whose rings keep their place along the rope, so the strands
    # and painted bands travel around the drum and down with the weight.
    rings, around, strands, lay = 1600, 16, 4, 0.56
    lengths = [rope_length() * i / (rings - 1) for i in range(rings)]

    def rope(x):
        faces = [(i * around + k, i * around + (k + 1) % around, (i + 1) * around + (k + 1) % around,
                  (i + 1) * around + k) for i in range(rings - 1) for k in range(around)]
        mesh = bpy.data.meshes.new('rope')
        mesh.from_pydata([(0, 0, 0)] * (rings * around), [], faces)
        mesh.materials.append(rope_steel)
        mesh.materials.append(paint)
        for face in mesh.polygons:
            face.use_smooth = True
            face.material_index = int((lengths[-1] - lengths[face.index // around]) % MARK_EVERY < MARK_LENGTH)
        scene.collection.objects.link(bpy.data.objects.new('rope', mesh))
        return mesh

    def pose_rope(mesh, x, frame):
        points = [Vector(rope_point(s, frame, x)) for s in lengths]
        coords = []
        for i, (s, point) in enumerate(zip(lengths, points)):
            along = (points[min(i + 1, rings - 1)] - points[max(i - 1, 0)]).normalized()
            side = along.cross(Vector((1, 0, 0))).normalized()
            up = side.cross(along)
            for k in range(around):
                a = k * math.tau / around
                r = ROPE_RADIUS * (0.93 + 0.07 * math.cos(strands * (a - math.tau * s / lay)))
                coords.extend(point + side * (r * math.cos(a)) + up * (r * math.sin(a)))
        mesh.vertices.foreach_set('co', coords)
        mesh.update()

    weight = empty('weight centre', (0, rope_y(), TOP_Z))
    box('weight', WEIGHT_SIZE, (0, 0, 0), concrete, weight, 0.06)
    for z in (-0.6, 0.6):
        box('weight band', (WEIGHT_SIZE[0] + 0.04, WEIGHT_SIZE[1] + 0.04, 0.12), (0, 0, z), dark, weight)
    ropes = []
    for x in ROPE_X:
        box('rope lug', (0.2, 0.2, 0.12), (x, 0, WEIGHT_SIZE[2] / 2), yellow, weight)
        ropes.append((x, rope(x)))
        clamp = Vector(rope_point(0, 0, x)) - drum.location
        block = box('rope clamp', (0.16, 0.2, 0.09), clamp, yellow, drum)
        block.rotation_euler.x = math.atan2(clamp.z, clamp.y) - math.pi / 2

    def area(name, at, target, size, power, color):
        data = bpy.data.lights.new(name, 'AREA')
        data.size, data.energy, data.color = size, power, color
        obj = bpy.data.objects.new(name, data)
        obj.location = at
        obj.rotation_euler = (Vector(target) - Vector(at)).to_track_quat('-Z', 'Y').to_euler()
        scene.collection.objects.link(obj)

    area('key', (-6, -7, 10), (0, 0, 4.5), 4, 1400, (1.0, 0.86, 0.7))
    area('fill', (8, -6, 5), (1, 0, 5), 5, 500, (0.65, 0.8, 1.0))
    area('rim', (3, 4, 11), (0, 0, 6), 3, 700, (0.8, 0.9, 1.0))
    scene.world = bpy.data.worlds.new('hall')
    scene.world.use_nodes = True
    background = next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND')
    background.inputs[0].default_value = (0.02, 0.025, 0.035, 1)

    camera = bpy.data.objects.new('camera', bpy.data.cameras.new('camera'))
    camera.data.lens = 34
    camera.location = (9.5, -11.5, 6.6)
    camera.rotation_euler = (Vector((1.2, 0, 4.15)) - camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera

    def pose(frame):
        # Unwinding on the -Y side: the drum surface there moves down, a positive turn about +X.
        angle = drum_angle(frame)
        weight.location.z = weight_z(frame)
        drum.rotation_euler.x = big_gear.rotation_euler.x = angle
        pinion.rotation_euler.x = -GEAR_RATIO * angle
        for x, mesh in ropes:
            pose_rope(mesh, x, frame)
        bpy.context.view_layer.update()

    return scene, pose


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('output', type=Path)
    p.add_argument('--samples', type=int, nargs='+', default=[32, 128])
    p.add_argument('--no-denoise', action='store_true')
    p.add_argument('--animation', action='store_true', help='render all frames with one sample count, resumable')
    p.add_argument('--frames', type=int, nargs='+', help='frames to render instead of 0, 60 and 119')
    p.add_argument('--scale', type=int, default=100, help='resolution in percent, for framing checks only')
    a = p.parse_args(argv)
    if any(n < 1 for n in a.samples) or not 1 <= a.scale <= 100:
        p.error('samples must be positive and scale 1-100')
    if a.frames and (a.animation or not all(0 <= f < FRAMES for f in a.frames)):
        p.error(f'--frames takes 0-{FRAMES - 1} and cannot be combined with --animation')
    if a.animation and len(a.samples) != 1:
        p.error('--animation needs exactly one --samples value')
    import bpy
    scene, pose = build(bpy)
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.use_adaptive_sampling = False      # so the sample count is what was measured
    scene.cycles.seed = 0
    scene.cycles.use_denoising = not a.no_denoise
    if not a.no_denoise:
        scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
    scene.render.resolution_percentage = a.scale
    scene.render.fps = FPS
    scene.render.image_settings.file_format = 'PNG'
    a.output.mkdir(parents=True, exist_ok=True)
    report = {'blender': bpy.app.version_string, 'engine': 'CYCLES', 'device': 'CPU',
              'denoiser': None if a.no_denoise else 'OPENIMAGEDENOISE', 'width': WIDTH * a.scale // 100,
              'height': HEIGHT * a.scale // 100, 'fps': FPS, 'cycle_frames': FRAMES, 'publication_ready': False,
              'script_sha256': sha256(__file__), 'assets': [],
              'license': 'Original procedural scene; no external models, textures or HDRIs.'}
    log = a.output / 'frames.json'
    rows = []
    if log.exists():
        old = json.loads(log.read_text(encoding='utf-8'))
        rows = old.pop('renders')
        if old != report:
            p.error('output folder holds frames from other settings or another script version')
    frames = range(FRAMES) if a.animation else a.frames or TEST_FRAMES
    for samples in a.samples:
        scene.cycles.samples = samples
        for frame in pending(rows, a.output, frames, samples):
            pose(frame)
            path = a.output / f'g01_f{frame:03}_s{samples}.png'
            with tempfile.TemporaryDirectory() as tmp:
                still = Path(tmp) / path.name
                scene.render.filepath = str(still)
                start = time.perf_counter()
                bpy.ops.render.render(write_still=True)
                seconds = round(time.perf_counter() - start, 2)
                digest = image_sha256(still)
                shutil.copyfile(still, path)
            rows = [r for r in rows if (r['frame'], r['samples']) != (frame, samples)]
            rows.append({'frame': frame, 'samples': samples, 'seconds': seconds, 'file': path.name,
                         'image_sha256': digest})
            write_json(log, {**report, 'renders': rows})
            print(f'frame {frame} samples {samples}: {seconds} s', flush=True)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
