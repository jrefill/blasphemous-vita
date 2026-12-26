"""Hex dumps of a bank's chunk bodies by kind: dump.py <bank> <CHUNK> [count]"""
import sys, struct
sys.path.insert(0, '.')
import fmod_bank as fb
from pathlib import Path
d = Path(sys.argv[1]).read_bytes()
want = sys.argv[2].ljust(4).encode(); n = int(sys.argv[3]) if len(sys.argv) > 3 else 4
found = 0
def walk(a, b):
    global found
    for cid, s, e in fb.chunks(d, a, b):
        if cid == b'LIST': walk(s + 4, e)
        elif cid == want and found < n:
            found += 1; body = d[s:e]
            print(f'-- {len(body)} bytes'); print(' '.join(body[i:i+4].hex() for i in range(0, len(body), 4)))
top = {cid: (s, e) for cid, s, e in fb.chunks(d, 12, len(d))}
walk(top[b'LIST'][0] + 4, top[b'LIST'][1])
