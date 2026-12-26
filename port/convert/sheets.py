"""Sprite sheets over 4096 pixels, the Vita's limit, rearranged into sheets that fit. The engine would halve them: the
picture loses its detail, and 138 MB are read for it. They are mostly empty, so each frame's own rectangle is cut out and
the rectangles are packed together. A sheet becomes several where its frames have more than 256 colours between them, so
that port/texpack.py can keep every colour. Pixels and shapes stay as they are: a frame only moves, through its
uvTransform. Frames drawn as whole rectangles also lose their see-through edges."""
import copy
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / '.tooling/pylib'))
import numpy as np  # noqa: E402

LIMIT, RGBA32, COLOURS = 4096, 4, 256


def texture_size(raw):
    """(width, height, format) at the start of a 2017.4 Texture2D's bytes, without reading its pixels."""
    n, = struct.unpack_from('<i', raw)
    w, h, _, f = struct.unpack_from('<4i', raw, 4 + n + (-n % 4) + 8)
    return w, h, f


def vertices(sprite):
    """The mesh's corners in the sheet's pixels: (array of (x, y), stride)."""
    rd = sprite['m_RD']
    data, n, t = rd['m_VertexData']['m_DataSize'], rd['m_VertexData']['m_VertexCount'], rd['uvTransform']
    stride = len(data) // n
    p = np.array([struct.unpack_from('<2f', data, i * stride) for i in range(n)], np.float64)
    return p * [t['x'], t['z']] + [t['y'], t['w']], stride


def trim(sprite, pixels):
    """Shrinks a frame drawn as one rectangle to its visible part and a pixel around it."""
    p, stride = vertices(sprite)
    lo, hi = p.min(0), p.max(0)
    if len(p) != 4 or len({tuple(c) for c in np.round(p, 2)}) != 4 or not all(min(abs(c - lo[k]), abs(c - hi[k])) < .01 for q in p for k, c in enumerate(q)):
        return
    x0, y0 = np.round(lo).astype(int)
    x1, y1 = np.round(hi).astype(int)
    if abs(np.array([x0, y0, x1, y1]) - [*lo, *hi]).max() > .01:
        return
    seen = (pixels[y0:y1, x0:x1] >> 24) != 0
    ys, xs = np.flatnonzero(seen.any(1)), np.flatnonzero(seen.any(0))
    if not len(ys):
        ys = xs = np.array([0])
    new = [max(x0, x0 + xs[0] - 1), max(y0, y0 + ys[0] - 1), min(x1, x0 + xs[-1] + 2), min(y1, y0 + ys[-1] + 2)]
    rd = sprite['m_RD']
    t, data = rd['uvTransform'], bytearray(rd['m_VertexData']['m_DataSize'])
    for i, (x, y) in enumerate(p):
        x = new[0] if abs(x - lo[0]) < .01 else new[2]
        y = new[1] if abs(y - lo[1]) < .01 else new[3]
        struct.pack_into('<2f', data, i * stride, (x - t['y']) / t['x'], (y - t['w']) / t['z'])
    rd['m_VertexData']['m_DataSize'] = bytes(data)
    r, o = rd['textureRect'], rd['textureRectOffset']
    o['x'], o['y'] = o['x'] + new[0] - r['x'], o['y'] + new[1] - r['y']
    r.update(x=float(new[0]), y=float(new[1]), width=float(new[2] - new[0]), height=float(new[3] - new[1]))


def place(sizes):
    """Packs rectangles (w, h) in rows; (width, height, [(x, y)]), the smallest found within the limit, or None."""
    best = None
    order = sorted(range(len(sizes)), key=lambda i: (-sizes[i][1], -sizes[i][0], i))
    for width in range(256, LIMIT + 1, 64):
        if width < max(w for w, _ in sizes):
            continue
        at, x, y, row = [None] * len(sizes), 0, 0, 0
        for i in order:
            w, h = sizes[i]
            if x + w > width:
                x, y, row = 0, y + row, 0
            at[i] = (x, y)
            x, row = x + w, max(row, h)
        height = y + row + (-(y + row) % 4)
        if height <= LIMIT and (best is None or width * height < best[0] * best[1]):
            best = (width, height, at)
    return best


def repack(texture, sprites, free_id):
    """texture: a sheet's values; sprites: [(path ID, values)] of its frames. Changes the sprites in place, points the
    later parts' at new path IDs from free_id on, and returns [(path ID or None for the sheet's own, texture values)]."""
    W, H = texture['m_Width'], texture['m_Height']
    pixels = np.frombuffer(texture['image data'], '<u4').reshape(H, W)
    key = lambda s: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', s[1]['m_Name'])]
    frames = []
    for _, s in sorted(sprites, key=key):
        trim(s, pixels)
        p, _ = vertices(s)
        x0, y0 = np.maximum(np.floor(p.min(0) + .01).astype(int) - 1, 0)
        x1, y1 = np.minimum(np.ceil(p.max(0) - .01).astype(int) + 1, [W, H])
        cut = pixels[y0:y1, x0:x1]
        frames.append((s, x0, y0, cut, frozenset(np.unique(cut[(cut >> 24) != 0]).tolist())))
    parts = []
    for f in frames:
        pic = (f[3].shape, f[3].tobytes())
        for part in parts:  # the first part with room for its colours and pixels
            if pic in part['pics'] or len(part['colours'] | f[4]) < COLOURS:
                cuts = part['cuts'] if pic in part['pics'] else part['cuts'] + [f[3]]
                placed = part['placed'] if pic in part['pics'] else place([c.shape[::-1] for c in cuts])
                if placed:
                    break
        else:
            part = {'pics': {}, 'frames': [], 'colours': frozenset()}
            parts.append(part)
            cuts, placed = [f[3]], place([f[3].shape[::-1]])
        part['pics'].setdefault(pic, len(cuts) - 1)
        part['frames'].append((f, part['pics'][pic]))
        part.update(cuts=cuts, placed=placed, colours=part['colours'] | f[4])
    out = []
    for n, part in enumerate(parts):
        w, h, at = part['placed']
        sheet = np.zeros((h, w), '<u4')
        for c, (x, y) in zip(part['cuts'], at):
            sheet[y:y + c.shape[0], x:x + c.shape[1]] = c
        t = copy.copy(texture)
        t.update({'m_Width': w, 'm_Height': h, 'm_CompleteImageSize': w * h * 4, 'image data': sheet.tobytes()})
        pid = None if n == 0 else free_id + n - 1
        if n:
            t['m_Name'] = f"{texture['m_Name']}_part{n + 1}"
        for (s, x0, y0, _, _), i in part['frames']:
            rd, dx, dy = s['m_RD'], int(x0) - at[i][0], int(y0) - at[i][1]
            rd['uvTransform']['y'] -= dx
            rd['uvTransform']['w'] -= dy
            rd['textureRect']['x'] -= dx
            rd['textureRect']['y'] -= dy
            if n:
                rd['texture'] = {'m_FileID': 0, 'm_PathID': pid}
        out.append((pid, t))
    return out
