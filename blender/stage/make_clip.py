"""Render one generated scene to DIR/<scene>.mp4 and DIR/<scene>.json. No hand-built models needed.

python blender/stage/make_clip.py --scene ID --spec SCENE.json --mode preview|production|cinematic --out DIR
SCENE.json: {"id": "...", "seconds": 8, "fps": 30, "spec": {...}}; see spec.py for the spec.
Finished frames are kept after an interruption. A changed spec, mode or program gets its own frame folder.
Needs bpy (requirements.txt) and FFmpeg with drawtext.
"""
import argparse
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import spec as S
import surfaces

HERE = Path(__file__).resolve().parent
FONT = HERE / 'fonts' / 'Inter-SemiBold.otf'
MODES = {   # resolution %, samples, noise threshold (0 = fixed samples), light bounces, x264 preset and CRF
    'preview': dict(scale=50, samples=6, threshold=0, bounces=2, preset='veryfast', crf=20),
    'production': dict(scale=100, samples=12, threshold=.05, bounces=4, preset='slow', crf=16),
    'cinematic': dict(scale=100, samples=256, threshold=.01, bounces=8, preset='slow', crf=13),
}
LOOKS = {   # sun height in degrees, strength and colour, sky strength, exposure, lit windows
    'day': dict(el=42, sun=4.0, colour=(1, .93, .84), sky=.09, exposure=.15, lamps=.4),
    'gold': dict(el=11, sun=5.0, colour=(1, .62, .34), sky=.11, exposure=.45, lamps=2),
    'dusk': dict(el=1.5, sun=1.6, colour=(1, .42, .20), sky=.13, exposure=1.3, lamps=4),
    'night': dict(el=-4, sun=.25, colour=(.50, .66, 1), sky=.12, exposure=2.4, lamps=3),
}
GRADE = 'curves=all=0/0 0.10/0.09 0.40/0.46 0.80/0.87 1/1,colorbalance=rs=-.012:bs=.018:rh=.015:bh=-.018,vignette=a=PI/9,noise=alls=3:allf=t+u:all_seed=7,'


