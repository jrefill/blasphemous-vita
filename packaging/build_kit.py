"""Makes vita_patcher/kit.zip: all the patcher carries. The engine's source, the port's scripts and the .NET tools, compiled
here from source. Nothing of the game, Unity or VitaSDK is in it; check() makes sure. Needs .tooling's .NET SDKs."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; T = ROOT/'.tooling'; RAD = ROOT/'references/radical'; DN = RAD/'work/dn2cpp'
EXE = '.exe' if os.name == 'nt' else ''
OUT = ROOT/'vita_patcher/kit.zip'
SOURCE = {'.c', '.cc', '.cpp', '.cxx', '.h', '.hh', '.hpp', '.inc', '.inl', '.def', '.cmake', '.in', '.s', '.S', '.py', '.json', '.cg', '.txt', '.png', '.xml', '.patch', '.ld', ''}
PORT = ['patch.py', 'engine.py', 'llvm.py', 'split.py', 'player.py', 'stage_vita.py', 'livearea.py', 'texpack.py', 'trophies.py', 'video.py', 'game-build.json', 'unity-files.json', 'code/retarget.json',
        'radical/pack.json', 'radical/split*', 'convert/*.py', 'convert/defaults.json', 'fmod/export.py', 'fmod/fmod_bank.py', 'fmod/fmod_rules.py', 'fmod/chunkbodies.py', 'shaders/*.py', 'radical/vita-include/**/*', 'radical/vita-lld.ld', 'radical/abi.cpp']
RADICAL = ['CMakeLists.txt', 'LICENSE', 'THIRD_PARTY_NOTICES', 'hosts/common/**/*', 'hosts/vita/**/*', 'runtime/**/*', 'tools/vita/relpack/relpack.py', 'tools/build_times.cmake',
           'tools/texture-subst/*.py', 'tools/web-builder/livearea.py', 'tools/web-builder/trp.py', 'tools/typetrees/gen_schema.py',
           'tools/recovered/engine_classes.py', 'tools/recovered/persistent_calls.py']
DN2CPP = ['LICENSE', 'runtime/core/**/*', 'third_party/bdwgc-upstream/**/*', 'third_party/zlib/**/*']
ENGINE = 'Engine Edit IL Support Expr KnownBits Patterns'.split()
DRIVER = 'RecoveredRepairs StructBits Typing Delegates ArrayStores Gate AssemblyRefs PlatformStubs Bind NoRules'.split()
# What must never be in it: the game's assemblies and data, Unity's libraries, Sony's modules, and this PC's paths.
BANNED = re.compile(r'(Assembly-CSharp|UnityEngine|PlayMaker|Rewired|Sirenix|DOTween|TextMeshPro|UnityPlayer|FMODUnity).*\.dll$|\.(assets|unity3d|bank|resource|suprx|skprx|pkg|dxbc|gxp|cg\.txt|pdb|exe)$|(^|/)level\d+$|cg-programs|shader-cache|typetrees/.*\.bin', re.I)


def run(cmd):
    env = os.environ | {'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1', 'DOTNET_GENERATE_ASPNET_CERTIFICATE': 'false', 'DOTNET_CLI_HOME': str(T/'cache/dotnet-home'),
                        'NUGET_PACKAGES': str(T/'cache/nuget'), 'RestoreSources': str(T/'kit/nuget-local')}
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors='replace', env=env)
    if p.returncode: sys.exit(f'{Path(str(cmd[0])).name} {cmd[1]} failed:\n{(p.stdout + p.stderr)[-3000:]}')


def csc(sdk, out, refs, sources, *options):
    host = T/sdk/f'dotnet{EXE}'; compiler = sorted((T/sdk/'sdk').glob('*/Roslyn/bincore/csc.dll'))[-1]
    run([host, compiler, '-nologo', '-noconfig', '-nostdlib+', '-deterministic', '-optimize+', '-debug-', f'-pathmap:{ROOT}=/src', f'-out:{out}', *options, *(f'-r:{r}' for r in refs), *sources])


def compile_tools(tmp):
    """bin/: the rewriter, the stand-ins the game's code is pointed at, Radical's repair passes and dn2cpp."""
    out = tmp/'bin'; cecil = T/'kit/mono.cecil-0.11.6/Mono.Cecil.dll'; new = sorted((T/'dotnet11/packs/Microsoft.NETCore.App.Ref').glob('*/ref/net11.0'))[-1]
    config = lambda f: f.write_text(json.dumps({'runtimeOptions': {'tfm': 'net11.0', 'framework': {'name': 'Microsoft.NETCore.App', 'version': '11.0.0'}}}))
    for d in ('upgrade', 'repairs', 'dn2cpp'): (out/d).mkdir(parents=True)
    strip = ['-p:DebugType=none', '-p:DebugSymbols=false', f'-p:PathMap={ROOT}=/src', '-p:UseAppHost=false', '-p:Deterministic=true', '-nodeReuse:false', '-p:UseSharedCompilation=false']
    csc('dotnet11', out/'upgrade/MrbUpgrade.dll', [cecil, *new.glob('*.dll')], sorted((ROOT/'port/code').glob('*.cs')), '-langversion:latest', '-nowarn:CS1701,CS1702', '-r:' + str(cecil)); config(out/'upgrade/MrbUpgrade.runtimeconfig.json')
    q = RAD/'tools/recovered'
    csc('dotnet11', out/'repairs/RecoveredRepairs.dll', [cecil, *new.glob('*.dll')], [q/f'engine/{n}.cs' for n in ENGINE] + [q/f'repairs/{n}.cs' for n in DRIVER], '-langversion:5', '-nowarn:1701,1702'); config(out/'repairs/RecoveredRepairs.runtimeconfig.json')
    for d in ('upgrade', 'repairs'): shutil.copyfile(cecil, out/d/'Mono.Cecil.dll')
    rt = ROOT/'work/unity-runtime'
    csc('dotnet', out/'BlasCompat.dll', [*sorted((rt/'netstandard').glob('*.dll')), *sorted((rt/'Managed').glob('UnityEngine*.dll'))], sorted((ROOT/'port/compat').glob('*.cs')), '-target:library', '-unsafe+', '-nowarn:0436,1701,1702,0108,0618')
    run([T/'dotnet11'/f'dotnet{EXE}', 'build', RAD/'tools/dn2cpp-radical/RadicalDn2Cpp.csproj', '-c', 'Release', f'-p:Dn2CppRoot={DN}', '--artifacts-path', tmp/'artifacts', *strip])
    built = next(p.parent for p in (tmp/'artifacts/bin').rglob('dn2cpp.runtimeconfig.json'))
    for n in ('dn2cpp.dll', 'dn2cpp.runtimeconfig.json', 'Dn2Cpp.Transpiler.dll', 'Dn2Cpp.Runtime.dll'): shutil.copyfile(built/n, out/'dn2cpp'/n)


def files():
    """{path in the kit: file}"""
    out = {}
    def add(base, patterns, to):
        for pattern in patterns:
            found = [p for p in base.glob(pattern) if p.is_file() and p.suffix in SOURCE and '__pycache__' not in p.parts and not any(x in ('tests', 'test', '.git') for x in p.relative_to(base).parts[:-1])]
            if not found: sys.exit(f'{base}: nothing matches {pattern}')
            for p in found: out[f'{to}{p.relative_to(base).as_posix()}'] = p
    add(ROOT/'port', PORT, 'port/'); add(RAD, RADICAL, 'references/radical/'); add(DN, DN2CPP, 'references/radical/work/dn2cpp/')
    for d in sorted((T/'cache/fetch').iterdir()):
        name = d.name.rsplit('-', 1)[0]; keep = {'stb': ['*.h', 'LICENSE'], 'wuffs': ['release/c/*.c', 'LICENSE*'], 'bcdec': ['*.h', 'LICENSE'], 'lz4': ['lib/*', 'LICENSE'], 'xxhash': ['*.c', '*.h', 'LICENSE']}.get(name, ['**/*'])
        add(d, keep, f'fetch/{name}/')
    tpk = sorted((T/'venv/Lib/site-packages').glob('tpk_ar'))[0]
    for p in tpk.rglob('*.py'): out[f'pylib/tpk_ar/{p.relative_to(tpk).as_posix()}'] = p
    return out


def engine(kit, digest):
    """engine/: the engine compiled for the Vita, so that the player's PC compiles only the game's code (port/engine.py puts it
    into the build). Made from the kit's own files, with an empty game, and kept in .tooling/cache/engine until they change."""
    sys.path.insert(0, str(ROOT/'port')); import engine as ready
    sdk = T/'vitasdk'; py = T/'venv/Lib/site-packages' if os.name == 'nt' else next((T/'venv/lib').glob('python*/site-packages'))
    cmake, ninja = next(py.glob(f'cmake/data/bin/cmake{EXE}')), next(py.glob(f'ninja/data/bin/ninja{EXE}'), None) or T/f'venv/Scripts/ninja{EXE}'
    key = hashlib.sha256(json.dumps([ready.FORMAT, ready.sources(digest), ready.compiler(sdk), hashlib.sha256((ROOT/'port/engine.py').read_bytes()).hexdigest()]).encode()).hexdigest()[:16]
    cache = T/'cache/engine'; out = cache/key
    if not (out/'engine.json').is_file():
        tree = cache/'tree'; shutil.rmtree(tree, ignore_errors=True)
        for n, f in kit.items():
            if n in digest: (tree/n).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(f, tree/n)
        build, game = tree/'work/build', tree/'work/build/game'; (game/'cpp').mkdir(parents=True)
        (game/'cpp/generated.cpp').write_text('int nothing;\n'); (game/'radical-game.txt').write_text('title_id BLSR00001\ntitle Blasphemous\ndata app0:/data\n')
        inc = (tree/'port/radical/vita-include').as_posix()
        env = {k: v for k, v in os.environ.items() if not k.startswith(('CMAKE', 'RADICAL_')) and k not in ('CC', 'CXX', 'CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS')}
        env |= {'VITASDK': sdk.as_posix(), 'PATH': os.pathsep.join([str(sdk/'bin'), os.environ['PATH']]), 'CPLUS_INCLUDE_PATH': inc, 'C_INCLUDE_PATH': inc, 'RADICAL_CCACHE': 'off', 'RADICAL_LOCAL_CONFIG': str(tree/'no-local-config.json')}
        def tool(*cmd):
            p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors='replace', env=env)
            if p.returncode: sys.exit(f'{Path(str(cmd[0])).name} failed while compiling the engine:\n{(p.stdout + p.stderr)[-3000:]}')
        # No path of this PC may stay in the files: neither in __FILE__ nor in the debug information, which the VPK has no use for.
        plain = ' '.join(f'-ffile-prefix-map={a.as_posix()}={b}' for a, b in ((tree, '.'), (sdk, 'vitasdk')))
        tool(cmake, '-S', tree/'references/radical', '-B', build, '-G', 'Ninja', *ready.definitions(tree/'references/radical', tree/'fetch', sdk, game, ninja, Path(sys.executable)), f'-DCMAKE_C_FLAGS={plain}', f'-DCMAKE_CXX_FLAGS={plain}')
        _, need, options = ready.plan(build/'build.ninja', {build: '@build', sdk: '@sdk', tree: '@'})
        tool(ninja, '-C', build, f'-j{os.environ.get("KIT_JOBS", "4")}', *need)
        part = cache/f'{key}.part'; shutil.rmtree(part, ignore_errors=True)
        for n in need:
            (part/n).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(build/n, part/n)
            tool(sdk/f'bin/arm-vita-eabi-objcopy{EXE}', '--strip-debug', '--enable-deterministic-archives', part/n)
        made = {'format': ready.FORMAT, 'sources': ready.sources(digest), 'compiler': ready.compiler(sdk), 'options': options,
                'files': {n: hashlib.sha256((part/n).read_bytes()).hexdigest() for n in need}}
        (part/'engine.json').write_text(json.dumps(made, indent=0), newline='\n'); shutil.rmtree(out, ignore_errors=True); os.replace(part, out); shutil.rmtree(tree)
    return {f'engine/{p.relative_to(out).as_posix()}': p for p in out.rglob('*') if p.is_file()}


