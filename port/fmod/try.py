import sys, traceback; sys.path.insert(0, '.'); import fmod_bank as fb; from pathlib import Path
D = Path(r'C:/Program Files (x86)/Steam/steamapps/common/Blasphemous/Blasphemous_Data/StreamingAssets')
for f in sorted(D.glob('*.bank')):
    try:
        b = fb.read_bank(f); print(f.name, 'ok', len(b.events), 'events', len(b.instruments), 'inst', len(b.waveforms), 'wav', len(b.timelines), 'tl', b.unknown)
    except Exception as e:
        t = traceback.extract_tb(e.__traceback__)[-4:]; print(f.name, type(e).__name__, str(e)[:120], [(x.lineno, x.line) for x in t])
