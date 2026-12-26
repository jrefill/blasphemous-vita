"""The bubble, start gate, background and boot splash, cut from the player's own copy of the game (nothing is shipped).

Usage: livearea.py <Blasphemous_Data> <out> [--gate clear|solid] [--contrast none|medium|strong] [--vpk <vpk>]   --vpk also packs them into that VPK"""
import argparse, sys
from pathlib import Path

import UnityPy
from PIL import Image, ImageEnhance

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'references/radical/tools/web-builder'))
import livearea as la  # noqa: E402  Radical's encoder, promoter checks and VPK packing

PENITENT, FOREST = 'MainMenuPenitent-anim-spritesheet', 'MainMenuBackground'
LOGO = 'PressAnybutton'  # the game's name for its logo texture
LEVEL, SHEETS = 'level124', 'sharedassets124.assets'  # D17Z01S01_DECO, the first room's scenery
VIEW = (-997, -977, 36.5)  # world x of the left and right edges, world y of the top: the opening shot
PPU = 32
GRADES = {'none': None, 'medium': (28, 240, 1.0, 1.1), 'strong': (46, 232, 1.0, 1.2)}  # black point, white point, gamma, saturation


def load(path):
    return next(iter(UnityPy.load(str(path)).files.values()))


def textures(path, names):
    found = {}
    for o in load(path).objects.values():
        if o.type.name == 'Texture2D' and o.peek_name() in names:
            t = o.read(); found[t.m_Name] = t.image.convert('RGBA')
    if missing := set(names) - set(found):
        sys.exit(f'{path}: no texture named {", ".join(sorted(missing))}')
    return found


def scale(im, size):
    """Pixel art at a fractional scale: whole-number enlargement first, so edges stay crisp."""
    k = -(-size[0] // im.width)
    return im.resize((im.width * k, im.height * k), Image.NEAREST).resize(size, Image.BOX)


def grade(im, name):
    """The room's darkest tone is a grey-blue haze; this takes it down towards black and the sky up towards white."""
    if not GRADES[name]:
        return im
    black, white, gamma, colour = GRADES[name]
    curve = [round(255 * min(1, max(0, (v - black) / (white - black))) ** gamma) for v in range(256)]
    return ImageEnhance.Color(im.convert('RGB').point(curve * 3)).enhance(colour).convert('RGBA')


def world(t):
    x, y, sx, sy = t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalScale.x, t.m_LocalScale.y
    while t.m_Father.path_id:
        t = t.m_Father.read(); p, s = t.m_LocalPosition, t.m_LocalScale
        x, y, sx, sy = x * s.x + p.x, y * s.y + p.y, sx * s.x, sy * s.y
    return x, y, sx, sy


def opening(data, size):
    """The first room's scenery behind the play area (sky, ruin, statue, chains), each layer where the level puts it."""
    level, sheets = load(data / LEVEL), load(data / SHEETS)
    own = [e.path for e in level.externals].index(SHEETS) + 1
    left, right, top = VIEW; w = (right - left) * PPU; h = round(w * size[1] / size[0])
    layers, tex = [], {}
    for o in level.objects.values():
        if o.type.name != 'SpriteRenderer':
            continue
        r = o.read()
        if r.m_Sprite.file_id != own or r.m_SortingLayer > -6 or not r.m_Enabled:
            continue
        g = r.m_GameObject.read(); s = sheets.objects[r.m_Sprite.path_id].read(); t = s.m_RD.texture
        if g.m_IsActive and not t.file_id:
            layers.append(((r.m_SortingLayer, r.m_SortingOrder), world(g.m_Component[0].component.read()), r.m_FlipX, s.m_Rect, t.path_id))
    out = Image.new('RGBA', (w, h), (0, 0, 0, 255))
    for _, (x, y, sx, sy), flip, q, t in sorted(layers, key=lambda v: v[0]):
        if t not in tex:
            tex[t] = sheets.objects[t].read().image.convert('RGBA')
        low = tex[t].height - q.y
        im = tex[t].crop((int(q.x), int(low - q.height), int(q.x + q.width), int(low)))
        im = im.resize((max(1, round(im.width * abs(sx))), max(1, round(im.height * abs(sy)))), Image.NEAREST)
        if bool(flip) != (sx < 0):
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        layer = Image.new('RGBA', out.size); layer.paste(im, (round((x - left) * PPU - im.width / 2), round((top - y) * PPU - im.height / 2)))
        out.alpha_composite(layer)
    return scale(out, size)


def bubble(data):
    """The Penitent's mask in front of the menu's forest, 190 px square."""
    menu = textures(data / 'sharedassets1.assets', [PENITENT, FOREST])
    sheet = menu[PENITENT]; icon = menu[FOREST].crop((0, 0, 640, 360))
    icon.alpha_composite(sheet.crop((0, sheet.height - 360, 520, sheet.height)))  # the idle animation's first frame
    return icon.crop((137, 95, 327, 285))


def main():
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument('data', type=Path); ap.add_argument('out', type=Path)
    ap.add_argument('--gate', choices=('clear', 'solid'), default='solid'); ap.add_argument('--contrast', choices=GRADES, default='strong'); ap.add_argument('--vpk', type=Path); a = ap.parse_args()
    logo = textures(a.data / 'sharedassets0.assets', [LOGO])[LOGO]
    icon = bubble(a.data).resize((128, 128), Image.LANCZOS)

    gate = Image.new('RGBA', (280, 158), (0, 0, 0, 0) if a.gate == 'clear' else (10, 12, 14, 255))
    mark = la.shadowed_logo(logo, 252, 2 if a.gate == 'clear' else 4)
    gate.alpha_composite(mark, ((280 - mark.width) // 2, (158 - mark.height) // 2))
    splash = grade(opening(a.data, (960, 544)), a.contrast)

    a.out.mkdir(parents=True, exist_ok=True)
    for name, im in {'icon0': icon, 'bg0': la.cover_crop(splash, (840, 500)), 'pic0': splash}.items():
        (a.out / f'{name}.png').write_bytes(la.encode_png(la.indexed_png(im)))
    (a.out / 'startup.png').write_bytes(la.encode_png(la.indexed_transparent_png(gate) if a.gate == 'clear' else la.indexed_png(gate)))
    (a.out / 'template.xml').write_text(la.TEMPLATE_XML, encoding='utf-8', newline='\n')
    la.validate_livearea(la.collect_livearea_dir(a.out))
    if a.vpk:
        la.pack_vpk_livearea(a.vpk, a.out)
    print(f'LiveArea: {a.out}' + (f', packed into {a.vpk}' if a.vpk else ''))


if __name__ == '__main__':
    main()
