"""Materials of the generated scenes, as Cycles nodes: worn paint, metal, concrete, ground, and haze with distance.

Patterns are in metres. Parts use their own coordinates, so the wear turns with a wheel.
"""
import math

PAINT = {   # colour, metallic, roughness
    'concrete': ((.36, .35, .33), 0, .85), 'steel': ((.50, .51, .53), 1, .30), 'dark_steel': ((.055, .06, .068), .5, .45),
    'copper': ((.62, .30, .13), 1, .30), 'white_paint': ((.66, .67, .65), 0, .38), 'red_paint': ((.42, .035, .02), 0, .35),
    'yellow_paint': ((.62, .29, .015), 0, .4), 'blue_paint': ((.022, .10, .25), 0, .35), 'green_paint': ((.045, .17, .12), 0, .4),
    'glass': ((.10, .16, .20), .5, .08), 'solar': ((.008, .018, .065), .4, .12), 'wood': ((.17, .105, .058), 0, .7),
    'leaf': ((.030, .058, .020), 0, .8), 'brick': ((.30, .10, .06), 0, .85), 'lit_window': ((.3, .22, .12), 0, .2),
    'glow': ((.05, .3, .35), 0, .3), 'label': ((.8, .8, .8), 0, .5), 'water': ((.02, .07, .09), 0, .05),
    'rubber': ((.016, .016, .017), 0, .6), 'cladding': ((.30, .33, .34), .2, .45), 'lamp': ((.8, .8, .8), 0, .4),
    'straw': ((.16, .13, .045), 0, .85), 'stone': ((.13, .115, .10), 0, .8),
}
GLOW = {'label': (1, 1, 1), 'lit_window': (1, .62, .28), 'glow': (.10, .85, 1), 'lamp': (1, .72, .42)}
WORN = {'dark_steel': .6, 'white_paint': .45, 'red_paint': 1, 'yellow_paint': 1.1, 'blue_paint': 1, 'green_paint': .8, 'cladding': .7}


class Nodes:
    """Short way to write shader nodes: inputs are sockets or values, results are sockets."""

    def __init__(self, tree):
        self.tree = tree

    def new(self, kind, settings=None, **inputs):
        node = self.tree.nodes.new('ShaderNode' + kind)
        for key, value in (settings or {}).items():
            setattr(node, key, value)
        for key, value in inputs.items():
            self.put(node.inputs[int(key[1:]) if key[0] == '_' else key.replace('_', ' ')], value)
        return node

    def put(self, socket, value):
        if hasattr(value, 'is_output'):
            self.tree.links.new(value, socket)
        elif isinstance(value, tuple) and len(value) == 3 and socket.type == 'RGBA':
            socket.default_value = (*value, 1)
        else:
            socket.default_value = value

    def math(self, operation, a, b=0.0):
        return self.new('Math', {'operation': operation}, _0=a, _1=b).outputs[0]

    def scale(self, vector, factors):
        return self.new('VectorMath', {'operation': 'MULTIPLY'}, _0=vector, _1=factors).outputs[0]

    def noise(self, vector, scale, detail=4, rough=.55):
        return self.new('TexNoise', Vector=vector, Scale=scale, Detail=detail, Roughness=rough).outputs[0]

    def ramp(self, value, low, high, a=0.0, b=1.0):
        return self.new('MapRange', Value=value, From_Min=low, From_Max=high, To_Min=a, To_Max=b).outputs[0]

    def mix(self, factor, a, b, blend='MIX'):
        return self.new('Mix', {'data_type': 'RGBA', 'blend_type': blend}, Factor=factor, _6=a, _7=b).outputs[2]

    def split(self, vector):
        return self.new('SeparateXYZ', Vector=vector).outputs


