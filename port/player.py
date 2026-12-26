"""Everything of the Unity 6 player except the converted data files (convert/stage.py writes those): Managed, the JSON
side files, app.info and copies of the game's raw resources. Usage: player.py <Blasphemous_Data> <out Blasphemous_Data>"""
import json, os, shutil, subprocess, sys
from pathlib import Path
R = Path(__file__).resolve().parents[1]; RT = R/'work/unity-runtime'; CODE = R/'work/code/managed'
DN, TOOL = R/'.tooling/dotnet'/('dotnet.exe' if os.name == 'nt' else 'dotnet'), R/'work/code/tool/MrbUpgrade.dll'
src, out = Path(sys.argv[1]), Path(sys.argv[2])
def tool(cmd, *a):
    p = subprocess.run([DN, TOOL, cmd, '--search', CODE, '--search', RT/'Managed', '--search', RT/'netstandard', *a], capture_output=True, text=True)
    if p.returncode: sys.exit(f'{cmd}: {p.stdout[-2000:]}{p.stderr[-2000:]}')
    return p.stdout
roots = sorted(CODE.glob('*.dll'))
files = {Path(p).name: Path(p) for p in tool('closure', '--framework', RT/'netstandard', *roots).split('\n') if p.strip()}
for n in ('mscorlib.dll', 'System.dll', 'System.Core.dll', 'netstandard.dll'): files.setdefault(n, RT/'netstandard'/n)
m = out/'Managed'; m.mkdir(parents=True, exist_ok=True)
for f in m.glob('*.dll'):
    if f.name not in files: f.unlink()
for n, f in files.items():
    if not (m/n).is_file() or (m/n).read_bytes() != f.read_bytes(): shutil.copyfile(f, m/n)
(out/'RuntimeInitializeOnLoads.json').write_text(tool('rtinit', *roots).strip())
names = sorted(files, key=lambda n: (not n.startswith('UnityEngine'), n))
engine = ('UnityEngine', 'System', 'mscorlib', 'Mono.', 'netstandard')
(out/'ScriptingAssemblies.json').write_text(json.dumps({'names': names, 'types': [16 if n.startswith(engine) else 1 for n in names]}))
shutil.copyfile(src/'app.info', out/'app.info')
# The videos as port/video.py made them (convert/migrate.py points the VideoClips there) stand in for the originals.
clips = R/'work/video/clips.json'
videos = {c['original'][0] for c in json.loads(clips.read_text()).values()} if clips.is_file() else set()
for f in src.glob('*.resource'):
    if f.name in videos: (out/f.name).unlink(missing_ok=True); continue
    if not (out/f.name).is_file() or (out/f.name).stat().st_size != f.stat().st_size: shutil.copyfile(f, out/f.name)
(out/'videos.resource').unlink(missing_ok=True)
for name, c in (json.loads(clips.read_text()) if clips.is_file() else {}).items():
    shutil.copyfile(clips.parent/'clips'/f'{name}.mp4', out/c['source'])
shutil.copytree(src/'StreamingAssets', out/'StreamingAssets', dirs_exist_ok=True)  # port/convert/stage.py writes Resources
# FMOD Studio's banks as the port's FMOD runtime reads them (port/compat/Fmod*.cs): events.json and the voice-over keys.
fmod = out/'StreamingAssets'/'FmodData'; banks = sorted((src/'StreamingAssets').glob('*.bank'))
if not (fmod/'keys.txt').is_file() or (fmod/'keys.txt').stat().st_mtime < max(f.stat().st_mtime for f in banks + sorted((R/'port/fmod').glob('*.py'))):
    p = subprocess.run([sys.executable, '-I', R/'port/fmod/export.py', src/'StreamingAssets', fmod], capture_output=True, text=True)
    if p.returncode: sys.exit(f'fmod export: {p.stdout[-2000:]}{p.stderr[-2000:]}')
print(len(files), 'assemblies', (out/'app.info').read_text().split('\n'))
