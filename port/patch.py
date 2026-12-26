"""Blasphemous on the player's PC -> an installable PS Vita package. The patcher (vita_patcher/) unpacks its kit and the
tools it downloaded into a work folder and runs this there; nothing in the kit comes from the game.

Usage: patch.py --game <Blasphemous folder> [--out <file.vpk>] [--data-folder <folder>] --ffmpeg <ffmpeg> [--jobs N] [--until <step>] [--untested-version]
--out alone: one VPK with everything. With --data-folder too: a VPK with the engine, and the game's code and data in the folder.
--data-folder alone: only that folder, for a VPK of the second kind that is installed already.

Every finished step leaves a stamp in work/done, so a run that was stopped goes on where it was. Lines for the window:
"@step <number> <of> <title>" and "@progress <done> <total>"; everything else is the log."""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, sys, time, zipfile, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine, llvm, split

R = Path(__file__).resolve().parents[1]; T, W, RAD = R/'.tooling', R/'work', R/'references/radical'
EXE = '.exe' if os.name == 'nt' else ''
DOTNET = T/'dotnet'/f'dotnet{EXE}'
PLAYER, CODE, RT, DATA = W/'player/Blasphemous_Data', W/'code/managed', W/'unity-runtime', W/'vita-data/Blasphemous_Data'
REPAIR, TOOL, DN2CPP = R/'bin/repairs/RecoveredRepairs.dll', W/'code/tool/MrbUpgrade.dll', R/'bin/dn2cpp/dn2cpp.dll'
BUILD = W/'build'  # the generated C++ lives inside it: CMake then names objects by short relative paths
GAME_CODE = BUILD/'game'
TITLE_ID = 'BLSR00001'
APP_DATA = 'data'  # the game's data inside the package
CARD_DATA = 'ux0:data/blasphemous_vita'  # where it goes instead with --data-folder (the player copies the folder there)
MODULE = 'game.suprx'  # the game's code in that folder (port/split.py)
DISK = {'convert': 8, 'code': 3, 'compile': 4, 'package': 2}  # GiB a step needs free
# The build this port's tables were made for (hashes only): Steam build 20206233.
KNOWN = json.loads((R/'port/game-build.json').read_text()) if (R/'port/game-build.json').is_file() else {}
KEEP_REFLECTION = ('Object,Component,Behaviour,MonoBehaviour,Renderer,SpriteRenderer,GameObject,Transform,RectTransform,TextMesh,Animator,Collider2D,'
                   'BoxCollider2D,PolygonCollider2D,Collider,BoxCollider,Sprite,Rigidbody2D,Color,Vector2,Vector3,Rect,Bounds')
# radical-game.txt beyond the title and the places of things: as port/vita.sh explains each.
SETTINGS = ['env RADICAL_VITA_PAD=ds4', 'env RUBINITE_FMOD_GAIN=1',
            'env RADICAL_VIDEO_RESERVE=960x544x1', 'env RADICAL_VITA_PAD_SLOT=2']


class Failed(Exception): pass


def settings(card):
    """radical-game.txt: the title, and where the game's data, shaders and type data are: in the package or on the memory card."""
    data, rest = (CARD_DATA, CARD_DATA + '/') if card else (f'app0:/{APP_DATA}', 'app0:')
    return '\n'.join([f'title_id {TITLE_ID}', 'title Blasphemous', f'data {data}', 'platform WindowsPlayer', f'cg_programs {rest}cg/cg-programs.txt', f'schemas {rest}typetrees', *SETTINGS]) + '\n'


def say(*a): print(*a, flush=True)
def progress(done, total): say(f'@progress {done} {total}')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while b := f.read(1 << 22): h.update(b)
    return h.hexdigest()


def environment():
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'DOTNET_', 'CMAKE', 'RADICAL_')) and k not in ('CC', 'CXX', 'CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS')}
    return env | {'PYTHONUTF8': '1', 'DOTNET_ROOT': str(T/'dotnet'), 'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1', 'DOTNET_SYSTEM_GLOBALIZATION_INVARIANT': '1',
                  'DOTNET_MULTILEVEL_LOOKUP': '0', 'RADICAL_LOCAL_CONFIG': str(W/'no-local-config.json'), 'RADICAL_CCACHE': 'off'}