def begin(bpy, name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n = Nodes(m.node_tree)
    m.node_tree.nodes.clear()
    return m, n


def finish(n, look, sky, haze_from, **inputs):
    """Surface with distance haze: far things take the colour of the sky at the horizon."""
    p = n.new('BsdfPrincipled', **inputs).outputs[0]
    if haze_from:
        amount = n.new('MapRange', {'interpolation_type': 'SMOOTHSTEP'}, Value=n.new('CameraData').outputs['View Distance'],
                       From_Min=haze_from, From_Max=2300.0, To_Max=.97).outputs[0]
        # Light haze starts early, as in real landscapes.
        amount = n.math('MAXIMUM', amount, n.new('MapRange', Value=n.new('CameraData').outputs['View Distance'],
                                                From_Min=haze_from, From_Max=haze_from + 900, To_Max=.55).outputs[0])
        air = n.new('Emission', Color=sky, Strength=look['sky']).outputs[0]
        p = n.new('MixShader', _0=amount, _1=p, _2=air).outputs[0]
    n.new('OutputMaterial', Surface=p)


def relief(n, height, strength, distance, normal=None):
    more = {'Normal': normal} if normal is not None else {}
    return n.new('Bump', Height=height, Strength=strength, Distance=distance, **more).outputs[0]


def surface(bpy, name, look, sky, clean=False):
    """Material for one part. clean: paint without wear, for charts. sky: function that makes the horizon colour."""
    colour, metallic, rough = PAINT[name]
    m, n = begin(bpy, name)
    if name in GLOW:
        strength = {'label': look['sky'] * 9 / 2 ** look['exposure'], 'glow': look['lamps'] * 3, 'lamp': look['lamps'] * 9}.get(name, look['lamps'])
        finish(n, look, None, 0, Base_Color=colour, Roughness=rough, Emission_Color=GLOW[name], Emission_Strength=strength)
        return m
    own = n.new('VectorMath', {'operation': 'ADD'}, _0=n.new('TexCoord').outputs['Object'],
                _1=n.scale(n.new('CombineXYZ', X=n.new('ObjectInfo').outputs['Random']).outputs[0], (37.0, 0.0, 0.0))).outputs[0]
    world = n.new('NewGeometry').outputs['Position']
    p = world if name in ('concrete', 'brick', 'cladding') else own
    large, small = n.noise(p, .8, 3), n.noise(p, 7, 4, .65)
    base = n.mix(large, tuple(c * .74 for c in colour), tuple(min(1, c * 1.18) for c in colour))
    gloss = n.ramp(large, .3, .7, rough * .7, min(1, rough * 1.35))
    if clean:
        finish(n, look, None, 0, Base_Color=base, Metallic=metallic, Roughness=gloss)
    elif name in WORN:
        wear = WORN[name]
        round_edge = n.new('Bevel', {'samples': 2}, Radius=.035).outputs[0]
        flat = n.new('NewGeometry').outputs['Normal']
        edge = n.ramp(n.new('VectorMath', {'operation': 'DOT_PRODUCT'}, _0=round_edge, _1=flat).outputs[1], .995, .80)
        chips = n.ramp(n.math('ADD', n.math('MULTIPLY', edge, .30 * wear), small), .66, .72)
        chips = n.math('MAXIMUM', chips, n.math('MULTIPLY', n.ramp(n.noise(p, 2.3, 5, .7), .70 - .02 * wear, .73), min(1, wear)))
        metal = n.mix(n.ramp(large, .4, .62), (.16, .15, .14), (.13, .045, .016))       # bare steel and rust
        streaks = n.ramp(n.noise(n.scale(world, (5.0, 5.0, .45)), 1, 3, .6), .48, .74, 0, .5 * min(1, wear))
        base = n.mix(streaks, base, tuple(c * .3 + .012 for c in colour))
        normal = round_edge
        if name == 'cladding':
            x, y, _ = n.split(world)
            normal = relief(n, n.math('SINE', n.math('MULTIPLY', n.math('ADD', x, y), math.tau / .5)), .6, .04)
        finish(n, look, sky(n), 90, Base_Color=n.mix(chips, base, metal), Metallic=n.mix(chips, (metallic,) * 3, (.75,) * 3),
               Roughness=n.math('ADD', gloss, n.math('MULTIPLY', chips, .2)), Normal=normal)
    elif metallic == 1:         # machined metal: fine brushing, darker oily patches
        dirt = n.ramp(n.noise(p, 1.7, 4, .65), .50, .72)
        brushed = n.noise(n.scale(p, (3.0, 3.0, 70.0)), 1, 1)
        finish(n, look, sky(n), 90, Base_Color=n.mix(dirt, base, tuple(c * .30 for c in colour)), Metallic=1.0,
               Roughness=n.math('ADD', n.ramp(brushed, .3, .7, rough * .7, rough * 1.35), n.math('MULTIPLY', dirt, .22)),
               Normal=n.new('Bevel', {'samples': 2}, Radius=.02).outputs[0])
    elif name == 'concrete':
        stains = n.ramp(n.noise(n.scale(world, (.45, .45, .13)), 1, 5, .62), .46, .76, 0, .5)
        pores = n.ramp(n.noise(world, 26, 1), .64, .72)
        base = n.mix(pores, n.mix(stains, base, (.105, .10, .092)), (.13, .125, .12))
        finish(n, look, sky(n), 90, Base_Color=base, Roughness=n.math('SUBTRACT', gloss, n.math('MULTIPLY', stains, .25)),
               Normal=relief(n, n.math('SUBTRACT', small, pores), .35, .012))
    else:
        finish(n, look, sky(n), 60 if name == 'leaf' else 90, Base_Color=base, Metallic=metallic, Roughness=gloss,
               Normal=relief(n, small, .3 if rough > .5 else .04, .01))
    return m


def ground(bpy, kind, look, sky, radius):
    """Ground that is not the same everywhere: patches, tracks, puddles, and slabs with joints for concrete."""
    m, n = begin(bpy, 'ground')
    world = n.new('NewGeometry').outputs['Position']
    x, y, _ = n.split(world)
    far = n.new('VectorMath', {'operation': 'LENGTH'}, _0=world).outputs[1]
    huge, large, small = n.noise(world, .025, 2), n.noise(world, .22, 4, .6), n.noise(world, 3.2, 5, .65)
    if kind == 'water':
        base = n.mix(large, (.010, .038, .050), (.018, .055, .070))
        finish(n, look, sky(n), radius * 3, Base_Color=base, Roughness=.06, Normal=relief(n, n.noise(world, .55, 5), .30, .35))
        return m
    if kind == 'studio':
        finish(n, look, sky(n), radius * 3, Base_Color=n.mix(large, (.055, .06, .07), (.075, .08, .09)), Roughness=.24)
        return m
    dirt = n.mix(small, (.085, .066, .046), (.21, .17, .125))
    if kind == 'desert':
        wild = n.mix(large, (.36, .21, .11), (.52, .34, .19))
        tall = n.math('ADD', small, n.math('MULTIPLY', n.math('SINE', n.math('ADD', n.math('MULTIPLY', y, 9), n.math('MULTIPLY', large, 14))), .12))
    else:
        grass = n.mix(n.noise(world, .9, 4, .7), (.032, .050, .013), (.105, .115, .034))
        grass = n.mix(n.ramp(huge, .4, .65), grass, n.mix(small, (.10, .085, .030), (.17, .145, .055)))        # dry parts
        wild = n.mix(n.ramp(n.math('ADD', large, n.math('MULTIPLY', small, .35)), .72, .80), grass, dirt)
        tall = small
    if kind != 'concrete':
        finish(n, look, sky(n), radius * 3, Base_Color=wild, Roughness=.95, Normal=relief(n, tall, .8, .06))
        return m
    slab = 4.0

    def joint(axis):
        place = n.math('ABSOLUTE', n.math('SUBTRACT', n.math('FRACT', n.math('DIVIDE', axis, slab)), .5))
        return n.ramp(place, .5 - .014 / slab, .5 - .006 / slab)
    joints = n.math('MAXIMUM', joint(x), joint(y))
    each = n.new('TexWhiteNoise', Vector=n.new('VectorMath', {'operation': 'FLOOR'}, _0=n.scale(world, (1 / slab, 1 / slab, 0.0))).outputs[0]).outputs[0]
    base = n.mix(small, (.150, .147, .140), (.255, .250, .238))
    base = n.mix(.35, base, n.mix(each, (.13, .13, .125), (.30, .295, .28)))
    stains = n.ramp(n.noise(world, .42, 5, .68), .53, .70)
    base = n.mix(n.math('MULTIPLY', stains, .72), base, (.045, .042, .038))
    cracks = n.ramp(n.math('ABSOLUTE', n.math('SUBTRACT', n.noise(world, .55, 5, .62), .5)), .0032, .0005)
    cracks = n.math('MULTIPLY', cracks, n.ramp(large, .5, .56))
    dark = n.math('MAXIMUM', joints, cracks)
    damp = n.ramp(n.noise(world, .17, 3, .6), .58, .70)
    rough = n.math('SUBTRACT', n.ramp(small, .3, .7, .62, .85), n.math('ADD', n.math('MULTIPLY', damp, .34), n.math('MULTIPLY', stains, .12)))
    base = n.mix(dark, n.mix(n.math('MULTIPLY', damp, .5), base, (.05, .05, .049)), (.018, .017, .016))
    wild_from = n.math('ADD', far, n.math('MULTIPLY', n.math('SUBTRACT', large, .5), 9))
    out = n.ramp(wild_from, radius * 2.6, radius * 2.6 + 2)     # the yard ends, the field begins
    finish(n, look, sky(n), radius * 3, Base_Color=n.mix(out, base, wild), Roughness=n.math('MAXIMUM', rough, n.math('MULTIPLY', out, .95)),
           Normal=relief(n, n.math('SUBTRACT', n.math('MULTIPLY', small, n.ramp(damp, 0, 1, .22, .03)), n.math('MULTIPLY', dark, .5)), .55, .02))
    return m