# frames ------------------------------------------------------------------------------------

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def valid_png(path):
    """True if every chunk of the PNG is complete. Extra metadata chunks are fine (see OR-024)."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        return False
    at, picture = 8, False
    while at + 12 <= len(data):
        size, kind = int.from_bytes(data[at:at + 4], 'big'), data[at + 4:at + 8]
        end = at + 12 + size
        if end > len(data) or zlib.crc32(data[at + 4:end - 4]) != int.from_bytes(data[end - 4:end], 'big'):
            return False
        picture |= kind == b'IDAT'
        if kind == b'IEND':
            return picture
        at = end
    return False


def fingerprint(scene, mode):
    """Changes whenever finished frames could look different."""
    parts = [json.dumps(scene, sort_keys=True), json.dumps(MODES[mode], sort_keys=True),
             *(sha256(HERE / name) for name in ('spec.py', 'surfaces.py', 'make_clip.py', 'requirements.txt'))]
    return hashlib.sha256('\n'.join(parts).encode()).hexdigest()


def read_scene(path, wanted):
    scene = json.loads(Path(path).read_text(encoding='utf-8'))
    if scene.get('id') != wanted:
        raise ValueError(f'{path} describes {scene.get("id")!r}, not {wanted!r}')
    if type(scene.get('seconds')) is not int or not 1 <= scene['seconds'] <= 60 or scene.get('fps') != 30:
        raise ValueError('seconds must be a whole number from 1 to 60 and fps must be 30')
    return {'id': scene['id'], 'seconds': scene['seconds'], 'fps': 30, 'spec': S.validate(scene.get('spec'))}


# scene -------------------------------------------------------------------------------------

class Builder:
    def __init__(self, bpy, spec, frames, fps):
        self.bpy, self.spec, self.frames, self.fps = bpy, spec, frames, fps
        self.look, self.materials, self.meshes = LOOKS[spec['look']], {}, {}
        self.floor = 'concrete' if spec['backdrop'] == 'hall' else spec['ground']
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene

    def link(self, obj, parent=None):
        self.scene.collection.objects.link(obj)
        obj.parent = parent
        return obj

    def material(self, name, clean=False):
        if (name, clean) not in self.materials:
            self.materials[name, clean] = surfaces.surface(self.bpy, name, self.look, self.horizon, clean)
        return self.materials[name, clean]

    def mesh(self, o):
        """Meshes have their real size, so that patterns keep their scale; equal parts share one. Only trees are scaled."""
        import bmesh
        shape, top, sides, bevel, wire = o['shape'], o.get('top', 0), o.get('sides', 48), o.get('bevel', 0), o.get('wire', 0)
        real = shape != 'tree'
        key = (shape, top, sides, bevel, wire, tuple(o['size']) if real else None, o['material'], o.get('clean'),
               *(str(o.get(k)) for k in ('teeth', 'hole', 'twist', 'path', 'kind')))
        if key in self.meshes:
            return self.meshes[key]
        mesh, bm = self.bpy.data.meshes.new(shape), bmesh.new()
        x, y, z = o['size']
        if shape == 'box':
            bmesh.ops.create_cube(bm, size=1)
        elif shape == 'sphere':
            bmesh.ops.create_uvsphere(bm, u_segments=sides, v_segments=max(8, sides // 2), radius=.5)
        elif shape == 'torus':     # size: outer width, unused, thickness of the ring; lies flat
            ring, tube = (x - z) / 2, z / 2
            rows = [[bm.verts.new(((ring + tube * math.cos(v)) * math.cos(u), (ring + tube * math.cos(v)) * math.sin(u), tube * math.sin(v)))
                     for v in (math.tau * j / 16 for j in range(16))] for u in (math.tau * i / 96 for i in range(96))]
            for i in range(96):
                for j in range(16):
                    bm.faces.new((rows[i][j], rows[(i + 1) % 96][j], rows[(i + 1) % 96][(j + 1) % 16], rows[i][(j + 1) % 16]))
        elif shape == 'ring':
            r, hole, h = x / 2, x / 2 * o.get('hole', .8), z / 2
            c = min(bevel, (r - hole) * .45, h * .45)
            outline = [(hole, c - h), (hole + c, -h), (r - c, -h), (r, c - h), (r, h - c), (r - c, h), (hole + c, h), (hole, h - c)] if c else \
                [(hole, -h), (r, -h), (r, h), (hole, h)]
            self.tie(bm, [[(a * math.cos(u), a * math.sin(u), b) for a, b in outline] for u in (math.tau * i / sides for i in range(sides))], True)
        elif shape == 'gear':
            teeth, r, h = o.get('teeth', 24), x / 2, z / 2
            tall = 2.25 * x / (teeth + 2)       # standard tooth: outer diameter = module * (teeth + 2)
            c = min(bevel, tall * .3, h * .3)
            sections = []
            for i in range(teeth):
                for a, d in ((-.5, 1), (-.29, 1), (-.25, .78), (-.17, .30), (-.12, 0), (.12, 0), (.17, .30), (.25, .78), (.29, 1)):
                    u, q = math.tau * (i + a) / teeth, r - tall * d
                    hole = r * o.get('hole', .8)
                    sections.append([(k * math.cos(u), k * math.sin(u), b) for k, b in
                                     ((hole, -h), (q - c, -h), (q, c - h), (q, h - c), (q - c, h), (hole, h))])
            self.tie(bm, sections, True)
        elif shape == 'blade':
            around, sections = 14, []
            for i in range(25):
                t = (i / 24) ** 1.25
                wing = min(1, max(0, (t - .03) / .17))
                wing = wing * wing * (3 - 2 * wing)
                chord = y * (1 - wing) + wing * x * (1 - .82 * max(0, t - .2) / .8) * (1 if t < .97 else .6)
                thick = y * (1 - wing) + wing * y * (.62 - .56 * t)
                turn = math.radians(o.get('twist', 16)) * (1 - t) ** 1.6
                ring = []
                for k in range(around * 2):
                    a = math.tau * k / (around * 2)
                    u = (1 + math.cos(a)) / 2       # 0 leading edge, 1 trailing edge
                    round_y = math.sin(a) / 2
                    foil = math.copysign(2.6 * (.2969 * u ** .5 - .126 * u - .3516 * u * u + .2843 * u ** 3 - .1036 * u ** 4) * 1.95 / 2, math.sin(a))
                    px, py = chord * (u - .5 + wing * .2), thick * (round_y * (1 - wing) + foil * wing)
                    ring.append((px * math.cos(turn) - py * math.sin(turn), px * math.sin(turn) + py * math.cos(turn), z * t))
                sections.append(ring)
            self.tie(bm, sections, False)
        elif shape == 'tube':
            from mathutils import Vector
            path = [Vector(q) for q in o['path']]
            sections, side = [], None
            for i, q in enumerate(path):
                a, b = (q - path[i - 1]).normalized() if i else None, (path[i + 1] - q).normalized() if i + 1 < len(path) else None
                along = ((a or b) + (b or a)).normalized()
                side = along.orthogonal().normalized() if side is None else (side - along * side.dot(along)).normalized()
                other = along.cross(side)
                sections.append([q + (side * math.cos(u) + other * math.sin(u)) * x / 2 for u in (math.tau * k / 12 for k in range(12))])
            self.tie(bm, sections, False)
        elif shape == 'tree':
            self.conifer(bm, o.get('kind', 0))
        else:
            bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=.5, radius2=.5 if shape == 'cylinder' else .5 * top, depth=1)
        if shape in ('box', 'sphere', 'cylinder', 'cone'):
            bmesh.ops.scale(bm, vec=(x, y, z), verts=bm.verts)
        if bevel and shape not in ('ring', 'gear'):
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, .45 * min(x, y, z)), segments=3, profile=.5, affect='EDGES')
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        if shape not in ('box', 'tree') or bevel:
            for face in bm.faces:
                face.smooth = True
            for edge in bm.edges:
                if len(edge.link_faces) == 2 and edge.calc_face_angle(0) > math.radians(40):
                    edge.smooth = False
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(self.material(o['material'], o.get('clean', False)))
        if shape == 'tree':
            mesh.materials.append(self.material('wood'))
        self.meshes[key] = (mesh, real)
        return self.meshes[key]

    @staticmethod
    def tie(bm, sections, closed):
        """Skin over a row of equal outlines; the ends are closed with flat faces if the row is not a loop."""
        rows, around = [[bm.verts.new(p) for p in section] for section in sections], len(sections[0])
        for a, b in zip(rows, rows[1:] + rows[:1] if closed else rows[1:]):
            for k in range(around):
                bm.faces.new((a[k], a[(k + 1) % around], b[(k + 1) % around], b[k]))
        if not closed:
            bm.faces.new(rows[0])
            bm.faces.new(rows[-1])

    @staticmethod
    def conifer(bm, kind):
        """Tree of width 1 and height 1: layers of drooping branches around a trunk."""
        rng = random.Random(kind)
        layers, first = 13 + kind, len(bm.faces)
        for j in range(layers):
            share = j / layers
            z, r = .10 + .84 * share, .5 * (1 - share) ** .8 * rng.uniform(.82, 1.1)
            count, turn = 9 + round(9 * (1 - share)), rng.random() * 6
            top = bm.verts.new((rng.uniform(-.01, .01), rng.uniform(-.01, .01), z + .13))
            rim = []
            for i in range(count * 2):
                a, tip = math.tau * i / count / 2 + turn, i % 2
                q = r * (rng.uniform(.8, 1.15) if tip else rng.uniform(.38, .55))
                rim.append(bm.verts.new((q * math.cos(a), q * math.sin(a), z - (.045 * rng.uniform(.5, 1.5) if tip else -.02))))
            for i in range(count * 2):
                bm.faces.new((top, rim[i], rim[(i + 1) % (count * 2)]))
        rows = [[bm.verts.new((w * math.cos(math.tau * k / 6), w * math.sin(math.tau * k / 6), z)) for k in range(6)] for w, z in ((.028, 0), (.008, .9))]
        bark = [bm.faces.new((rows[0][k], rows[0][(k + 1) % 6], rows[1][(k + 1) % 6], rows[1][k])) for k in range(6)]
        for face in bark:
            face.material_index = 1

    def lamp(self, obj, watts, size):
        """Warm light that shines down from a part."""
        data = self.bpy.data.lights.new('lamp', 'SPOT')
        data.energy, data.color, data.shadow_soft_size = watts * self.look['lamps'], (1, .72, .45), max(.1, size / 3)
        data.spot_size, data.spot_blend = math.radians(140), .8
        light = self.link(self.bpy.data.objects.new('lamp', data), obj.parent)
        light.location = obj.location
        light.location.z -= .1

    def add(self, objects, parent=None):
        made = []
        for o in objects:
            if o['shape'] == 'group':
                obj = self.link(self.bpy.data.objects.new('group', None), parent)
                made += self.add(o['parts'], obj)
            else:
                mesh, real = self.mesh(o)
                obj = self.link(self.bpy.data.objects.new(o['shape'], mesh), parent)
                obj.scale = (1, 1, 1) if real else o['size']
                if o.get('wire'):
                    frame = obj.modifiers.new('frame', 'WIREFRAME')
                    frame.thickness, frame.use_even_offset = o['wire'], False
                made.append(obj)
            obj.location = o['at']
            if o.get('light'):
                self.lamp(obj, o['light'], max(o['size'][:2]))
            obj.rotation_euler = [math.radians(a) for a in o.get('rotate', (0, 0, 0))]
            for axis in range(3):
                rpm, speed = o.get('spin', (0, 0, 0))[axis], o.get('travel', (0, 0, 0))[axis]
                if rpm:
                    self.drive(obj, 'rotation_euler', axis, f'{obj.rotation_euler[axis]:.6f}+{rpm * math.tau / 60 / self.fps:.8f}*frame')
                if speed:
                    self.drive(obj, 'location', axis, f'{obj.location[axis]:.6f}+{speed / self.fps:.8f}*frame')
        return made

    @staticmethod
    def drive(obj, path, axis, expression):
        """Motion as a formula of the frame number, so motion blur and resumed frames see the same path."""
        obj.driver_add(path, axis).driver.expression = expression

    def bounds(self, objects):
        from mathutils import Vector
        self.bpy.context.view_layer.update()
        points = [o.matrix_world @ Vector(corner) for o in objects for corner in o.bound_box]
        return [min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)]

    def bars(self):
        """Columns that grow to their height, with label and value in front."""
        bars, unit = self.spec['bars'], self.spec['unit']
        step, made, back = 5.4, [], 9 if self.spec['props'] or self.spec['objects'] else 0
        font = self.bpy.data.fonts.load(str(FONT))
        grow = f'(3-2*min(1,frame/{1.6 * self.fps:.0f}))*min(1,frame/{1.6 * self.fps:.0f})**2'
        for i, (bar, height) in enumerate(zip(bars, S.bar_heights(bars))):
            x = (i - (len(bars) - 1) / 2) * step
            colour = ('blue_paint', 'copper', 'green_paint', 'yellow_paint', 'red_paint', 'white_paint')[i]
            column = self.add([S.part('box', (2.6, 2.6, height), (x, -back, height / 2), colour, bevel=.08, clean=True)])[0]
            made.append(column)
            box = self.bounds([column])
            self.drive(column, 'scale', 2, f'max(.001,{grow})')
            self.drive(column, 'location', 2, f'{height / 2:.5f}*max(.001,{grow})')
            value = f'{bar["value"]:,.10g} {unit}'.strip()
            for text, z, size in ((value, height + .5, .95), (bar['label'], -1, .8)):
                curve = self.bpy.data.curves.new('text', 'FONT')
                curve.body, curve.font, curve.size, curve.extrude, curve.align_x = text, font, size, .03, 'CENTER'
                curve.materials.append(self.material('label'))
                obj = self.link(self.bpy.data.objects.new('text', curve))
                if z < 0:       # label stands in front of its column
                    obj.location, obj.rotation_euler = (x, box[0][1] - .9, .45), (math.radians(80), 0, 0)
                else:
                    obj.location, obj.rotation_euler = (x, -back, z), (math.radians(90), 0, 0)
                    self.drive(obj, 'location', 2, f'{height:.5f}*max(.001,{grow})+.5')
                self.bpy.context.view_layer.update()
                if obj.dimensions.x > step * .92:
                    curve.size *= step * .92 / obj.dimensions.x
                    self.bpy.context.view_layer.update()
                # A dark plate keeps the white text readable in front of a bright sky.
                plate = (obj.dimensions.x + .5, curve.size * 1.45, .1)
                made += [obj, *self.add([S.part('box', plate, (0, curve.size * .35, -.12), 'rubber', bevel=.04, clean=True)], obj)]
        return made

    def ground(self, radius):
        from mathutils import noise, Vector
        kind = self.floor
        m = surfaces.ground(self.bpy, kind, self.look, self.horizon, radius)
        # Flat in the middle, hills far away; rings get wider with distance.
        hills = 0 if kind in ('water', 'studio') and self.spec['backdrop'] != 'mountains' else 230 if self.spec['backdrop'] == 'mountains' else 38
        rings, around = [0] + [radius * 1.6 * (3000 / (radius * 1.6)) ** (i / 70) for i in range(71)], 180
        points, faces = [], []
        for r in rings:
            for k in range(around):
                a = math.tau * k / around
                x, y = r * math.cos(a), r * math.sin(a)
                far = min(1, max(0, (r - radius * 4) / 900))
                back = .35 + .65 * max(0, math.sin(a))      # the view goes towards +Y
                z = hills * far ** 1.3 * back * max(0, .35 + noise.fractal(Vector((x, y, 7)) / 420, 1, 2, 6)) if hills else 0
                points.append((x, y, z))
        for i in range(len(rings) - 1):
            for k in range(around):
                n = (k + 1) % around
                faces.append((i * around + k, (i + 1) * around + k, (i + 1) * around + n, i * around + n))
        mesh = self.bpy.data.meshes.new('ground')
        mesh.from_pydata(points, [], faces)
        for polygon in mesh.polygons:
            polygon.use_smooth = True
        mesh.materials.append(m)
        self.link(self.bpy.data.objects.new('ground', mesh))

    def scatter(self, radius, subjects):
        """Grass and stones near the camera; copies share a few meshes, so they cost little."""
        import bmesh
        rng, keep = random.Random('grass'), []
        for obj in subjects:            # nothing grows through foundations
            low, high = self.bounds([obj])
            if low[2] < .3:
                keep.append((low[0] - .1, high[0] + .1, low[1] - .1, high[1] + .1))
        kinds = {'grass': [], 'stone': []}
        for k in range(6):
            bm = bmesh.new()
            for _ in range(46):
                a, r, h, w = rng.random() * math.tau, .34 * rng.random() ** .5, rng.uniform(.10, .34), rng.uniform(.006, .012)
                x, y, lean, turn = r * math.cos(a), r * math.sin(a), rng.uniform(.05, .22), rng.random() * math.tau
                dx, dy, sx, sy = lean * math.cos(turn), lean * math.sin(turn), -w * math.sin(turn), w * math.cos(turn)
                v = [bm.verts.new(p) for p in ((x - sx, y - sy, -.02), (x + sx, y + sy, -.02), (x + dx * .4 + sx * .7, y + dy * .4 + sy * .7, h * .6),
                                               (x + dx * .4 - sx * .7, y + dy * .4 - sy * .7, h * .6), (x + dx, y + dy, h))]
                bm.faces.new(v[:4])
                bm.faces.new((v[3], v[2], v[4]))
            kinds['grass'].append(self.finish_mesh(bm, 'grass', 'leaf' if k % 3 else 'straw'))
        for k in range(4):
            from mathutils import noise, Vector
            bm = bmesh.new()
            bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1)
            for v in bm.verts:
                v.co *= 1 + .5 * noise.noise(v.co * 1.2 + Vector((k * 9, 0, 0)))
                v.co.z *= .6
            kinds['stone'].append(self.finish_mesh(bm, 'stone', 'stone'))
        reach = radius * 3.2
        for name, count in (('grass', 9000 if self.floor == 'grass' else 500), ('stone', 700)):
            for i in range(count):
                x, y = rng.uniform(-reach, reach) * .8, -reach + 1.7 * reach * rng.random() ** 1.3
                if any(a < x < b and c < y < d for a, b, c, d in keep):
                    continue
                obj = self.link(self.bpy.data.objects.new(name, kinds[name][i % len(kinds[name])]))
                size = rng.uniform(.7, 1.5) if name == 'grass' else .02 + .12 * rng.random() ** 5
                obj.location, obj.scale, obj.rotation_euler = (x, y, 0), (size,) * 3, (0, 0, rng.random() * 6.3)

    def finish_mesh(self, bm, name, material):
        mesh = self.bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(self.material(material))
        return mesh

    def horizon(self, n):
        return self.sky(n.tree.nodes, n.tree.links, flat=True)

    def sky(self, nodes, links, flat=False):
        sky = nodes.new('ShaderNodeTexSky')
        sky.sky_type, sky.sun_disc = 'MULTIPLE_SCATTERING', False
        sky.sun_elevation, sky.sun_rotation = math.radians(self.look['el']), math.radians(-118)
        coords = nodes.new('ShaderNodeNewGeometry' if flat else 'ShaderNodeTexCoord')
        shape = nodes.new('ShaderNodeVectorMath')
        shape.operation = 'MULTIPLY' if flat else 'MAXIMUM'
        links.new(coords.outputs['Incoming' if flat else 'Generated'], shape.inputs[0])
        shape.inputs[1].default_value = (-1, -1, 0) if flat else (-2, -2, .01)
        if flat:
            lift = nodes.new('ShaderNodeVectorMath')
            links.new(shape.outputs[0], lift.inputs[0])
            lift.inputs[1].default_value = (0, 0, .02)
            shape = lift
        links.new(shape.outputs[0], sky.inputs['Vector'])
        return sky.outputs['Color']

    def light(self):
        world = self.bpy.data.worlds.new('sky')
        self.scene.world = world
        world.use_nodes = True
        nodes, links = world.node_tree.nodes, world.node_tree.links
        nodes.clear()
        back, out = nodes.new('ShaderNodeBackground'), nodes.new('ShaderNodeOutputWorld')
        colour = self.sky(nodes, links)
        # Thin high clouds, denser towards the horizon.
        coords, stretch, noise = nodes.new('ShaderNodeTexCoord'), nodes.new('ShaderNodeMapping'), nodes.new('ShaderNodeTexNoise')
        links.new(coords.outputs['Generated'], stretch.inputs['Vector'])
        stretch.inputs['Scale'].default_value = (1.6, 1.6, 9)
        noise.inputs['Scale'].default_value, noise.inputs['Detail'].default_value = 1.7, 9
        links.new(stretch.outputs[0], noise.inputs['Vector'])
        cover = nodes.new('ShaderNodeMapRange')
        for key, value in (('From Min', .52), ('From Max', .78), ('To Max', .55)):
            cover.inputs[key].default_value = value
        links.new(noise.outputs['Fac'], cover.inputs['Value'])
        bright = nodes.new('ShaderNodeMix')
        bright.data_type, bright.blend_type = 'RGBA', 'SCREEN' if self.spec['look'] == 'night' else 'ADD'
        links.new(cover.outputs['Result'], bright.inputs['Factor'])
        links.new(colour, bright.inputs['A'])
        links.new(colour, bright.inputs['B'])
        links.new(bright.outputs['Result'], back.inputs['Color'])
        back.inputs['Strength'].default_value = self.look['sky']
        links.new(back.outputs[0], out.inputs['Surface'])
        sun = self.bpy.data.lights.new('sun', 'SUN')
        sun.energy, sun.color, sun.angle = self.look['sun'], self.look['colour'], math.radians(.8)
        obj = self.link(self.bpy.data.objects.new('sun', sun))
        obj.rotation_euler = (math.radians(90 - max(9, self.look['el'])), 0, math.radians(-62))

    def camera(self, low, high):
        """Frame the subjects, then move slowly for the whole scene."""
        centre = [(a + b) / 2 for a, b in zip(low, high)]
        wide, tall = high[0] - low[0], high[2] - low[2]
        lens, sensor = 35, 36
        distance = max(wide / 2 / (sensor / 2 / lens) / .82, tall / 2 / (sensor * 9 / 32 / lens) / .82) + (high[1] - low[1]) / 2
        if self.spec['title'] or self.spec['end_card']:     # room for the text below the subjects
            distance *= 1.3
        aim = self.link(self.bpy.data.objects.new('aim', None))
        aim.location = centre[0], centre[1], low[2] + tall * .47
        data = self.bpy.data.cameras.new('camera')
        data.lens, data.clip_end, data.dof.use_dof, data.dof.focus_object = lens, 8000, True, aim
        data.shift_y = -.065 if self.spec['title'] or self.spec['end_card'] else 0
        data.dof.aperture_fstop = max(.6, 1.6 * 12 / distance)
        obj = self.link(self.bpy.data.objects.new('camera', data))
        track = obj.constraints.new('TRACK_TO')
        track.target, track.track_axis, track.up_axis = aim, 'TRACK_NEGATIVE_Z', 'UP_Y'
        eye = max(1.7, low[2] + tall * .32)
        a0, a1, d0, d1, z0, z1 = {'orbit': (-28, 8, 1, 1, eye, eye * 1.15), 'push': (-14, -9, 1.22, .92, eye, eye),
                                  'rise': (18, 12, 1.05, 1.05, 1.5, low[2] + tall * .95 + 1),
                                  'slide': (-12, 12, 1.02, 1.02, eye, eye)}[self.spec['camera']]
        u, last = f'(frame-1)/{max(1, self.frames - 1)}', self.frames
        ease = f'(.75*{u}+.25*({u})**2*(3-2*{u}))' if last > 1 else '0'
        angle = f'({math.radians(a0):.6f}+{math.radians(a1 - a0):.6f}*{ease})'
        reach = f'({distance * d0:.5f}+{distance * (d1 - d0):.5f}*{ease})'
        self.drive(obj, 'location', 0, f'{centre[0]:.4f}+{reach}*sin{angle}')
        self.drive(obj, 'location', 1, f'{centre[1]:.4f}-{reach}*cos{angle}')
        self.drive(obj, 'location', 2, f'{z0:.4f}+{z1 - z0:.4f}*{ease}')
        self.scene.camera = obj

    def build(self):
        subjects = self.add(S.layout(self.spec)) + (self.bars() if self.spec['bars'] else [])
        self.scene.frame_set(self.frames)       # columns at full height, moving parts at their last place
        late = self.bounds(subjects)
        self.scene.frame_set(1)
        early = self.bounds(subjects)
        low, high = [min(a, b) for a, b in zip(early[0], late[0])], [max(a, b) for a, b in zip(early[1], late[1])]
        low[2] = max(0, low[2])
        radius = max(12, math.hypot(high[0] - low[0], high[1] - low[1]) / 2)
        self.ground(radius)
        if self.spec['backdrop'] in ('city', 'trees', 'hall'):
            self.add(S.backdrop(self.spec['backdrop'], radius, high[2]))
        if self.floor in ('grass', 'desert'):
            self.scatter(radius, subjects)
        self.light()
        self.camera(low, high)

    def configure(self, mode):
        quality, s = MODES[mode], self.scene
        r, c = s.render, s.cycles
        r.engine, c.device = 'CYCLES', 'CPU'
        r.resolution_x, r.resolution_y, r.resolution_percentage, r.fps = 1920, 1080, quality['scale'], self.fps
        s.frame_start, s.frame_end = 1, self.frames
        c.samples, c.use_adaptive_sampling, c.adaptive_threshold = quality['samples'], quality['threshold'] > 0, quality['threshold']
        c.max_bounces, c.diffuse_bounces, c.glossy_bounces = (quality['bounces'],) * 3
        c.sample_clamp_indirect, c.caustics_reflective, c.caustics_refractive = 4, False, False
        c.use_denoising, c.denoiser, c.denoising_input_passes = True, 'OPENIMAGEDENOISE', 'RGB_ALBEDO_NORMAL'
        r.use_motion_blur, r.motion_blur_shutter, r.use_persistent_data = True, .5, True
        s.view_settings.view_transform, s.view_settings.look = 'AgX', 'AgX - Medium High Contrast'
        s.view_settings.exposure = self.look['exposure']
        r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.compression = 'PNG', 'RGB', 15
        r.use_file_extension = False


# output ------------------------------------------------------------------------------------

def overlay(spec):
    """Text in the picture: a title at the lower left, or the end card. File paths are relative to HERE."""
    lines = [(spec['title'], 54, 900)] if spec['title'] else []
    count = len(spec['end_card'])
    lines += [(text, 58 if i == 0 else 29, 1000 - 46 * (count - 1 - i) - (24 if i == 0 else 0)) for i, text in enumerate(spec['end_card'])]
    if spec['title'] and count:
        raise ValueError('title and end_card cannot be in the same scene')

    def safe(text):     # one level for the option value, one for the filter graph
        for char in "\\':%":
            text = text.replace(char, '’' if char == "'" else '\\' * (4 if char == '\\' else 2) + char)
        return ''.join('\\' + c if c in ',;[]' else c for c in text)
    return ''.join(f'drawtext=fontfile=fonts/{FONT.name}:expansion=none:text={safe(text)}:fontsize=h*{size}/1080:x=w*130/1920:y=h*{y}/1080:'
                   'fontcolor=white:shadowcolor=black@.6:shadowx=2:shadowy=2:alpha=clip((t-.6)/.7\\,0\\,1),' for text, size, y in lines)


def encode(ffmpeg, frames, scene, mode, target):
    quality = MODES[mode]
    subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error', '-framerate', str(scene['fps']), '-start_number', '1',
                    '-i', str(frames / 'f%04d.png'), '-frames:v', str(scene['seconds'] * scene['fps']),
                    '-vf', GRADE + overlay(scene['spec']) + 'scale=out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p',
                    '-c:v', 'libx264', '-preset', quality['preset'], '-crf', str(quality['crf']), '-colorspace', 'bt709',
                    '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', '-f', 'mp4', str(target)],
                   check=True, cwd=HERE)


def make(scene, mode, out, only=None, bpy=None):
    ffmpeg = shutil.which(os.environ.get('ORION_FFMPEG', 'ffmpeg'))
    if not ffmpeg:
        raise ValueError('FFmpeg not found')
    out = Path(out).resolve()
    mark = fingerprint(scene, mode)
    total = scene['seconds'] * scene['fps']
    folder = out / 'frames' / f'{scene["id"]}-{mode}-{mark[:12]}'
    folder.mkdir(parents=True, exist_ok=True)
    names = {f: folder / f'f{f:04}.png' for f in range(1, total + 1)}
    todo = [f for f in only or names if not valid_png(names[f])]
    print(f'{scene["id"]}: {len(todo)} of {total} frames to render', flush=True)
    if todo:
        if bpy is None:
            import bpy
        stage = Builder(bpy, scene['spec'], total, scene['fps'])
        stage.build()
        stage.configure(mode)
        for f in todo:
            begin, part = time.monotonic(), folder / 'part.png'
            stage.scene.frame_set(f)
            stage.scene.render.filepath = str(part)
            bpy.ops.render.render(write_still=True)
            if not valid_png(part):
                raise ValueError(f'Frame {f} was not written correctly')
            part.replace(names[f])
            with (folder / 'timing.jsonl').open('a', encoding='utf-8') as log:
                log.write(json.dumps({'frame': f, 'seconds': round(time.monotonic() - begin, 2)}) + '\n')
    if only:
        return None
    video, part = out / f'{scene["id"]}.mp4', out / f'{scene["id"]}.part'
    encode(ffmpeg, folder, scene, mode, part)
    part.replace(video)
    timing = [json.loads(line) for line in (folder / 'timing.jsonl').read_text(encoding='utf-8').splitlines()]
    seconds = {row['frame']: row['seconds'] for row in timing}
    record = {
        'scene': scene, 'mode': mode, 'fingerprint': mark, 'frames': total, 'publication_ready': False,
        'cost': {'hours': round(sum(seconds.values()) / 3600, 3), 'seconds_per_frame': round(sum(seconds.values()) / total, 1), 'eur': 0},
        'clip': {'file': video.name, 'sha256': sha256(video), 'license': 'Own work', 'source': 'Generated by blender/stage/make_clip.py',
                 'assets': [{'name': 'Inter SemiBold font', 'source': 'https://github.com/rsms/inter', 'license': 'OFL-1.1'}]
                 if scene['spec']['title'] or scene['spec']['end_card'] or scene['spec']['bars'] else []}}
    part.write_text(json.dumps(record, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    part.replace(out / f'{scene["id"]}.json')
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--scene', required=True)
    p.add_argument('--spec', type=Path, required=True)
    p.add_argument('--mode', choices=list(MODES), default='preview')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--frames', help='only these frames, for example 1,120,240; makes no video')
    a = p.parse_args(argv)
    try:
        scene = read_scene(a.spec, a.scene)
        only = [int(f) for f in a.frames.split(',')] if a.frames else None
        if only and not all(1 <= f <= scene['seconds'] * scene['fps'] for f in only):
            raise ValueError('--frames outside the scene')
        make(scene, a.mode, a.out, only)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
