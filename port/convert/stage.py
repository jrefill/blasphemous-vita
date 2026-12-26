"""Blasphemous's data.unity3d (2017.4.40f1) -> 6000.3.23f1 player files, each re-read to check it.

Usage: python stage.py <Blasphemous_Data> <out dir> [--only a,b] [--check] [--video <dir>]
  --check converts without writing; --video first makes the cutscenes for the Vita there (port/video.py; needs VIDEO_CLIPS=<dir>/clips.json)
"""
import argparse, collections, json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import UnityPy  # noqa: E402
import archive, layouts, migrate, scripts, sfile, sheets, values  # noqa: E402,E401
from migrate import SOURCE, TARGET  # noqa: E402


class Context:
    def __init__(self):
        self.notes, self.missing, self.fail = collections.Counter(), collections.defaultdict(collections.Counter), {}
    def note(self, s): self.notes[s] += 1


def files(bundle):
    """(name, its SerializedFile) of every data file, one at a time."""
    for name in bundle.files:
        sf = bundle.serialized(name)
        if sf: yield name, sf


def load_scripts(bundle):
    """{(file name, path id): 'assembly:namespace.class'} of every MonoScript."""
    n, out = layouts.node(115, SOURCE), {}
    for name, sf in files(bundle):
        for pid, o in sf.objects.items():
            if o.class_id == 115:
                d = values.read(n, sf.raw(o))
                out[name.lower(), pid] = f"{d['m_AssemblyName'].removesuffix('.dll')}:{d['m_Namespace']}.{d['m_ClassName']}"
    return out


def make_videos(bundle, data, out):
    sys.path.insert(0, str(HERE.parent))
    import video
    table = {}
    for _, sf in files(bundle):
        for o in sf.objects.values():
            if o.type.name != 'VideoClip': continue
            v = values.read(layouts.node(o.class_id, SOURCE), sf.raw(o)); e = v['m_ExternalResources']
            table[v['m_Name']] = (e['m_Source'], int(e['m_Offset']), int(e['m_Size']))
    if not table: raise SystemExit('no VideoClips in the game data')
    video.make(data, table, out)


def repack(ctx, sf):
    """{path ID: values} of the sheets over the Vita's limit and their frames, rearranged (sheets.py), and the objects
    to add: [(new path ID, the sheet's object)]."""
    changed, added, big = {}, [], []
    for pid, o in sf.objects.items():
        if o.type.name == 'Texture2D' and o.byte_size > 64:
            w, h, f = sheets.texture_size(sf.raw(o, 4096))
            if max(w, h) > sheets.LIMIT and f == sheets.RGBA32: big.append((pid, o))
    if not big: return changed, added
    node, free = layouts.node(213, SOURCE), max(sf.objects) + 1
    frames = [(pid, values.read(node, sf.raw(o))) for pid, o in sf.objects.items() if o.type.name == 'Sprite']
    for pid, o in big:
        t = values.read(layouts.node(28, SOURCE), sf.raw(o)); at = {'m_FileID': 0, 'm_PathID': pid}
        mine = [(p, s) for p, s in frames if s['m_RD']['texture'] == at]
        if not mine or t['m_MipCount'] != 1 or t['m_StreamData']['size']: continue
        for new, v in sheets.repack(t, mine, free):
            changed[new or pid] = v
            if new: added.append((new, o)); free = new + 1
        changed.update(mine); ctx.note(f"{t['m_Name']}: {len(mine)} frames moved out of {t['m_Width']}x{t['m_Height']}")
    return changed, added


