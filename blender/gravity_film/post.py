"""Grading and encoding: linear EXR -> bloom -> AgX -> grade -> grain -> MP4."""

import os, subprocess
from pathlib import Path
import cv2, numpy as np, OpenEXR
import physics as P

HERE = Path(__file__).resolve().parent
THREADS = 4  # fixed, so the encoder output does not depend on the CPU count

_cpu = None


def agx(img, exposure):
    global _cpu
    if _cpu is None:
        import bpy, PyOpenColorIO as O

        c = O.Config.CreateFromFile(
            os.path.join(bpy.utils.resource_path('LOCAL'), 'datafiles/colormanagement/config.ocio')
        )
        d = c.getDefaultDisplay()
        g = O.GroupTransform([O.DisplayViewTransform(src='Linear Rec.709', display=d, view='AgX', looksBypass=True)])
        _cpu = c.getProcessor(g).getDefaultCPUProcessor()
    out = np.ascontiguousarray(img * 2**exposure, np.float32)
    _cpu.applyRGB(out)
    return out


def grade(img, frame, exposure=0.0):
    h, w = img.shape[:2]
    img = np.nan_to_num(np.maximum(img, 0))
    q = cv2.resize(np.minimum(img, 40), (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    b = sum(k * cv2.GaussianBlur(q, (0, 0), w / 4 * s) for k, s in ((0.5, 0.004), (0.3, 0.016), (0.2, 0.06)))
    img = img + 0.075 * (cv2.resize(b, (w, h), interpolation=cv2.INTER_LINEAR) - img)
    x = np.clip(agx(img, exposure), 0, 1)
    x = np.clip((x - 0.035) / 0.925, 0, 1)
    x = x + 0.30 * (x * x * (3 - 2 * x) - x)  # black point, S curve
    l = x @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    l = l[..., None]
    x = l + (x - l) * 1.16
    x = (
        x
        + (1 - l) ** 2 * np.array([-0.010, 0.002, 0.014], np.float32)
        + l**2 * np.array([0.012, 0.002, -0.014], np.float32)
    )
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2 * 0.6) / 0.4
    x = x * (1 - 0.28 * r2[..., None] ** 1.4)
    g = cv2.GaussianBlur(
        np.random.default_rng(frame).standard_normal((h, w), np.float32), (0, 0), 0.6 * w / 1920 + 0.05
    )
    x = x + (g / g.std() * 0.011)[..., None] * (1 - 0.6 * l)
    return (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)


# dust motes: (count, focus distance m, lens mm, f-stop, wind m/s right/up, brightness)
MOTES = {
    'hook_dusk': (30, 60, 28, 2.8, (0.12, 0.01), 0.035),
    'hook_weight': (40, 28, 32, 2.2, (0.10, 0.01), 0.05),
    'charge_wide': (30, 60, 28, 2.8, (0.35, 0.02), 0.12),
    'catch_wide': (30, 60, 30, 2.8, (0.35, 0.02), 0.12),
    'discharge_sheave': (80, 15, 34, 2.0, (0.16, 0.015), 0.28),
    'discharge_hall': (150, 10, 24, 2.8, (0.03, 0.012), 0.34),
    'power_under': (110, 9, 20, 4.0, (0.05, -0.10), 0.26),
    'catch_land': (110, 12, 24, 2.8, (0.10, 0.03), 0.24),
    'cam_wide': (35, 60, 26, 2.8, (0.35, 0.02), 0.12),
    'cam_sheave': (80, 15, 34, 2.0, (0.16, 0.015), 0.28),
    'cam_under': (110, 9, 20, 4.0, (0.05, -0.10), 0.26),
}


EXPOSURE = {'gold': 0.15, 'dusk': 0.95, 'night': 2.25}  # same values as scene.LOOKS
NO_MOTES = ('reservoir', 'close_night')
DEFAULT = (60, 25, 28, 2.8, (0.12, 0.01), 0.16)


def motes(img, frame):
    """Sunlit dust in camera space, blurred out of focus. In linear light, before the bloom."""
    if P.camera(frame) in NO_MOTES:
        return img
    n, focus, lens, fstop, wind, gain = MOTES.get(P.camera(frame), DEFAULT)
    h, w = img.shape[:2]
    t = P.t(frame)
    r = np.random.default_rng(P.CAMERAS.index(P.camera(frame)) + 7)
    f = lens / 36 * w
    d = 0.7 + 5.5 * r.random(n) ** 1.3
    span = 1.3 * w / f * d
    ph = r.random((n, 4)) * 6.28
    size = r.lognormal(-0.3, 0.5, n)
    x = (
        r.random(n) * span + wind[0] * t + 0.05 * np.sin(t * 0.9 + ph[:, 0]) + 0.02 * np.sin(t * 2.3 + ph[:, 1])
    ) % span - span / 2
    y = (r.random(n) * span * 0.62 + wind[1] * t + 0.04 * np.sin(t * 0.7 + ph[:, 2])) % (span * 0.62) - span * 0.31
    a = lens / 1000
    coc = a / fstop * a * np.abs(d - focus) / (d * (focus - a)) / 0.036 * w
    rad = np.maximum(coc / 2, 0.7 * w / 1920)
    glint = gain * size * (0.55 + 0.45 * np.sin(t * 1.7 + ph[:, 3])) * 9 / (rad * 1920 / w + 1.6) ** 1.5
    out = img.copy()
    for cx, cy, R, g in zip(w / 2 + x * f / d, h / 2 - y * f / d, rad, glint):
        k = int(R + 2)
        x0, x1, y0, y1 = max(0, int(cx) - k), min(w, int(cx) + k + 1), max(0, int(cy) - k), min(h, int(cy) + k + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        q = np.hypot(np.arange(x0, x1)[None] - cx, np.arange(y0, y1)[:, None] - cy)
        out[y0:y1, x0:x1] += (np.clip(R + 0.7 - q, 0, 1) * g)[..., None] * np.array([1, 0.68, 0.42], np.float32)
    return out


END_CARD = [  # weight, size, text, top edge; pixels in a 1080-line picture
    ('SemiBold', 58, 'Gravity Energy Storage', 770),
    ('Regular', 32, 'Narration\\: AI-generated voice (Supertonic 3)', 858),
    ('Regular', 25, 'Computer-generated images. Illustrative model, not a real plant.', 912),
    ('Regular', 25, 'Pumped storage figure\\: International Hydropower Association, 2026', 950),
]


def overlay(scene, height):
    """Opening fade and end text with the AI voice notice (FFmpeg filters); the final fade out is added by film.py."""
    if scene == 'hook':
        return 'fade=t=in:st=0:d=0.6,'
    if scene != 'close':
        return ''
    k = height / 1080
    return ''.join(
        "drawtext=fontfile=assets/fonts/Inter-%s.otf:fontsize=%d:text='%s':x=%d:y=%d:fontcolor=white:alpha='clip((t-1)/.8,0,1)':shadowcolor=black@.55:shadowx=%d:shadowy=%d,"
        % (w, s * k, t, 130 * k, y * k, max(1, 2 * k), max(1, 2 * k))
        for w, s, t, y in END_CARD
    )


def load(path):
    with OpenEXR.File(path) as f:
        c = f.channels()
        return (c['RGB'] if 'RGB' in c else c['RGBA']).pixels[..., :3].astype(np.float32)


def graded(source, frame):
    """One finished 8-bit RGB picture from the rendered EXR."""
    exposure = EXPOSURE[P.LOOK] + (0.5 if P.SCENE == 'scale' else 0)
    return grade(motes(load(str(source / ('f%04d.exr' % frame))), frame), frame, exposure)


def still(source, frame, path):
    ok, png = cv2.imencode('.png', graded(source, frame)[..., ::-1])
    if not ok:
        raise OSError('Cannot encode %s' % path)
    path.write_bytes(png.tobytes())  # cv2.imwrite fails on Windows if the path has Latvian letters


def encode(source, video):
    """All frames of the current scene -> H.264, BT.709. Runs in this folder because the font path is relative."""
    p = None
    try:
        for frame in range(1, P.FRAMES + 1):
            x = graded(source, frame)
            if p is None:
                size = '%dx%d' % (x.shape[1], x.shape[0])
                raw = ['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', size, '-r', str(P.FPS), '-i', '-']
                filters = ['-vf', overlay(P.SCENE, x.shape[0]) + 'scale=out_color_matrix=bt709:out_range=tv']
                h264 = ['-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-threads', str(THREADS)]
                color = [
                    '-pix_fmt',
                    'yuv420p',
                    '-colorspace',
                    'bt709',
                    '-color_primaries',
                    'bt709',
                    '-color_trc',
                    'bt709',
                ]
                command = ['ffmpeg', '-y', '-loglevel', 'error', *raw, *filters, *h264, *color]
                p = subprocess.Popen([*command, '-movflags', '+faststart', str(video)], stdin=subprocess.PIPE, cwd=HERE)
            p.stdin.write(x.tobytes())
        p.stdin.close()
    except BrokenPipeError:
        pass  # FFmpeg stopped early; its exit code is reported below
    except BaseException:
        if p is not None:
            p.kill()
            p.wait()
        raise
    if p.wait() != 0:
        raise RuntimeError('FFmpeg failed with exit code %d' % p.returncode)
