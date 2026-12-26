"""The trophy pack (TROPHY.TRP), made from the player's own copy of the game: its achievement list, icons and texts (nothing is shipped).

Usage: trophies.py <Blasphemous_Data> <out> [--vpk <vpk>]   --vpk also packs it into that VPK

The game's 45 achievements become trophies 1 to 45, with a platinum on top. port/compat/Trophies.cs unlocks them by the same
numbers. A console needs the NoTrpDrm plugin, because the pack can't carry Sony's signature."""
import argparse, importlib.util, struct, sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

spec = importlib.util.spec_from_file_location('port_livearea', Path(__file__).resolve().with_name('livearea.py'))  # Radical's has the same name
art = importlib.util.module_from_spec(spec); spec.loader.exec_module(art)  # the port's LiveArea pictures; also puts Radical's tools on the path
import trp  # noqa: E402  Radical's pack writer and checks

COMM_ID = 'BLSR00001_00'  # <title id>_00, which the Vita host looks for by itself
# Trophy number = place in this list, from 1. Never reorder: the console keeps progress by number. The game has no AC45.
IDS = [f'AC{n:02d}' for n in (*range(1, 45), 46)]
GOLD = {'AC43', 'AC44', 'AC46'}  # no flasks, under 3 hours, 100%
SILVER = {'AC10', 'AC12', 'AC13', 'AC15', 'AC19', 'AC24', 'AC39', 'AC40'}  # 3 gold + 8 silver + 34 bronze = 1020 points (Sony's limit: 950 to 1050)
# The game's text columns in order: the Vita's language codes each serves, and the platinum's description, the one text the game lacks.
LANGUAGES = [((3,), 'Consigue todos los demás trofeos.'), ((1, 18), 'Earn every other trophy.'), ((2,), 'Obtenez tous les autres trophées.'),
             ((4,), 'Erhaltet alle anderen Trophäen.'), ((5,), 'Ottieni tutti gli altri trofei.'), ((10, 11), '获得所有其他奖杯。'),
             ((8,), 'Получите все остальные трофеи.'), ((0,), '他のすべてのトロフィーを獲得する。'), ((7, 17), 'Obtenha todos os outros troféus.'),
             ((9,), '다른 모든 트로피를 획득한다')]
ENGLISH = 1


class Reader:
    def __init__(self, data, at): self.d, self.p = data, at
    def int(self): self.p += 4; return struct.unpack_from('<i', self.d, self.p - 4)[0]
    def text(self): n = self.int(); v = self.d[self.p:self.p + n].decode('utf-8'); self.p += n + -n % 4; return v


def behaviour(sf, name, key):
    """The raw data of the MonoBehaviour of that name which holds `key`."""
    for o in sf.objects.values():
        if o.type.name == 'MonoBehaviour' and key in (raw := o.get_raw_data()) and (name is None or o.peek_name() == name): return raw
    sys.exit(f'resources.assets: nothing holds {key.decode()}')


def achievements(sf):
    """{id: (sprite's path id, whether the game can hide it)}"""
    raw = behaviour(sf, 'BASE_GAME_ACHIEVEMENTS', b'AC01'); r = Reader(raw, raw.index(b'\x04\0\0\0AC01') - 4); out = {}
    for _ in range(r.int()):
        ac = r.text(); r.int(); r.text(); r.text(); r.int()  # progress, editor-only name and description, sprite's file
        sprite = r.int(); r.int(); r.int(); hidden = r.int(); r.int()  # status before it, kept in New Game+ after
        out[ac] = (sprite, bool(hidden))
    if r.p != len(raw) or sorted(out) != sorted(IDS): sys.exit(f'The achievement list is not the one this tool knows: {sorted(out)}')
    return out


def texts(raw, term):
    """The term's text in each of the game's languages."""
    key = term.encode(); r = Reader(raw, raw.index(struct.pack('<i', len(key)) + key)); r.text()
    while r.int() != len(LANGUAGES): pass  # its type and an empty description come first
    return [r.text().strip() for _ in LANGUAGES]


