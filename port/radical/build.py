"""Builds the retargeted assemblies in work/player into a GameAssembly.dll with Radical's direct-Mono pipeline and dn2cpp.
Usage: build.py [Radical build.py options and stages]. Pack identity and build.py's flow follow mrb-radical (MIT)."""
import hashlib, json, os, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; R = HERE.parents[1]; T = R/'.tooling'; W = R/'work/radical'
game = R/'work/player'
pack = json.loads((HERE/'pack.json').read_text())
md = pack['game']['managed_dir']
files = {f'{md}/{f.name}': hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted((game/md).glob('*.dll'))}
pack['game'] |= {'install': str(game), 'builds': [{'name': 'player ' + hashlib.sha256(json.dumps(files).encode()).hexdigest()[:12], 'files': files}]}
fix = lambda v: str(HERE/v)
if 'pass_sources' in pack: pack['pass_sources'] = [fix(v) for v in pack['pass_sources']]
for a in pack['assemblies']:
    if 'replacement' in a: a['replacement']['sources'] = [fix(v) for v in a['replacement']['sources']]
(W/'pack').mkdir(parents=True, exist_ok=True); (W/'pack/game-pack.json').write_text(json.dumps(pack, indent=1))
env = dict(os.environ, BLAS_CECIL=str(T/'kit/mono.cecil-0.11.6-net40/Mono.Cecil.dll'), VITA_PORT_KIT_HOME=str(T/'kit'),
           RADICAL_CCACHE=str(T/'cache/ccache'), RADICAL_FETCH_CACHE=str(T/'cache/fetch'), RADICAL_BUILD_TIMES='off', RADICAL_KEEP_APP_REFLECTION='1', RADICAL_KEEP_REFLECTION_TYPES='UnityEngine.Object,UnityEngine.Component,UnityEngine.Behaviour,UnityEngine.MonoBehaviour,UnityEngine.Renderer,UnityEngine.SpriteRenderer,UnityEngine.GameObject,UnityEngine.Transform,UnityEngine.RectTransform,UnityEngine.TextMesh,UnityEngine.Animator,UnityEngine.Collider2D,UnityEngine.BoxCollider2D,UnityEngine.PolygonCollider2D,UnityEngine.Collider,UnityEngine.BoxCollider,UnityEngine.Sprite,UnityEngine.Rigidbody2D,UnityEngine.Color,UnityEngine.Vector2,UnityEngine.Vector3,UnityEngine.Rect,UnityEngine.Bounds', RADICAL_BUILD_JOBS=os.environ.get('RADICAL_BUILD_JOBS', '2'), RADICAL_DOTNET=str(T/'dotnet11/dotnet.exe'),
           DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_NOLOGO='1', DOTNET_GENERATE_ASPNET_CERTIFICATE='false', DOTNET_CLI_HOME=str(T/'cache/dotnet-home'), NUGET_PACKAGES=str(T/'cache/nuget'), RestoreSources=str(T/'kit/nuget-local'),
           PATH=os.pathsep.join([str(T/'gcc/mingw64/bin'), str(T/'venv/Scripts'), str(T/'dotnet11'), os.environ['PATH']]))
sys.exit(subprocess.run([sys.executable, '-I', str(R/'references/radical/tools/recovered/build.py'), '--pack', str(W/'pack'),
                         '--work', str(W), '--backend', 'dn2cpp', *sys.argv[1:]], env=env, creationflags=0x4000).returncode)