def licenses():
    text = ['Blasphemous for PS Vita: licences of the software in the patcher and in the packages it makes', '', 'Nothing of the game, of Unity or of Sony comes with the patcher.', '']
    tpk = sorted((T/'venv/Lib/site-packages').glob('tpk_ar-*.dist-info'))[0]
    parts = [('Radical', RAD/'LICENSE'), ("mrb-radical (the converter's basis)", ROOT/'port/code/LICENSE.mrb-radical'), ('rubinite-radical (the FMOD runtime\'s basis)', ROOT/'references/rubinite-radical/LICENSE'),
             ('dn2cpp', DN/'LICENSE'), ('bdwgc', DN/'third_party/bdwgc-upstream/LICENSE'), ('zlib', DN/'third_party/zlib/LICENSE'), ('TLSF', next((T/'cache/fetch').glob('tlsf-*/tlsf.h'))), ('Mono.Cecil', None), ('tpk_ar', next((p for p in tpk.rglob('LICENSE*') if p.is_file()), None)), ("Radical's libraries", RAD/'THIRD_PARTY_NOTICES')]
    for name, f in parts:
        if name == 'TLSF': body = f.read_text('utf-8').split('/*', 1)[1].split('*/', 1)[0].strip()  # its licence is only in its header
        elif name == 'Mono.Cecil':  # the package has no licence file: its copyright lines, over the MIT text
            mit = (RAD/'LICENSE').read_text('utf-8'); body = 'https://github.com/jbevain/cecil\n\nCopyright (c) 2008 - 2015 Jb Evain\nCopyright (c) 2008 - 2011 Novell, Inc.\n\n' + mit[mit.index('Permission is hereby'):].strip()
        else: body = f.read_text('utf-8', 'replace').strip() if f else 'MIT License. See https://pypi.org/project/tpk-ar/'
        text += ['=' * 78, name, '=' * 78, body, '']
    return '\n'.join(text)


