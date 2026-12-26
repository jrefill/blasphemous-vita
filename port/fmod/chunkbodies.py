import sys, struct; sys.path.insert(0, '.'); import fmod_bank as fb
from pathlib import Path
D = Path(r'C:/Program Files (x86)/Steam/steamapps/common/Blasphemous/Blasphemous_Data/StreamingAssets')
def bodies(kind, banks=None):
    kind = kind.ljust(4).encode(); out = []
    for f in sorted(D.glob('*.bank')):
        if banks and f.stem not in banks: continue
        d = f.read_bytes()
        def walk(a, b):
            for c, s, e in fb.chunks(d, a, b):
                if c == b'LIST': walk(s + 4, e)
                elif c == kind: out.append((f.stem, d[s:e]))
        top = {c: (s, e) for c, s, e in fb.chunks(d, 12, len(d))}
        walk(top[b'LIST'][0] + 4, top[b'LIST'][1])
    return out
