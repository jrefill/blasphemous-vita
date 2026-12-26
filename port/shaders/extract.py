"""Collects every Direct3D 11 program of the converted game, with its keywords and bindings.
Usage: extract.py <Blasphemous_Data> <out folder>   writes <out>/shaders.json and <out>/dxbc/<sha>.dxbc"""
import hashlib, json, mmap, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'convert'))
import layouts, lz4.block, values
V = '6000.3.23f1'


def objects(m, want):
    """Raw bytes of each object of class `want` in a format 22 file, without reading the rest."""
    if struct.unpack_from('>I', m, 8)[0] != 22: return
    data = struct.unpack_from('>q', m, 32)[0]
    p = m.find(b'\0', 48) + 1 + 4
    if m[p]: raise ValueError('embedded type trees')
    n = struct.unpack_from('<i', m, p + 1)[0]; p += 5; cls = []
    for _ in range(n):
        c = struct.unpack_from('<i', m, p)[0]; cls.append(c); p += 7 + (16 if c == 114 else 0) + 16
    n = struct.unpack_from('<i', m, p)[0]; p += 4
    for _ in range(n):
        p += -p % 4
        pid, off, size, t = struct.unpack_from('<qqIi', m, p); p += 24
        if cls[t] == want: yield pid, m[data + off:data + off + size]


class Reader:
    def __init__(self, b): self.b, self.p = b, 0
    def i(self, n=1):
        r = struct.unpack_from(f'<{n}i', self.b, self.p); self.p += 4*n; return r if n > 1 else r[0]
    def s(self):
        n = self.i(); r = self.b[self.p:self.p+n].decode(); self.p += n + -n % 4; return r


def code(e):
    r = Reader(e); r.i(6); kws = [r.s() for _ in range(r.i())]; n = r.i(); c = e[r.p:r.p+n]
    return kws, c[c.find(b'DXBC'):]


def params(e):
    r = Reader(e); r.i(); cbs, names, tex, smp = [], {}, [], []
    def members():
        return [dict(zip(('name', 'type', 'rows', 'cols', 'matrix', 'array', 'offset'), (r.s(), *r.i(6)))) for _ in range(r.i())]
    for _ in range(r.i()):
        cb = {'name': r.s(), 'size': r.i(), 'members': members()}
        if r.i(): raise ValueError('struct constants')
        cbs.append(cb)
    for _ in range(r.i()):
        n, k = r.s(), r.i()
        if k == 0: i, s, d = r.i(3); tex.append({'name': n, 'index': i, 'sampler': s, 'dim': d >> 1})
        elif k == 1: names[n] = r.i(2)[0]
        else: smp.append(r.i(2))
    for cb in cbs: cb['slot'] = names[cb['name']]
    return {'buffers': cbs, 'textures': tex}


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2]); (out/'dxbc').mkdir(parents=True, exist_ok=True); found, node = {}, layouts.node(48, V)
    files = [p for p in sorted(root.iterdir()) if p.is_file() and p.stat().st_size > 64 and (p.suffix == '.assets' or p.suffix == '' and not p.name.startswith('level'))]
    files += [root/'Resources/unity default resources', root/'Resources/unity_builtin_extra']
    for path in files:
        if not path.exists() : continue
        with open(path, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            for pid, raw in objects(m, 48):
                v = values.read(node, raw); pf = v['m_ParsedForm']; name = pf['m_Name']
                if not v['platforms']: continue
                b = lz4.block.decompress(bytes(v['compressedBlob']), uncompressed_size=v['decompressedLengths'][0][0])
                blob = [b[o:o+n] for o, n, _ in (struct.unpack_from('<iii', b, 4 + 12*k) for k in range(struct.unpack_from('<i', b)[0]))]
                ps_i, passes = 0, []
                for ss in pf['m_SubShaders'][:1]:
                    for ps in ss['m_Passes']:
                        P = {'state': ps['m_State'], 'vertex': [], 'fragment': [], 'type': ps.get('m_Type')}
                        for st, key in (('progVertex', 'vertex'), ('progFragment', 'fragment')):
                            for tier, pt in zip(ps[st]['m_PlayerSubPrograms'], ps[st]['m_ParameterBlobIndices']):
                                for sp, pi in zip(tier, pt):
                                    kws, dx = code(blob[sp['m_BlobIndex']]); h = hashlib.sha256(dx).hexdigest()[:16]
                                    (out/'dxbc'/(h + '.dxbc')).write_bytes(dx)
                                    P[key].append({'keywords': sorted(kws), 'dxbc': h, **params(blob[pi])})
                        passes.append(P)
                d = {'file': path.name, 'id': pid, 'passes': passes}
                if name in found and json.dumps(found[name]['passes']) != json.dumps(passes): print('differs:', name, path.name, found[name]['file'])
                found.setdefault(name, d)
    (out/'shaders.json').write_text(json.dumps(found, indent=1))
    for n, d in sorted(found.items()): print(f"{n}  passes {[(len(p['vertex']), len(p['fragment'])) for p in d['passes']]}  {d['file']}")
    print(len(found), 'shaders', len(list((out/'dxbc').iterdir())), 'programs')


main()
