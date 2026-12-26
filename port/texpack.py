"""Makes the Vita's texture pack: palettes where a texture has few enough colours (no loss at all), else the closest fit.
Usage: texpack.py scan <Blasphemous_Data> <scan.json>          counts every texture's colours (kept between runs)
       texpack.py build <Blasphemous_Data> <scan.json> <out>   writes Radical's substitution pack (docs/texture-subst.md)"""
import hashlib, json, mmap, re, sys, time
from pathlib import Path
R = Path(__file__).resolve().parents[1]
for p in ('.tooling/pylib', 'port/convert', 'references/radical/tools/texture-subst'): sys.path.insert(0, str(R/p))
import numpy as np
import layouts, struct, subst, values
src = (R/'port/shaders/extract.py').read_text().split('class Reader')[0].replace('Path(__file__).resolve().parents[1]', 'R/"port"')
exec(compile(src, 'extract', 'exec'))
RGB24, RGBA32, ALPHA8, DXT1, DXT5 = 3, 4, 1, 10, 12


def textures(root):
    node = layouts.node(28, V)
    for p in sorted(root.iterdir()):
        if not p.is_file() or p.stat().st_size < 64 or p.suffix not in ('', '.assets'): continue
        with open(p, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            for pid, raw in objects(m, 28):
                t = values.read(node, raw); s = t['m_StreamData']; data = bytes(t['image data'])
                if s['size']:
                    with open(root/s['path'].split('/')[-1], 'rb') as g: g.seek(s['offset']); data = g.read(s['size'])
                yield p.name, pid, t, data


def rgba(t, data):
    """(h, w, 4) bytes, bottom row first, of an uncompressed texture without mips; None for others."""
    w, h, f = t['m_Width'], t['m_Height'], t['m_TextureFormat']
    if t['m_MipCount'] > 1: return None
    if f == RGBA32: return np.frombuffer(data, np.uint8, w*h*4).reshape(h, w, 4)
    if f == RGB24:
        a = np.full((h, w, 4), 255, np.uint8); a[..., :3] = np.frombuffer(data, np.uint8, w*h*3).reshape(h, w, 3); return a
    return None


def scan(root, out):
    old = json.loads(out.read_text()) if out.exists() else {}; new = {}; t0 = time.time()
    for file, pid, t, data in textures(root):
        sha = hashlib.sha256(data).hexdigest(); k = f'{file}:{pid}'
        if old.get(k, {}).get('sha') == sha: new[k] = old[k]; continue
        e = new[k] = {'sha': sha, 'name': t['m_Name'], 'w': t['m_Width'], 'h': t['m_Height'], 'format': t['m_TextureFormat'], 'bytes': len(data),
                      'filter': t['m_TextureSettings']['m_FilterMode'], 'wrap': t['m_TextureSettings']['m_WrapU'], 'readable': bool(t['m_IsReadable'])}
        a = rgba(t, data)
        if a is not None:
            u = np.unique(a.view('<u4').ravel()); e['colors'] = int(u.size); vis = u[(u >> 24) != 0]; e['visible'] = int(vis.size) + int(vis.size != u.size)
    out.write_text(json.dumps(new)); print(len(new), 'textures', round(time.time() - t0), 's')


if __name__ == '__main__':
    if sys.argv[1] == 'scan': scan(Path(sys.argv[2]), Path(sys.argv[3]))
KEEP = re.compile(r'mask|map|palette|ramp|lut|gradient', re.I)  # readable textures the game's code may really read


def build(root, scan_file, out):
    """Palettes hold a texture's exact colours when it has at most 16 or 256 (counting every see-through pixel as one colour
    only if that is what makes it fit). The few richer ones are rounded to 256; the report says how far off they are."""
    S = json.loads(scan_file.read_text()); w = subst.Writer('blasphemous'); lossy, left, kinds, t0 = [], [], {}, time.time()
    for file, pid, t, data in textures(root):
        e = S[f'{file}:{pid}']; W, H, n = e['w'], e['h'], e.get('colors'); sha = hashlib.sha256(data)
        if sha.hexdigest() != e['sha']: raise SystemExit(f'{file} {pid}: changed since the scan')
        why = ('format or smoothing' if n is None or e['filter'] else 'over 4096' if max(W, H) > 4096 else 'small' if W * H * 4 <= 8192 else
               'read by code' if e['readable'] and (KEEP.search(e['name']) or len(data) < 65536) else None)
        pot = W & W - 1 == 0 == H & H - 1
        if not why and e['wrap'] != 1 and not pot: why = 'repeats at an odd size'
        if why: left.append((why, len(data), e['name'], W, H)); continue
        a = rgba(t, data)
        if n > 256: a = a.copy(); a[a[..., 3] == 0] = 0
        u, inv, cnt = np.unique(a.view('<u4').ravel(), return_inverse=True, return_counts=True)
        four = u.size <= 16 and e['wrap'] == 1
        if u.size > 256:
            pal, lut = subst._quantize_palette_rgba(u, u.view(np.uint8).reshape(-1, 4), cnt, 256)
            d = u.view(np.uint8).reshape(-1, 4).astype(np.float32) - np.asarray(pal, '<u4').view(np.uint8).reshape(-1, 4)[lut].astype(np.float32)
            vis = (u >> 24) != 0; err = np.abs(d).max(1); lossy.append((float((err[vis] * cnt[vis]).sum() / max(1, cnt[vis].sum())), float(err[vis].max()), u.size, e['name']))
            inv = np.asarray(lut)[inv]
        else: pal = u
        p = np.zeros(16 if four else 256, '<u4'); p[:len(pal)] = pal; idx = inv.reshape(H, W).astype(np.uint8)
        if four:
            if W & 1: idx = np.pad(idx, ((0, 0), (0, 1)))
            idx = idx[:, 0::2] | idx[:, 1::2] << 4
        blob = p.tobytes() + idx.tobytes(); fmt = subst.P4_ABGR if four else subst.P8_ABGR
        if u.size <= 256 and not np.array_equal(subst.decode_paletted(blob, W, H, fmt), a): raise SystemExit(f'{e["name"]}: not exact')
        s = t['m_StreamData']; st = s['size'] > 0
        info = subst.AssetInfo(name=e['name'], width=W, height=H, texture_format=e['format'], mip_count=max(1, t['m_MipCount']),
                               complete_image_size=t['m_CompleteImageSize'], data_kind=subst.STREAM if st else subst.INLINE,
                               stream_path=s['path'] if st else None, data_offset=s['offset'] if st else 0, data_size=len(data),
                               source_sha256=sha.digest(), readable=e['readable'])
        w.add(file, pid, info, fmt, W, H, 1, blob, approved_readable=e['readable'])
        k = kinds.setdefault(('P4' if four else 'P8') + (' rounded' if u.size > 256 else ''), [0, 0, 0]); k[0] += 1; k[1] += len(data); k[2] += len(blob)
    w.write(out); lossy.sort(reverse=True)
    for k, v in kinds.items(): print(f'{k:12}{v[0]:6} {v[1]/2**20:7.0f} MiB -> {v[2]/2**20:6.0f} MiB')
    print('pack', round((out/'textures.bin').stat().st_size / 2**20), 'MiB on the card;', round(time.time() - t0), 's')
    print('rounded, worst first (mean error of 255, largest, colours):', [(round(a, 1), b, c, d) for a, b, c, d in lossy[:8]])
    for r in sorted({x[0] for x in left}): q = [x for x in left if x[0] == r]; print(f'left alone, {r}: {len(q)}, {sum(x[1] for x in q)/2**20:.0f} MiB', [x[2:] for x in sorted(q, key=lambda x: -x[1])[:6]])


if __name__ == '__main__' and sys.argv[1] == 'build': build(*map(Path, sys.argv[2:5]))