def run(cmd, log, env=None, cwd=None, watch=None):
    """Runs a program with its output in work/logs/<log>.txt; Failed with the end of it if it fails."""
    (W/'logs').mkdir(parents=True, exist_ok=True); path = W/'logs'/f'{log}.txt'; tail = []
    with open(path, 'w', encoding='utf-8', errors='replace') as f:
        p = subprocess.Popen([str(c) for c in cmd], env=env or environment(), cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for line in p.stdout:
            f.write(line); tail = (tail + [line.rstrip()])[-15:]
            if watch: watch(line)
    if p.wait():
        raise Failed(f'{log}: {Path(cmd[0]).name} ended with code {p.returncode}. Full log: {path}\n' + '\n'.join(x[:300] for x in tail))
    return path


def script(name, *a, log=None, watch=None, env=None):
    return run([sys.executable, '-I', '-X', 'utf8', R/name, *a], log or Path(name).stem, watch=watch, env=environment() | (env or {}))


def tool(dll, *a, log):
    return run([DOTNET, dll, *a], log).read_text('utf-8')


# ---- steps ----------------------------------------------------------------------------------------------------------

def cpio(stream):
    """(name, mode, data) of a cpio archive, the old portable format and the new one."""
    def take(n):
        b = b''
        while len(b) < n:
            c = stream.read(n - len(b))
            if not c: raise Failed("Unity's package ends early")
            b += c
        return b
    while True:
        magic = take(6)
        if magic == b'070707':
            h = take(70); mode, names, size, pad = int(h[12:18], 8), int(h[53:59], 8), int(h[59:70], 8), 1
        elif magic in (b'070701', b'070702'):
            h = take(104); f = [int(h[i:i + 8], 16) for i in range(0, 104, 8)]; mode, size, names, pad = f[1], f[6], f[11], 4
        else: raise Failed("Unity's package holds an archive this tool doesn't know")
        name = take(names)[:-1].decode('utf-8', 'replace')
        if pad == 4: take(-(110 + names) % 4)
        if name == 'TRAILER!!!': return
        yield name, mode, take(size)
        if pad == 4: take(-size % 4)


class Section:
    """Part of a file, read as a file of its own."""
    def __init__(self, f, at, size): self.f, self.left = f, size; f.seek(at)
    def read(self, n=-1): b = self.f.read(self.left if n < 0 else min(n, self.left)); self.left -= len(b); return b


def unity(a):
    """Unity 6's class libraries, out of its own player package, and .NET Standard's; both checked file by file."""
    import gzip, io
    import xml.etree.ElementTree as ET
    want = json.loads((R/'port/unity-files.json').read_text()); pkg = R/'downloads'/want['package']
    managed = {h: n for n, h in want['files'].items() if n.startswith('Managed/')}; wanted = {n.split('/')[-1] for n in managed.values()}
    if RT.exists(): shutil.rmtree(RT)
    for d in ('Managed', 'netstandard'): (RT/d).mkdir(parents=True)
    with open(pkg, 'rb') as f:
        magic, head, _, packed, _, _ = struct.unpack('>4sHHQQI', f.read(28))
        if magic != b'xar!': raise Failed(f"{pkg.name} is not Unity's package")
        f.seek(head); toc = ET.fromstring(zlib.decompress(f.read(packed))); heap = head + packed
        part = next(x for x in toc.iter('file') if x.findtext('name') == 'Payload').find('data')
        data = Section(f, heap + int(part.findtext('offset')), int(part.findtext('length')))
        with gzip.GzipFile(fileobj=io.BufferedReader(Raw(data), 1 << 20)) as g:
            for name, _, blob in cpio(g):
                if name.rsplit('/', 1)[-1] not in wanted: continue
                to = managed.pop(hashlib.sha256(blob).hexdigest(), None)
                if to: (RT/to).write_bytes(blob); progress(len(wanted) - len(managed), len(wanted))
                if not managed: break
    if managed: raise Failed(f"Unity's package lacks {len(managed)} files, such as {next(iter(managed.values()))}")
    with zipfile.ZipFile(R/'downloads'/want['netstandard_package']) as z:
        for n, h in want['files'].items():
            if not n.startswith('netstandard/'): continue
            b = z.read(f"{want['netstandard_folder']}/{n.split('/')[-1]}")
            if hashlib.sha256(b).hexdigest() != h: raise Failed(f'{n} is not the expected file')
            (RT/n).write_bytes(b)


def Raw(section):
    import io
    class Plain(io.RawIOBase):
        def readable(self): return True
        def readinto(self, b): d = section.read(len(b)); b[:len(d)] = d; return len(d)
    return Plain()


def typetrees(a):
    script('references/radical/tools/typetrees/gen_schema.py', '6000.3.23f1', '--out', W/'typetrees', log='typetrees')


def rewrite(a):
    """The game's own assemblies, pointed at Unity 6's API and at the port's stand-ins (BlasCompat)."""
    if CODE.exists(): shutil.rmtree(CODE)
    CODE.mkdir(parents=True)
    if TOOL.parent.exists(): shutil.rmtree(TOOL.parent)
    shutil.copytree(R/'bin/upgrade', TOOL.parent); shutil.copyfile(R/'bin/BlasCompat.dll', CODE/'BlasCompat.dll')
    search = ['--search', RT/'Managed', '--search', RT/'netstandard']; game = a.data/'Managed'
    tool(TOOL, 'rewrite', '--game', game, '--out', CODE, '--table', R/'port/code/retarget.json', '--compat', CODE/'BlasCompat.dll', *search, log='rewrite')
    names = [n for n in json.loads((R/'port/code/retarget.json').read_text('utf-8'))['inputs'] if n not in ('Rewired_Windows_Lib', 'Sirenix.OdinInspector.Attributes')]
    (W/'layouts-old.json').write_text(tool(TOOL, 'layouts', '--unity', '5.3', '--search', game, *(game/f'{n}.dll' for n in names), log='layouts-old'), 'utf-8')
    (W/'layouts-new.json').write_text(tool(TOOL, 'layouts', '--unity', '6000', '--search', CODE, *search, *(CODE/f'{n}.dll' for n in names), log='layouts-new'), 'utf-8')


def convert(a):
    """The levels, pictures, animations and settings as Unity 6 stores them, with the cutscenes made for the Vita."""
    def watch(line):
        m = re.match(r'(?:files|videos) (\d+) of (\d+)', line)
        if m: progress(*m.groups())
    if PLAYER.exists(): shutil.rmtree(PLAYER)
    script('port/convert/stage.py', a.data, PLAYER, '--layouts', W, '--video', W/'video', log='convert', watch=watch,
           env={'FFMPEG': str(a.ffmpeg), 'VIDEO_CLIPS': str(W/'video/clips.json')})
    bad = [l for l in (W/'logs/convert.txt').read_text('utf-8').splitlines() if l.startswith('FAIL')]
    if bad: raise Failed('Some of the game data could not be converted:\n' + '\n'.join(bad[:5]))


def player(a):
    script('port/player.py', a.data, PLAYER)


def code(a):
    """C++ from the game's assemblies: Radical's repair passes, what they reach, then dn2cpp."""
    names = [x['name'] for x in json.loads((R/'port/radical/pack.json').read_text())['assemblies']]; base = W/'recovered'
    if base.exists(): shutil.rmtree(base)
    pool, linked = base/'pool', base/'linked'; pool.mkdir(parents=True); linked.mkdir()
    skip = {'mscorlib', 'netstandard', 'System', 'WindowsBase', 'Mono.Security', 'Mono.Posix', 'Mono.Btls.Interface', 'Mono.Simd', 'Mono.WebBrowser'}
    src = base/'in'; shutil.copytree(PLAYER/'Managed', src)
    for f in src.glob('*.dll'):
        if f.stem not in skip and not f.stem.startswith(('System.', 'Microsoft.')): shutil.copyfile(f, pool/f.name)
    for n in names: tool(REPAIR, 'apply', n, src/f'{n}.dll', base/f'{n}.dll', base/'gate.txt', log=f'repair-{n}')
    for n in names: os.replace(base/f'{n}.dll', pool/f'{n}.dll')
    closure = [l.strip() for l in tool(REPAIR, 'closure', pool, *names, log='closure').splitlines() if l.strip()]
    lost = [l[8:] for l in closure if l.startswith('missing ') and l[8:] not in skip and not l[8:].startswith(('System.', 'Microsoft.'))]
    if lost: raise Failed('Assemblies not found: ' + ', '.join(lost))
    for n in closure:
        if (pool/f'{n}.dll').is_file(): shutil.copyfile(pool/f'{n}.dll', linked/f'{n}.dll')
    sys.path.insert(0, str(RAD/'tools/recovered'))
    import engine_classes, persistent_calls
    if persistent_calls.uses_ui_toolkit(PLAYER): raise Failed('The game data uses UI Toolkit, which this port does not expect')
    targets, _ = persistent_calls.scan(PLAYER); persistent_calls.write_tsv(targets, base/'persistent-calls.tsv')
    classes, _ = engine_classes.scan(PLAYER); engine_classes.write_list(classes, base/'engine-classes.txt')
    if GAME_CODE.exists(): shutil.rmtree(GAME_CODE)
    (GAME_CODE/'cpp').mkdir(parents=True); root = linked/f'{names[0]}.dll'
    cmd = [DOTNET, DN2CPP, root, '-o', GAME_CODE/'cpp', '--auto-ref', '--no-ildiet']
    for f in sorted(linked.glob('*.dll')):
        if f.name.lower() != root.name.lower(): cmd += ['-r', f]
    for n in names: cmd += ['--root-assembly', n]
    # The class library is compiled in too, and the port's Vita layer stands in for Windows' side of it: never Linux's.
    cmd += ['-r', next((T/('dotnet' if os.name == 'nt' else 'dotnet-windows')/'shared/Microsoft.NETCore.App').glob('*/System.Private.CoreLib.dll'))]
    cmd += ['--persistent-calls', (base/'persistent-calls.tsv').as_posix(), '--engine-classes', (base/'engine-classes.txt').as_posix()]
    run(cmd, 'dn2cpp', cwd=GAME_CODE, env=environment() | {'RADICAL_KEEP_APP_REFLECTION': '1', 'DOTNET_PROCESSOR_COUNT': str(a.jobs),
        'RADICAL_KEEP_REFLECTION_TYPES': ','.join('UnityEngine.' + n for n in KEEP_REFLECTION.split(','))})
    if not (GAME_CODE/'cpp/generated.cpp').is_file(): raise Failed('dn2cpp wrote no code; see work/logs/dn2cpp.txt')
    say('C++ files: {} put together into {}'.format(*engine.merge(GAME_CODE/'cpp')))


def shaders(a):
    script('port/shaders/extract.py', PLAYER, W/'shaders', log='shaders-extract')
    script('port/shaders/translate.py', W/'shaders', W/'cg', '--no-check', log='shaders-translate')


def art(a):
    script('port/livearea.py', PLAYER, W/'livearea'); script('port/trophies.py', PLAYER, W/'trophies')


def textures(a):
    script('port/texpack.py', 'scan', PLAYER, W/'texscan.json', log='textures-scan'); progress(1, 3)
    if (W/'texpack').exists(): shutil.rmtree(W/'texpack')
    script('port/texpack.py', 'build', PLAYER, W/'texscan.json', W/'texpack', log='textures-pack'); progress(2, 3)
    script('port/stage_vita.py', PLAYER, W/'texpack', DATA); shutil.rmtree(PLAYER)  # 6 GiB nothing needs any more


def compile_(a):
    """The game's C++ (port/llvm.py), and the engine if the kit's own does not fit (port/engine.py)."""
    sdk = T/'vitasdk'; env = environment(); env |= {'VITASDK': sdk.as_posix(), 'PATH': os.pathsep.join([str(sdk/'bin'), env.get('PATH', os.defpath)])}
    inc = (R/'port/radical/vita-include').as_posix(); env |= {'CPLUS_INCLUDE_PATH': inc, 'C_INCLUDE_PATH': inc}
    (GAME_CODE/'radical-game.txt').write_text(settings(False), newline='\n')
    for d, src in (('cg', W/'cg'), ('typetrees', W/'typetrees')):
        if (GAME_CODE/d).exists(): shutil.rmtree(GAME_CODE/d)
        shutil.copytree(src, GAME_CODE/d)
    import cmake, ninja  # the wheels' programs
    cm, nj = Path(cmake.CMAKE_BIN_DIR)/f'cmake{EXE}', Path(ninja.BIN_DIR)/f'ninja{EXE}'
    run([cm, '-S', RAD, '-B', BUILD, '-G', 'Ninja', *engine.definitions(RAD, R/'fetch', sdk, GAME_CODE, nj, Path(sys.executable))], 'cmake', env=env)
    kit = json.loads((R/'kit.json').read_text('utf-8'))['files'] if (R/'kit.json').is_file() else {}
    why = engine.use(R/'engine', BUILD, kit, sdk, {BUILD: '@build', sdk: '@sdk', R: '@'})
    say(f'The engine is compiled too: {why}' if why else 'The engine comes ready-made')
    why = llvm.use(T/f'zig/zig{EXE}', BUILD, sdk/f'bin/arm-vita-eabi-g++{EXE}', sys.executable)
    say(f'Compiling with VitaSDK\'s GCC, which takes much longer than Clang: {why}' if why else 'Compiling with Clang')
    def watch(line):
        m = re.match(r'\[(\d+)/(\d+)\]', line)
        if m: progress(*m.groups())
        elif line.startswith(llvm.SAYS): say(line[len(llvm.SAYS):].rstrip())
    halves = split.Build(BUILD, sdk, EXE) if a.data_folder else None
    run([nj, '-C', BUILD, f'-j{a.jobs}', *(halves.targets(a.out) if halves else [])], 'compile', env=env, watch=watch)
    if not halves: return
    say('Linking the game code for the data folder')
    try:
        split.game(halves, BUILD/'split-game', RAD, BUILD/MODULE)
        if not a.out: return
        split.engine(halves, BUILD/'split-engine', RAD, BUILD/'engine.bin', f'{CARD_DATA}/{MODULE}')
        # As hosts/vita/game.cmake makes it: ATTRIBUTE2=12 asks for the console's extended memory.
        halves.run('vita-mksfoex', '-d', 'ATTRIBUTE2=12', '-s', 'APP_VER=01.00', '-s', f'TITLE_ID={TITLE_ID}', 'Blasphemous', BUILD/'engine.sfo')
    except (OSError, ValueError) as e: raise Failed(f'The game code could not be linked: {e}')


# The game makes these folders when they are missing and doesn't survive a failure, and an installed package is
# read-only on the console (not in Vita3K). The note keeps them: empty folders may not outlive the installation.
MADE_BY_GAME = [f'{APP_DATA}/{d}/note.txt' for d in ('DLC', 'StreamingAssets/DLC')]
NOTE = 'The game needs this folder to exist.\n'


def package(a):
    """The finished package: the program, its shaders, LiveArea pictures, trophies and the game's data. With --data-folder the VPK
    keeps only the engine's side, and a folder for the memory card's CARD_DATA gets the rest, the game's code included."""
    folder = a.data_folder and a.data_folder.with_name(a.data_folder.name + '.part'); part = a.out and a.out.with_name(a.out.name + '.part')
    data = {p.relative_to(DATA).as_posix(): p for p in sorted(DATA.rglob('*')) if p.is_file()}
    if folder:
        data[MODULE] = BUILD/MODULE
        for d in ('cg', 'typetrees'): data |= {f'{d}/{p.relative_to(W/d).as_posix()}': p for p in sorted((W/d).rglob('*')) if p.is_file()}
    total = sum(p.stat().st_size for p in data.values()); done = 0
    try:
        if a.out:
            extra = {f'sce_sys/{"" if n in ("icon0.png", "pic0.png") else "livearea/contents/"}{n}': W/'livearea'/n for n in ('icon0.png', 'pic0.png', 'bg0.png', 'startup.png', 'template.xml')}
            extra[f'sce_sys/trophy/{TITLE_ID}_00/TROPHY.TRP'] = W/'trophies/TROPHY.TRP'; extra['licenses.txt'] = R/'licenses.txt'
            if folder: extra = {'sce_sys/param.sfo': BUILD/'engine.sfo', 'eboot.bin': BUILD/'engine.bin'} | extra
            else: extra |= {f'{APP_DATA}/{n}': p for n, p in data.items()}
            a.out.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                if folder: z.writestr(zipfile.ZipInfo('radical-game.txt', (2024, 1, 1, 0, 0, 0)), settings(True))
                else:
                    with zipfile.ZipFile(BUILD/'radical_vita_game.vpk') as src:
                        for i in src.infolist():
                            if i.filename not in extra: z.writestr(i.filename, src.read(i), zipfile.ZIP_DEFLATED)
                    for name in MADE_BY_GAME: z.writestr(zipfile.ZipInfo(name, (2024, 1, 1, 0, 0, 0)), NOTE)
                for name, p in extra.items():
                    info = zipfile.ZipInfo(name, (2024, 1, 1, 0, 0, 0)); packed = p.suffix in ('.bank', '.mp4', '.png', '.TRP')
                    info.compress_type = zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED; info.file_size = p.stat().st_size
                    with open(p, 'rb') as f, z.open(info, 'w') as o:
                        while b := f.read(1 << 22):
                            o.write(b)
                            if name.startswith(APP_DATA + '/'): done += len(b); progress(done >> 20, total >> 20)
            check(part, bool(folder))
        if folder:
            if folder.exists(): shutil.rmtree(folder)
            for name, p in data.items():
                to = folder/name; to.parent.mkdir(parents=True, exist_ok=True)
                with open(p, 'rb') as f, open(to, 'wb') as o:
                    while b := f.read(1 << 22): o.write(b); done += len(b); progress(done >> 20, total >> 20)
            for name in MADE_BY_GAME:
                to = folder/name.split('/', 1)[1]; to.parent.mkdir(parents=True, exist_ok=True); to.write_text(NOTE, newline='\n')
            check_folder(folder)
            if a.data_folder.exists(): shutil.rmtree(a.data_folder)
            os.replace(folder, a.data_folder)
        if part: os.replace(part, a.out)
    finally:
        if part: part.unlink(missing_ok=True)
        if folder and folder.exists(): shutil.rmtree(folder)


DATA_FILES = ('globalgamemanagers', 'radical-files.bin', 'radical-textures/textures.bin', 'StreamingAssets/FmodData/events.json')
GAME_FILES = ('cg/cg-programs.txt', 'typetrees/6000.3.23f1.bin')  # the game's too, but beside the data in a one-file package


def check(vpk, card=False):
    with zipfile.ZipFile(vpk) as z:
        names = set(z.namelist())
        for n in ['eboot.bin', 'sce_sys/param.sfo', 'radical-game.txt', *([] if card else [*GAME_FILES, *(f'{APP_DATA}/{n}' for n in DATA_FILES), *MADE_BY_GAME])]:
            if n not in names: raise Failed(f'The package lacks {n}')
        if z.read('eboot.bin')[:4] != b'SCE\0': raise Failed('eboot.bin is not a Vita program')
        if z.read('radical-game.txt').decode() != settings(card): raise Failed('The package looks for its data in the wrong place')
    if card and (bad := [n for n in names if n.startswith((APP_DATA + '/', 'cg/', 'typetrees/'))]): raise Failed(f'The package holds {bad[0]}, which belongs in the data folder')


def check_folder(folder):
    for n in [*DATA_FILES, *GAME_FILES, MODULE, *(m.split('/', 1)[1] for m in MADE_BY_GAME)]:
        if not (folder/n).is_file(): raise Failed(f'The data folder lacks {n}')
    if (folder/MODULE).read_bytes()[:4] != b'SCE\0': raise Failed(f'{MODULE} is not a Vita program')


STEPS = [('unity', "Unpacking Unity's class libraries", unity), ('typetrees', 'Writing type data', typetrees), ('rewrite', 'Adapting the game code', rewrite),
         ('convert', 'Converting cutscenes and game data', convert), ('player', 'Collecting sounds', player), ('code', 'Translating the game code to C++', code),
         ('shaders', 'Translating shaders', shaders), ('art', 'Making LiveArea pictures and trophies', art), ('textures', 'Packing textures', textures),
         ('compile', 'Compiling (the long part)', compile_), ('package', 'Writing the package', package)]


def game_data(folder):
    for d in (folder, folder/'Blasphemous_Data'):
        if (d/'data.unity3d').is_file() and (d/'Managed/Assembly-CSharp.dll').is_file(): return d.resolve()
    raise Failed(f'{folder} does not hold Blasphemous (no Blasphemous_Data with data.unity3d)')


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--game', type=Path, required=True); ap.add_argument('--out', type=Path)
    ap.add_argument('--data-folder', type=Path, help=f'write the game\'s code and data to this folder, for {CARD_DATA}, instead of into the VPK; without --out, only this')
    ap.add_argument('--ffmpeg', type=Path, required=True); ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--until', choices=[s[0] for s in STEPS]); ap.add_argument('--untested-version', action='store_true'); a = ap.parse_args()
    if not (a.out or a.data_folder): ap.error('--out, --data-folder or both')
    a.data, a.out = game_data(a.game), a.out and a.out.resolve(); a.data_folder = a.data_folder and a.data_folder.resolve()
    if a.data_folder and a.data_folder.exists() and not (a.data_folder/'radical-files.bin').is_file():
        raise Failed(f'{a.data_folder} exists and is not a data folder of this port: choose another place')
    for out in filter(None, (a.out, a.data_folder)):
        if a.data.parent in out.parents or out == a.data.parent: raise Failed("The output can't be saved inside the game's folder")
    say('Checking the game files'); seen = {n: sha(a.data/n) for n in ('data.unity3d', 'Managed/Assembly-CSharp.dll')}
    if KNOWN.get('files') and seen != KNOWN['files'] and not a.untested_version:
        raise Failed(f"This is not the version of the game the port was made for ({KNOWN['name']}). Update it in Steam, or verify its files there.")
    key = hashlib.sha256(json.dumps([sha(R/'kit.json') if (R/'kit.json').is_file() else '', seen]).encode()).hexdigest()
    done = W/'done'; done.mkdir(parents=True, exist_ok=True); t0 = time.time()
    for n, (name, title, fn) in enumerate(STEPS, 1):
        stamp = done/name; mark = key + (' ' + '+'.join(k for k, v in (('vpk', a.out), ('folder', a.data_folder)) if v) if name == 'compile' else '')  # each kind of package links its own
        if name != 'package' and stamp.is_file() and stamp.read_text() == mark: continue
        for later in STEPS[n - 1:]: (done/later[0]).unlink(missing_ok=True)
        say(f'@step {n} {len(STEPS)} {title}'); t = time.time(); free = shutil.disk_usage(W).free / 2**30
        if free < DISK.get(name, 0): raise Failed(f'{title}: {DISK[name]} GB of free space needed on the work folder\'s drive, {free:.1f} GB left')
        fn(a); stamp.write_text(mark); say(f'{title}: {time.time() - t:.0f} s')
        if name == a.until: return
    made = ([f'{a.out} ({a.out.stat().st_size >> 20} MB)'] if a.out else []) + ([str(a.data_folder)] if a.data_folder else [])
    say(f'Done in {(time.time() - t0) / 60:.0f} min: ' + ' and '.join(made))


if __name__ == '__main__':
    try: main()
    except Failed as e: say(f'@error {e}'); sys.exit(1)