def check(path):
    """No game, Unity or Sony files, and nothing that names this PC or its user."""
    home = Path.home(); marks = {str(home).encode(), home.as_posix().encode(), str(home).replace('\\', '\\\\').encode(), home.name.encode(), str(home).encode('utf-16-le'), home.name.encode('utf-16-le')}; bad = []
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            if BANNED.search(i.filename): bad.append(f'{i.filename}: does not belong in the kit'); continue
            data = z.read(i)
            if any(m in data for m in marks): bad.append(f'{i.filename}: names this PC or its user')
    if bad: path.unlink(); sys.exit('The kit was not made:\n  ' + '\n  '.join(bad[:20]))


def main():
    with tempfile.TemporaryDirectory(prefix='blaskit-') as d:
        tmp = Path(d); compile_tools(tmp); all_ = files() | {p.relative_to(tmp).as_posix(): p for p in (tmp/'bin').rglob('*') if p.is_file()}
        extra = {'licenses.txt': licenses().encode('utf-8')}
        hashes = lambda fs: {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in sorted(fs.items())}
        digest = hashes(all_); made = engine(all_, digest); all_ |= made; digest = dict(sorted((digest | hashes(made)).items()))
        extra['kit.json'] = json.dumps({'files': digest}, indent=0).encode()
        with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for n, p in sorted(all_.items()): z.writestr(zipfile.ZipInfo(n, (2024, 1, 1, 0, 0, 0)), p.read_bytes(), zipfile.ZIP_DEFLATED)
            for n, b in extra.items(): z.writestr(zipfile.ZipInfo(n, (2024, 1, 1, 0, 0, 0)), b, zipfile.ZIP_DEFLATED)
    check(OUT); print(f'{OUT}: {len(all_)} files, {OUT.stat().st_size / 1e6:.1f} MB')


if __name__ == '__main__': main()
