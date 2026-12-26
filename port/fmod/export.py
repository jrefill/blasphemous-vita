"""Writes the port's FMOD data: <out>/events.json (fmod_rules) and <out>/keys.txt, the programmer-sound keys of the
banks without events (VoiceOver_*: "<bank file>\t<subsound>\t<key>" per line). Usage: export.py <StreamingAssets> <out>"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fmod_rules as fr

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
data, notes, project = fr.export_events(src, verify_counts=False)
import json
(out/'events.json').write_text(json.dumps(data, separators=(",", ":"), sort_keys=True), encoding='utf-8', newline='\n')
lines = []
for b in project.banks:
    if b.events: continue
    for i, s in enumerate(b.subsounds):
        if s.name: lines.append(f"{b.name}.bank\t{i}\t{s.name}\t{s.samples}\t{s.rate}")
(out/'keys.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
print(f"{len(data['events'])} events, {len(data['clips'])} clips, {len(lines)} keys -> {out}")
