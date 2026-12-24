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
import shutil
import subprocess
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import spec as S

HERE = Path(__file__).resolve().parent
FONT = HERE / 'fonts' / 'Inter-SemiBold.otf'
MODES = {   # resolution %, samples, noise threshold (0 = fixed samples), light bounces, x264 preset and CRF
    'preview': dict(scale=50, samples=6, threshold=0, bounces=2, preset='veryfast', crf=20),
    'production': dict(scale=100, samples=24, threshold=.05, bounces=4, preset='slow', crf=16),
    'cinematic': dict(scale=100, samples=256, threshold=.01, bounces=8, preset='slow', crf=13),
}
LOOKS = {   # sun height in degrees, strength and colour, sky strength, exposure, lit windows
    'day': dict(el=42, sun=4.0, colour=(1, .93, .84), sky=.09, exposure=.15, lamps=.4),
    'gold': dict(el=11, sun=5.0, colour=(1, .62, .34), sky=.11, exposure=.45, lamps=2),
    'dusk': dict(el=1.5, sun=1.6, colour=(1, .42, .20), sky=.13, exposure=1.3, lamps=4),
    'night': dict(el=-4, sun=.25, colour=(.50, .66, 1), sky=.12, exposure=2.4, lamps=3),
}
PAINT = {   # colour, metallic, roughness
    'concrete': ((.36, .35, .33), 0, .85), 'steel': ((.55, .57, .60), 1, .32), 'dark_steel': ((.07, .075, .085), .6, .45),
    'copper': ((.80, .36, .18), 1, .28), 'white_paint': ((.72, .73, .72), 0, .38), 'red_paint': ((.50, .03, .02), 0, .35),
    'yellow_paint': ((.75, .37, .02), 0, .4), 'blue_paint': ((.03, .13, .34), 0, .35), 'green_paint': ((.04, .22, .13), 0, .4),
    'glass': ((.10, .16, .20), .5, .08), 'solar': ((.008, .018, .065), .4, .12), 'wood': ((.20, .10, .045), 0, .7),
    'leaf': ((.035, .085, .025), 0, .8), 'brick': ((.30, .10, .06), 0, .85), 'lit_window': ((.3, .22, .12), 0, .2),
    'glow': ((.05, .3, .35), 0, .3), 'label': ((.8, .8, .8), 0, .5), 'water': ((.02, .07, .09), 0, .05),
}
GLOW = {'label': (1, 1, 1), 'lit_window': (1, .62, .28), 'glow': (.10, .85, 1)}
GROUND = {'grass': ((.075, .105, .028), (.15, .135, .055), .95), 'desert': ((.42, .25, .13), (.55, .36, .20), .95),
          'concrete': ((.20, .20, .195), (.30, .295, .28), .7), 'water': ((.012, .045, .06), (.02, .06, .075), .06),
          'studio': ((.10, .11, .125), (.12, .13, .145), .3)}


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
             *(sha256(HERE / name) for name in ('spec.py', 'make_clip.py', 'requirements.txt'))]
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
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene

    def link(self, obj, parent=None):
        self.scene.collection.objects.link(obj)
        obj.parent = parent
        return obj

    def material(self, name):
        if name in self.materials:
            return self.materials[name]
        colour, metallic, roughness = PAINT[name]
        m = self.bpy.data.materials.new(name)
        m.use_nodes = True
        nodes, links = m.node_tree.nodes, m.node_tree.links
        p = next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')
        p.inputs['Metallic'].default_value = metallic
        if name in GLOW:
            p.inputs['Base Color'].default_value = (*colour, 1)
            p.inputs['Emission Color'].default_value = (*GLOW[name], 1)
            p.inputs['Emission Strength'].default_value = self.look['sky'] * 9 / 2 ** self.look['exposure'] if name == 'label' else self.look['lamps'] * (3 if name == 'glow' else 1)
        else:   # slightly uneven colour and gloss, so large faces do not look like plastic
            place = nodes.new('ShaderNodeNewGeometry')
            noise = nodes.new('ShaderNodeTexNoise')
            noise.inputs['Scale'].default_value, noise.inputs['Detail'].default_value = .9, 5
            links.new(place.outputs['Position'] if name in ('concrete', 'brick') else nodes.new('ShaderNodeTexCoord').outputs['Object'],
                      noise.inputs['Vector'])
            tint = nodes.new('ShaderNodeMix')
            tint.data_type = 'RGBA'
            tint.inputs['A'].default_value = (*(c * .72 for c in colour), 1)
            tint.inputs['B'].default_value = (*(min(1, c * 1.2) for c in colour), 1)
            links.new(noise.outputs['Fac'], tint.inputs['Factor'])
            links.new(tint.outputs['Result'], p.inputs['Base Color'])
            gloss = nodes.new('ShaderNodeMapRange')
            gloss.inputs['To Min'].default_value, gloss.inputs['To Max'].default_value = roughness * .75, min(1, roughness * 1.3)
            links.new(noise.outputs['Fac'], gloss.inputs['Value'])
            links.new(gloss.outputs['Result'], p.inputs['Roughness'])
        self.materials[name] = m
        return m

    def mesh(self, o):
        """Unit shapes are shared; size becomes the object scale, except where that would distort them."""
        import bmesh
        shape, top, sides, bevel, wire = o['shape'], o.get('top', 0), o.get('sides', 48), o.get('bevel', 0), o.get('wire', 0)
        real = shape == 'torus' or bevel or wire
        key = (shape, top, sides, bevel, wire, tuple(o['size']) if real or shape == 'cone' else None, o['material'])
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
        else:
            bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=.5, radius2=.5 if shape == 'cylinder' else .5 * top, depth=1)
        if real and shape != 'torus':
            bmesh.ops.scale(bm, vec=(x, y, z), verts=bm.verts)
        if bevel:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, .45 * min(x, y, z)), segments=3, profile=.5, affect='EDGES')
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        if shape != 'box' or bevel:
            for face in bm.faces:
                face.smooth = True
            for edge in bm.edges:
                if len(edge.link_faces) == 2 and edge.calc_face_angle(0) > math.radians(40):
                    edge.smooth = False
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(self.material(o['material']))
        self.meshes[key] = (mesh, real)
        return self.meshes[key]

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
        step, made, back = 5.0, [], 9 if self.spec['props'] or self.spec['objects'] else 0
        font = self.bpy.data.fonts.load(str(FONT))
        grow = f'(3-2*min(1,frame/{1.6 * self.fps:.0f}))*min(1,frame/{1.6 * self.fps:.0f})**2'
        for i, (bar, height) in enumerate(zip(bars, S.bar_heights(bars))):
            x = (i - (len(bars) - 1) / 2) * step
            colour = ('blue_paint', 'copper', 'green_paint', 'yellow_paint', 'red_paint', 'white_paint')[i]
            column = self.add([S.part('box', (2.6, 2.6, height), (x, -back, height / 2), colour, bevel=.08)])[0]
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
                    obj.location, obj.rotation_euler = (x, box[0][1] - .9, .15), (math.radians(80), 0, 0)
                else:
                    obj.location, obj.rotation_euler = (x, -back, z), (math.radians(90), 0, 0)
                    self.drive(obj, 'location', 2, f'{height:.5f}*max(.001,{grow})+.5')
                self.bpy.context.view_layer.update()
                if obj.dimensions.x > step * .92:
                    curve.size *= step * .92 / obj.dimensions.x
                made.append(obj)
        return made

    def ground(self, radius):
        from mathutils import noise, Vector
        kind = self.spec['ground']
        dark, light, rough = GROUND[kind]
        m = self.bpy.data.materials.new('ground')
        m.use_nodes = True
        nodes, links = m.node_tree.nodes, m.node_tree.links
        p = next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')
        p.inputs['Roughness'].default_value = rough
        place = nodes.new('ShaderNodeNewGeometry')
        ramp = nodes.new('ShaderNodeMix')
        ramp.data_type = 'RGBA'
        ramp.inputs['A'].default_value, ramp.inputs['B'].default_value = (*dark, 1), (*light, 1)
        bump = nodes.new('ShaderNodeBump')
        for scale, target in ((.06, ramp.inputs['Factor']), ({'water': .55, 'studio': .2}.get(kind, 2.2), bump.inputs['Height'])):
            n = nodes.new('ShaderNodeTexNoise')
            n.inputs['Scale'].default_value, n.inputs['Detail'].default_value = scale, 8 if kind != 'water' else 3
            links.new(place.outputs['Position'], n.inputs['Vector'])
            links.new(n.outputs['Fac'], target)
        links.new(ramp.outputs['Result'], p.inputs['Base Color'])
        bump.inputs['Strength'].default_value = {'water': .25, 'studio': 0, 'concrete': .12}.get(kind, .6)
        links.new(bump.outputs['Normal'], p.inputs['Normal'])
        # Distance haze: far ground takes the colour of the sky at the horizon.
        haze, view, amount = nodes.new('ShaderNodeEmission'), nodes.new('ShaderNodeCameraData'), nodes.new('ShaderNodeMapRange')
        links.new(self.sky(nodes, links, flat=True), haze.inputs['Color'])
        haze.inputs['Strength'].default_value = self.look['sky']
        amount.interpolation_type = 'SMOOTHSTEP'
        for key, value in (('From Min', radius * 3), ('From Max', 2600), ('To Max', .97)):
            amount.inputs[key].default_value = value
        links.new(view.outputs['View Distance'], amount.inputs['Value'])
        blend, out = nodes.new('ShaderNodeMixShader'), next(n for n in nodes if n.type == 'OUTPUT_MATERIAL')
        links.new(amount.outputs['Result'], blend.inputs[0])
        links.new(p.outputs[0], blend.inputs[1])
        links.new(haze.outputs[0], blend.inputs[2])
        links.new(blend.outputs[0], out.inputs['Surface'])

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
        aim = self.link(self.bpy.data.objects.new('aim', None))
        aim.location = centre[0], centre[1], low[2] + tall * .47
        data = self.bpy.data.cameras.new('camera')
        data.lens, data.clip_end, data.dof.use_dof, data.dof.focus_object = lens, 8000, True, aim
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
        if self.spec['backdrop'] in ('city', 'trees'):
            self.add(S.backdrop(self.spec['backdrop'], radius))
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
                    '-vf', overlay(scene['spec']) + 'scale=out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p',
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