def tile(im):
    """A trophy picture: the game's 32 px icon enlarged 7 times, so its pixels stay even."""
    out = Image.new('RGBA', trp.TROPHY_ICON_SIZE, (14, 10, 18, 255)); out.alpha_composite(im.convert('RGBA').resize((224, 224), Image.NEAREST), (8, 8)); return out


def platinum(data, frame):
    """The Penitent's mask in cold grey, inside the border of the game's own icons."""
    face = ImageOps.autocontrast(art.bubble(data).convert('L'), cutoff=1).resize((176, 176), Image.LANCZOS)
    face = ImageOps.colorize(face, (14, 10, 18), (232, 240, 250), (112, 128, 150))
    fade = Image.new('L', (176, 176), 0); ImageDraw.Draw(fade).ellipse((10, 4, 165, 171), fill=255)
    out = tile(frame); out.paste((14, 10, 18, 255), (40, 40, 200, 200)); out.paste(face, (32, 32), fade.filter(ImageFilter.GaussianBlur(7))); return out


def banner(data):
    out = art.la.cover_crop(art.grade(art.opening(data, (960, 544)), 'strong'), trp.ICON0_SIZE).convert('RGB')
    out = ImageEnhance.Brightness(out).enhance(0.55).convert('RGBA')
    mark = art.la.shadowed_logo(art.textures(data / 'sharedassets0.assets', [art.LOGO])[art.LOGO], 270, 3)
    out.alpha_composite(mark, ((out.width - mark.width) // 2, (out.height - mark.height) // 2)); return out


def build(data):
    sf = art.load(data / 'resources.assets'); known = achievements(sf); words = behaviour(sf, None, b'Achievements/AC01_NAME')
    names = {ac: (texts(words, f'Achievements/{ac}_NAME'), texts(words, f'Achievements/{ac}_DESC')) for ac in IDS}
    icons = [sf.objects[known[ac][0]].read().image for ac in IDS]

    def table(lang):
        rows = [{'id': 0, 'ttype': 'P', 'hidden': False, 'name': 'Blasphemous', 'detail': LANGUAGES[lang][1]}]
        for n, ac in enumerate(IDS, 1):
            name, desc = names[ac]
            rows.append({'id': n, 'ttype': 'G' if ac in GOLD else 'S' if ac in SILVER else 'B', 'hidden': known[ac][1],
                         'name': name[lang] or name[ENGLISH], 'detail': desc[lang] or desc[ENGLISH]})
        return rows
    png = art.la.encode_png
    pictures = {0: png(platinum(data, icons[-1]))} | {n: png(tile(im)) for n, im in enumerate(icons, 1)}
    local = {f'{code:02d}': {'title': 'Blasphemous', 'detail': 'Blasphemous', 'trophies': table(i)} for i, (codes, _) in enumerate(LANGUAGES) for code in codes}
    return table(ENGLISH), png(banner(data)), pictures, local


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('data', type=Path); ap.add_argument('out', type=Path); ap.add_argument('--vpk', type=Path); a = ap.parse_args()
    rows, icon0, pictures, local = build(a.data)
    pack = trp.build_trp_pack(COMM_ID, 'Blasphemous', 'Blasphemous', rows, icon0, pictures, localized=local)
    a.out.mkdir(parents=True, exist_ok=True); file = a.out / 'TROPHY.TRP'; file.write_bytes(pack)
    entries = trp.verify_trp_comm_id(pack, COMM_ID)
    if a.vpk: trp.pack_vpk_trophy(a.vpk, COMM_ID, file)
    print(f'Trophies: {len(rows)}, {len(entries)} files, {len(pack)} bytes in {file}' + (f', packed into {a.vpk}' if a.vpk else ''))


if __name__ == '__main__':
    main()
