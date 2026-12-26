"""Makes the Vita's data folder: the converted game without its .NET assemblies and without the pixels the texture pack holds.
Usage: stage_vita.py <Blasphemous_Data> <texture pack> <out Data folder>"""
import hashlib, mmap, re, shutil, struct, sys
from pathlib import Path
R = Path(__file__).resolve().parents[1]
for p in ('port/convert', 'references/radical/tools/texture-subst'): sys.path.insert(0, str(R/p))
import layouts, subst, values
V, TEXTURE = '6000.3.23f1', 28
PACKED = 'radical-files.bin'
node = layouts.node(TEXTURE, V)


def cut(src, dst, listed):
    """Copies a serialized file, leaving out the image bytes of the textures in `listed`. Returns how many it cut."""
    with open(src, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m, open(dst, 'wb') as o:
        data = struct.unpack_from('>q', m, 32)[0]; head = bytearray(m[:data]); p = m.find(b'\0', 48) + 1 + 4
        n = struct.unpack_from('<i', m, p + 1)[0]; p += 5; cls, done, rows = [], 0, []
        for _ in range(n):
            c = struct.unpack_from('<i', m, p)[0]; cls.append(c); p += 7 + (16 if c == 114 else 0) + 16
        n = struct.unpack_from('<i', m, p)[0]; p += 4
        for _ in range(n):
            p += -p % 4; rows.append((p, *struct.unpack_from('<qqIi', m, p))); p += 24
        o.write(head); at = 0
        for q, pid, off, size, t in sorted(rows, key=lambda r: r[2]):
            o.write(bytes(-at % 16)); at += -at % 16
            if cls[t] == TEXTURE and pid in listed:
                v = values.read(node, m[data + off:data + off + size])
                if v['m_StreamData']['size']: raise SystemExit(f'{src.name} {pid}: streamed')
                v['image data'] = b''; raw = values.write(v, node); o.write(raw); size = len(raw); done += 1
            else:
                for k in range(data + off, data + off + size, 1 << 24): o.write(m[k:min(k + (1 << 24), data + off + size)])
            struct.pack_into('<qI', head, q + 8, at, size); at += size
        struct.pack_into('>q', head, 24, data + at); o.seek(0); o.write(head)
    if done != len(listed): raise SystemExit(f'{src.name}: cut {done} of {len(listed)} textures')
    return done


def pack_files(folder):
    """Moves the level and sharedassets files into one container (Radical's runtime/serialize/packed_fs.h): the console
    takes over 100 ms to find a file among thousands. Small sharedassets come first, side by side, since a scene uses
    dozens of them; the rest are in scene order."""
    files = []
    for p in folder.iterdir():
        m = re.fullmatch(r'(level|sharedassets)(\d+)(?:\.assets)?', p.name)
        if m: files.append((p.name.lower(), p, m[1] == 'level', int(m[2]), p.stat().st_size))
    names = sorted(files); blob = ''.join(f[0] for f in names).encode()
    at = 20 + 24 * len(files) + len(blob); where = {}
    order = sorted(files, key=lambda f: (f[2] or f[4] > 1 << 16, f[3], not f[2]))
    for f in order: at += -at % 16; where[f[0]] = at; at += f[4]
    out = folder/PACKED
    with open(out, 'wb') as o:
        o.write(b'RADFILES' + struct.pack('<III', 1, len(files), len(blob))); n = 0
        for f in names: o.write(struct.pack('<QQII', where[f[0]], f[4], n, len(f[0]))); n += len(f[0])
        o.write(blob)
        for f in order:
            o.write(bytes(where[f[0]] - o.tell()))
            with open(f[1], 'rb') as i: shutil.copyfileobj(i, o, 1 << 22)
    if out.stat().st_size != at: raise SystemExit(f'{PACKED}: wrong size')
    for f in files: f[1].unlink()
    print(f'{len(files)} files in {PACKED}, {at/2**20:.0f} MiB')


def main():
    src, pack, out = map(Path, sys.argv[1:4])
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True); raw = (pack/'manifest.bin').read_bytes(); listed, total, n = {}, 0, 0
    for r in subst.read_manifest(raw).textures:
        if r.asset.data_kind == subst.INLINE: listed.setdefault(r.file, set()).add(r.path_id)
    for p in sorted(src.rglob('*')):
        rel = p.relative_to(src)
        if not p.is_file() or rel.parts[0] in ('Managed', 'Plugins'): continue
        (out/rel).parent.mkdir(parents=True, exist_ok=True); k = listed.pop(rel.as_posix(), None)
        if k: n += cut(p, out/rel, k)
        else: shutil.copyfile(p, out/rel)
        total += (out/rel).stat().st_size
    if listed: raise SystemExit(f'not in the data: {list(listed)[:3]}')
    pack_files(out)
    d = out/subst.DEFAULT_FOLDER; d.mkdir()
    for f in ('manifest.bin', subst.CONTAINER): shutil.copyfile(pack/f, d/f); total += (d/f).stat().st_size
    (out/subst.REQUIRED_NAME).write_text(hashlib.sha256(raw).hexdigest(), encoding='ascii')
    print(f'{n} textures cut; {total/2**20:.0f} MiB in {out}')


main()