def convert(ctx, defaults, sf, keep=bytes):
    out = sfile.File(TARGET, int(sf.target_platform), user_information=sf.userInformation or '')
    out.scripts = [(s.local_serialized_file_index, s.local_identifier_in_file) for s in sf.script_types]
    out.externals = [sfile.External(e.path, e.guid or bytes(16), e.type) for e in sf.externals]
    index, done = {}, collections.Counter()
    changed, added = repack(ctx, sf)
    for pid, o in [*sf.objects.items(), *added]:
        cid, name, raw = o.class_id, o.type.name, None if pid in changed else sf.raw(o)
        if name in migrate.DROP_NAMES: done['dropped'] += 1; continue
        st = o.serialized_type
        if name == 'MonoBehaviour':
            try:
                data = migrate.monobehaviour(ctx, sf, raw, defaults)
            except Exception as e:  # noqa: BLE001
                done['failed'] += 1
                k = migrate.script_key(ctx, sf, raw)
                ctx.fail.setdefault(f'MonoBehaviour {k}', [0, f'{sf.name}:{pid} {type(e).__name__}: {e}'])[0] += 1
                continue
        else:
            try:
                v = changed.pop(pid) if pid in changed else values.read(layouts.node(cid, SOURCE), raw)
                rule = migrate.RULES.get(name)
                if rule: rule(ctx, v)
                n6, miss = layouts.node(cid, TARGET), set()
                fitted = values.fit(v, n6, defaults, n6.m_Type, missing=miss)
                data = values.write(fitted, n6)
                values.read(n6, data)  # raises unless the new layout consumes exactly these bytes
                for p in miss: ctx.missing[name][p] += 1
            except Exception as e:  # noqa: BLE001
                done['failed'] += 1
                ctx.fail.setdefault(name, [0, f'{sf.name}:{pid} {type(e).__name__}: {e}'])[0] += 1
                continue
        key = (cid, st.script_type_index if cid == 114 else -1, st.script_id if cid == 114 else None)
        if key not in index:
            t = sfile.Type(cid, key[1], st.script_id or bytes(16), st.old_type_hash or bytes(16)) if cid == 114 \
                else sfile.Type(cid, -1, bytes(16), layouts.type_hash(cid, TARGET))
            index[key] = out.type_index(t)
        out.objects.append(sfile.Object(pid, index[key], keep(data))); done['objects'] += 1
    return out, done


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('data', type=Path); ap.add_argument('out', type=Path)
    ap.add_argument('--only'); ap.add_argument('--layouts', type=Path, required=True, help='folder with layouts-old.json and layouts-new.json')
    ap.add_argument('--check', action='store_true'); ap.add_argument('--video', type=Path); a = ap.parse_args()
    UnityPy.config.FALLBACK_UNITY_VERSION = SOURCE
    defaults, ctx = values.Defaults(json.loads((HERE / 'defaults.json').read_text())), Context()
    bundle = archive.Archive(a.data / 'data.unity3d')
    ctx.layouts = scripts.Layouts((a.layouts / 'layouts-old.json').read_text(), (a.layouts / 'layouts-new.json').read_text(), {})
    ctx.scripts = load_scripts(bundle)
    if a.video: make_videos(bundle, a.data, a.video)
    only, total, t0 = set(a.only.split(',')) if a.only else None, collections.Counter(), time.time()
    a.out.mkdir(parents=True, exist_ok=True)
    for n, name in enumerate(bundle.files):
        if a.video and n % 50 == 0: print(f'files {n} of {len(bundle.files)}', flush=True)
        if only and name not in only: continue
        sf = bundle.serialized(name)
        if not sf: continue
        spool = sfile.Spool(a.out)
        f, done = convert(ctx, defaults, sf, spool.keep); total.update(done); total['files'] += 1
        if not a.check:
            p = a.out / name; p.parent.mkdir(parents=True, exist_ok=True); sfile.write(f, p)
            if (back := sfile.count(p)) != len(f.objects): raise SystemExit(f'{name}: {back} of {len(f.objects)} objects read back')
            total['bytes'] += p.stat().st_size
        spool.close()
    # Unity's built-in meshes, font and shaders (the quad the game draws its 640x360 screen on) are a file of their own.
    name = 'Resources/unity default resources'
    if not only or name in only:
        sf = next(iter(UnityPy.load(str(a.data / name)).files.values())); sf.raw = lambda o, most=None: o.get_raw_data()[:most]
        f, done = convert(ctx, defaults, sf); total.update(done); total['files'] += 1
        if not a.check:
            (a.out / 'Resources').mkdir(exist_ok=True); sfile.write(f, a.out / name)
            if sfile.count(a.out / name) != len(f.objects): raise SystemExit(f'{name}: not every object read back')
    print(dict(total), f'{time.time() - t0:.0f} s')
    for k, n in sorted(ctx.notes.items()): print(f'  {n:>7} {k}')
    for k, (n, e) in ctx.fail.items(): print(f'FAIL {k} x{n}: {e}')
    for c, d in sorted(ctx.missing.items()):
        u = sorted(p for p in d if f'{c}.{p}' not in defaults.table)
        if u: print(f'zero-default {c}: {", ".join(u)[:420]}')


main()
