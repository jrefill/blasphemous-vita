"""Field paths that differ between two Unity versions for the classes in an inventory.
Usage: python -I tools/layout_diff.py work/inventory.json <from> <to> <defaults.json>"""
import json, sys
from UnityPy.helpers.Tpk import get_typetree_node
from UnityPy.helpers.UnityVersion import UnityVersion
inv, a, b = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3]
raw = open(sys.argv[4]).read()
def paths(cid, ver):
    try: n = get_typetree_node(cid, UnityVersion.from_str(ver))
    except Exception: return None
    out = {}
    def walk(x, p):
        for c in x.m_Children:
            q = f'{p}.{c.m_Name}' if p else c.m_Name
            out[q] = c.m_Type; walk(c, q)
    walk(n, ''); return out
for k, c in sorted(inv['classes'].items(), key=lambda x: -x[1]['n']):
    o, n = paths(c['id'], a), paths(c['id'], b)
    if o is None or n is None: print(f"{k} ({c['n']}): MISSING from={o is not None} to={n is not None}"); continue
    rem = [p for p in o if p not in n]; add = [p for p in n if p not in o]; ch = [p for p in o if p in n and o[p] != n[p]]
    top = lambda ps: [p for p in ps if not any(p.startswith(q + '.') for q in ps)]
    if rem or add or ch: print(f"{k} ({c['n']}): +{len(add)} -{len(rem)} ~{len(ch)}\n   - {top(rem)[:14]}\n   ~ {[(p,o[p],n[p]) for p in top(ch)][:8]}\n   + {top(add)[:14]}")
    else: print(f"{k} ({c['n']}): same")
