"""Inventory the installed Blasphemous (read-only): classes, layout fit, scenes, textures, shaders, scripts.

Usage: python -I tools/inventory.py <Blasphemous_Data> <out.json>
"""
import collections, json, sys, time
from pathlib import Path
import UnityPy
from UnityPy.helpers.Tpk import get_typetree_node
from UnityPy.helpers.UnityVersion import UnityVersion
from UnityPy.helpers.TypeTreeHelper import TypeTreeConfig, read_value
from UnityPy.streams import EndianBinaryReader

data, out = Path(sys.argv[1]), Path(sys.argv[2])
UnityPy.config.FALLBACK_UNITY_VERSION = '2017.4.40f1'
t0 = time.time()
env = UnityPy.load(str(data / 'data.unity3d'))
bundle = next(iter(env.files.values()))
files = {n: f for n, f in bundle.files.items() if hasattr(f, 'objects')}
other = {n: getattr(f, 'Length', None) for n, f in bundle.files.items() if not hasattr(f, 'objects')}
cfg = TypeTreeConfig(True, None, False)
nodes = {}
def node(cid, ver):
    if (cid, ver) not in nodes:
        try: nodes[cid, ver] = get_typetree_node(cid, UnityVersion.from_str(ver))
        except Exception: nodes[cid, ver] = None
    return nodes[cid, ver]
cls = collections.defaultdict(lambda: dict(n=0, bytes=0, ok=0, short=0, err=0, nolayout=0))
errs, scripts, refs = {}, {}, collections.Counter()
tex, shaders, scenes, clips = [], [], [], collections.Counter()
versions = collections.Counter()
for fn, f in files.items():
    versions[(f.header.version, f.unity_version)] += 1
    for o in f.objects.values():
        c = cls[o.type.name]; c['n'] += 1; c['bytes'] += o.byte_size; c['id'] = o.class_id
        raw = o.get_raw_data()
        nd = node(o.class_id, '2017.4.40f1')
        if nd is None: c['nolayout'] += 1; continue
        r = EndianBinaryReader(raw, endian='<')
        try: v = read_value(nd, r, cfg)
        except Exception as e:
            c['err'] += 1; errs.setdefault(o.type.name, f'{fn}:{o.path_id} {type(e).__name__} {e}'[:200]); continue
        left = len(raw) - r.Position
        if o.class_id != 114:
            c['ok' if left == 0 else 'short'] += 1
            if left: errs.setdefault(o.type.name, f'{fn}:{o.path_id} {left} bytes left of {len(raw)}')
        if o.class_id == 115: scripts[fn, o.path_id] = [v['m_AssemblyName'], v['m_Namespace'], v['m_ClassName']]
        elif o.class_id == 114:
            p = v['m_Script']; i = p['m_FileID']
            tgt = fn if i == 0 else f.externals[i - 1].path
            refs[tgt.split('/')[-1], p['m_PathID']] += 1
        elif o.class_id == 28: tex.append([v['m_Name'], v['m_Width'], v['m_Height'], v['m_TextureFormat'], v['m_MipCount'], v['m_CompleteImageSize'], fn])
        elif o.class_id == 48: shaders.append([v.get('m_ParsedForm', {}).get('m_Name'), len(v.get('m_ParsedForm', {}).get('m_SubShaders', [])), v.get('platforms')])
        elif o.class_id == 141: scenes = v.get('scenes') or v.get('levels')
low = {k.lower(): v for k, v in ((f'{a}|{b}', s) for (a, b), s in scripts.items())}
use = collections.Counter()
for (a, b), n in refs.items():
    s = low.get(f'{a}|{b}'.lower()); use['/'.join(s) if s else f'?{a}:{b}'] += n
json.dump(dict(versions=[[*k, n] for k, n in versions.items()], other=other, classes=cls, errors=errs, scenes=scenes,
    textures=tex, shaders=shaders, script_use=use.most_common()), open(out, 'w'), indent=1, default=str)
print('files', len(files), 'versions', dict(versions), 'secs', round(time.time() - t0))
print('non-serialized', len(other), sum(x or 0 for x in other.values()) >> 20, 'MiB')
for k, c in sorted(cls.items(), key=lambda x: -x[1]['n']): print(f"{c['n']:>8} {c['bytes']>>10:>8}K ok={c['ok']} short={c['short']} err={c['err']} nolayout={c['nolayout']} {k}")
print('ERRORS', json.dumps(errs, indent=1))
print('scenes', len(scenes), scenes[:12])
fmt = collections.defaultdict(lambda: [0, 0])
for x in tex: fmt[x[3]][0] += 1; fmt[x[3]][1] += x[5]
print('textures by format {fmt:[n,bytes]}', dict(fmt)); print('biggest', sorted(tex, key=lambda x: -x[5])[:12])
print('shaders', len(shaders), sorted({str(s[0]) for s in shaders}))
print('script classes', len(use)); print('\n'.join(f'{n:>7} {s}' for s, n in use.most_common(70)))
