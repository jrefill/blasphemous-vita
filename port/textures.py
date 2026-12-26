"""Lists every texture of the converted game. Usage: textures.py <Blasphemous_Data> > textures.tsv (only object headers are read)"""
import mmap, runpy, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent/'convert')); sys.path.insert(0, str(Path(__file__).resolve().parent/'shaders'))
import layouts, struct, values
src = (Path(__file__).resolve().parent/'shaders/extract.py').read_text().split('class Reader')[0]; exec(compile(src.replace('Path(__file__).resolve().parents[1]', f'Path(r"{Path(__file__).resolve().parent}")'), 'x', 'exec'))
root = Path(sys.argv[1]); node = layouts.node(28, V); print('file\tid\tname\twidth\theight\tformat\tmips\tinline\tstream\tfilter\twrap\treadable')
for p in sorted(root.iterdir()):
    if not p.is_file() or p.stat().st_size < 64 or p.suffix not in ('', '.assets'): continue
    with open(p, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        for pid, raw in objects(m, 28):
            t = values.read(node, raw); s = t['m_StreamData']; g = t['m_TextureSettings']
            print(p.name, pid, t['m_Name'], t['m_Width'], t['m_Height'], t['m_TextureFormat'], t['m_MipCount'], len(t['image data']), s['size'], g['m_FilterMode'], g['m_WrapU'], int(t['m_IsReadable']), sep='\t')
