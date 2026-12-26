"""Compile the compat library and rewrite the game's assemblies for Unity 6000.3's API. Usage: code_stage.py <Managed>"""
import os, subprocess, sys
from pathlib import Path
R = Path(__file__).resolve().parents[1]; OUT = R/'work/code/managed'; RT = R/'work/unity-runtime'; DN = R/'.tooling/dotnet/dotnet.exe'
OUT.mkdir(parents=True, exist_ok=True)
csc = sorted((R/'.tooling/dotnet/sdk').glob('*/Roslyn/bincore/csc.dll'))[-1]
refs = sorted((RT/'netstandard').glob('*.dll')) + sorted((RT/'Managed').glob('UnityEngine*.dll'))
rsp = R/'work/code/compat.rsp'
rsp.write_text('\n'.join(['-nologo','-noconfig','-nostdlib+','-target:library','-deterministic','-optimize+','-unsafe+','-nowarn:0436,1701,1702,0108,0618', f'-out:"{OUT/"BlasCompat.dll"}"'] + [f'-r:"{r}"' for r in refs] + [f'"{s}"' for s in sorted((R/'port/compat').glob('*.cs'))]))
r = subprocess.run([DN, csc, f'@{rsp}'], capture_output=True, text=True)
print(r.stdout[-3000:], end='')
if r.returncode: sys.exit(1)
r = subprocess.run([DN, R/'work/code/tool/MrbUpgrade.dll', 'rewrite', '--game', sys.argv[1], '--out', OUT, '--table', R/'port/code/retarget.json', '--compat', OUT/'BlasCompat.dll', '--search', RT/'Managed', '--search', RT/'netstandard'], capture_output=True, text=True)
(R/'work/code/rewrite.log').write_text(r.stdout + r.stderr, encoding='utf-8')
print((r.stdout + r.stderr)[:int(os.environ.get('MAXOUT', 14000))]); sys.exit(r.returncode)
