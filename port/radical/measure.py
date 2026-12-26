"""Lists every method dn2cpp can't translate, in one run (its --measure mode), after build.py's link stage."""
import json, os, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; R = HERE.parents[1]
A = R/'work/radical/recovered/x64-release-dn2cpp'; out = R/'work/measure'; out.mkdir(exist_ok=True)
names = [a['name'] for a in json.loads((HERE/'pack.json').read_text())['assemblies']]
root = A/'linked'/f'{names[0]}.dll'
cmd = [R/'.tooling/dotnet11/dotnet.exe', '--fx-version', '11.0.1', R/'references/radical/tools/dn2cpp-radical/bin/Release/net11.0/dn2cpp.dll', root, '-o', out, '--auto-ref', '--no-ildiet', '--measure']
for f in sorted((A/'linked').glob('*.dll')):
    if f != root: cmd += ['-r', f]
for n in names: cmd += ['--root-assembly', n]
cmd += ['--persistent-calls', A/'persistent-calls.tsv', '--engine-classes', A/'engine-classes.txt', *sys.argv[1:]]
env = dict(os.environ, DOTNET_PROCESSOR_COUNT='2', DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_gcServer='0')
with open(out/'measure.txt', 'w') as f: rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, creationflags=0x4000).returncode
print('exit', rc, 'lines', len((out/'measure.txt').read_text(errors='replace').splitlines()))
