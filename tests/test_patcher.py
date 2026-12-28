"""python -m unittest discover tests   (about ten seconds; nothing is downloaded from the internet)"""
import base64, hashlib, http.server, io, json, os, re, shutil, ssl, struct, subprocess, sys, tarfile, tempfile, threading, time, unittest, urllib.error, urllib.request, zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vita_patcher import Cancelled, PatcherError, build, saves, toolchain

BODY = os.urandom(3_000_000)


class Server(http.server.BaseHTTPRequestHandler):
    seen = []
    def do_GET(self):
        Server.seen.append(self.headers.get('Range')); at, end, asked = 0, len(BODY), self.headers.get('Range') if self.path != '/norange' else None
        if asked: a, b = asked[6:].split('-'); at = int(a); end = int(b) + 1 if b else end
        if at >= len(BODY): self.send_response(416); self.end_headers(); return
        body = BODY if self.path != '/bad' else b'x' * len(BODY)
        self.send_response(206 if asked else 200); self.send_header('Content-Length', str(end - at)); self.end_headers()
        try: self.wfile.write(body[at:end])
        except OSError: pass  # the patcher had enough
    def log_message(self, *a): pass


def quiet(*a): pass


class Downloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Server); threading.Thread(target=cls.server.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close()
    def setUp(self):
        Server.seen.clear(); self.tmp = tempfile.TemporaryDirectory(); self.dir = Path(self.tmp.name); self.addCleanup(self.tmp.cleanup)
    def item(self, path='/file', **k):
        return dict(name='x', url=f'http://127.0.0.1:{self.server.server_port}{path}', size=len(BODY), sha256=hashlib.sha256(BODY).hexdigest()) | k

    def test_whole_then_kept(self):
        for _ in range(2): self.assertEqual(toolchain.download(self.item(), self.dir, quiet).read_bytes(), BODY)
        self.assertEqual(len(Server.seen), 1)
    def test_goes_on(self):
        (self.dir/'file.part').write_bytes(BODY[:1000]); self.assertEqual(toolchain.download(self.item(), self.dir, quiet).read_bytes(), BODY); self.assertEqual(Server.seen, ['bytes=1000-'])
    def test_server_without_ranges(self):
        (self.dir/'norange.part').write_bytes(b'junk'); self.assertEqual(toolchain.download(self.item('/norange'), self.dir, quiet).read_bytes(), BODY)
    def test_whole_part(self):
        (self.dir/'file.part').write_bytes(BODY); self.assertEqual(toolchain.download(self.item(), self.dir, quiet).read_bytes(), BODY)
    def test_damaged_part_starts_again(self):
        (self.dir/'file.part').write_bytes(b'junk'); self.assertEqual(toolchain.download(self.item(), self.dir, quiet).read_bytes(), BODY); self.assertEqual(Server.seen, ['bytes=4-', None])
    def test_wrong_file_refused(self):
        with self.assertRaisesRegex(PatcherError, 'hash'): toolchain.download(self.item('/bad'), self.dir, quiet)
        self.assertEqual(list(self.dir.iterdir()), [])
    def test_only_the_start(self):
        n = 1_000_000; want = dict(size=n, start=True, sha256=hashlib.sha256(BODY[:n]).hexdigest()); get = lambda path='/file': toolchain.download(self.item(path, **want), self.dir, quiet).read_bytes()
        self.assertEqual(get(), BODY[:n]); get(); self.assertEqual(Server.seen, [f'bytes=0-{n - 1}']); self.assertEqual(get('/norange'), BODY[:n])
        (self.dir/'file').unlink(); (self.dir/'file.part').write_bytes(BODY[:1000]); self.assertEqual(get(), BODY[:n]); self.assertEqual(Server.seen[-1], f'bytes=1000-{n - 1}')
        (self.dir/'file').write_bytes(BODY); self.assertEqual(get(), BODY); self.assertEqual(len(Server.seen), 3)  # the whole file, saved by hand, is right too
        (self.dir/'file').write_bytes(BODY[:n - 1]); self.assertEqual(get(), BODY[:n])
        with self.assertRaisesRegex(PatcherError, 'hash'): get('/bad')
    def test_sha512(self):
        i = self.item(sha512=hashlib.sha512(BODY).hexdigest(), size=0); del i['sha256']; self.assertEqual(toolchain.download(i, self.dir, quiet).read_bytes(), BODY)
    def test_offline(self):
        with self.assertRaisesRegex(PatcherError, 'Try again'): toolchain.download(self.item() | {'url': 'http://127.0.0.1:9/file'}, self.dir, quiet)
    def refuse_certificate(self, error):
        real, modes = urllib.request.urlopen, []
        def urlopen(request, timeout, context):
            modes.append(context.verify_mode)
            if context.verify_mode == ssl.CERT_REQUIRED: raise urllib.error.URLError(error)
            return real(request, timeout=timeout, context=context)
        patch = mock.patch.object(urllib.request, 'urlopen', urlopen); patch.start(); self.addCleanup(patch.stop); return modes
    def test_bad_certificate_goes_by_hash(self):
        modes = self.refuse_certificate(ssl.SSLCertVerificationError('certificate has expired'))
        self.assertEqual(toolchain.download(self.item(), self.dir, quiet).read_bytes(), BODY); self.assertEqual(modes, [ssl.CERT_REQUIRED, ssl.CERT_NONE])
    def test_bad_certificate_wrong_file_refused(self):
        self.refuse_certificate(ssl.SSLCertVerificationError('certificate has expired'))
        with self.assertRaisesRegex(PatcherError, 'hash'): toolchain.download(self.item('/bad'), self.dir, quiet)
        self.assertEqual(list(self.dir.iterdir()), [])
    def test_other_ssl_errors_keep_the_check(self):
        modes = self.refuse_certificate(ssl.SSLError('handshake failure'))
        with self.assertRaisesRegex(PatcherError, 'Try again'): toolchain.download(self.item(), self.dir, quiet)
        self.assertEqual(modes, [ssl.CERT_REQUIRED])
    def test_cancel_keeps_part(self):
        def stop(*a): raise Cancelled('Cancelled')
        with self.assertRaises(Cancelled): toolchain.download(self.item(), self.dir, stop)
        self.assertTrue((self.dir/'file.part').stat().st_size)


class Unpacking(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.TemporaryDirectory(); self.dir = Path(self.tmp.name); self.addCleanup(self.tmp.cleanup)
    def tar(self, name, *members):
        path = self.dir/name
        with tarfile.open(path, 'w:gz') as t:
            for n, data in members: i = tarfile.TarInfo(n); i.size = len(data); t.addfile(i, io.BytesIO(data))
        return path
    def test_tar(self):
        item = dict(name='x', url='http://h/a.tar.gz', to='tool', strip=1); a = self.tar('a.tar.gz', ('top/bin/x', b'1'), ('top/y', b'2'))
        (self.dir/'tool').mkdir(); (self.dir/'tool/old').write_text('old'); toolchain.unpack(a, item, self.dir, quiet)
        self.assertEqual((self.dir/'tool/bin/x').read_bytes(), b'1'); self.assertFalse((self.dir/'tool/old').exists()); self.assertFalse((self.dir/'tool.new').exists())
    def test_zip(self):
        item = dict(name='x', url='http://h/a.zip', to='tool', strip=1); a = self.dir/'a.zip'
        with zipfile.ZipFile(a, 'w') as z: z.writestr('top/', ''); z.writestr('top/bin/ffmpeg.exe', b'1'); z.writestr('top/LICENSE.txt', b'2')
        toolchain.unpack(a, item, self.dir, quiet)
        self.assertEqual((self.dir/'tool/bin/ffmpeg.exe').read_bytes(), b'1'); self.assertEqual((self.dir/'tool/LICENSE.txt').read_bytes(), b'2')
        self.assertFalse((self.dir/'tool/top').exists())
    def test_only_some_of_a_wheel(self):
        a = self.dir/'z.whl'
        with zipfile.ZipFile(a, 'w') as z:
            for n in ('z/zig', 'z/lib/include/a.h', 'z/lib/libc/b.h', 'z-1.dist-info/METADATA'): i = zipfile.ZipInfo(n); i.external_attr = (0o755 if n == 'z/zig' else 0o644) << 16; z.writestr(i, n)
        toolchain.unpack(a, {'name': 'z', 'url': 'x/z.whl', 'to': 'z', 'strip': 1, 'only': ('zig', 'lib/include/')}, self.dir, quiet)
        self.assertEqual({p.relative_to(self.dir/'z').as_posix() for p in (self.dir/'z').rglob('*') if p.is_file()} - {'.patcher-file'}, {'zig', 'lib/include/a.h'}); self.assertEqual((self.dir/'z/zig').read_text(), 'z/zig')
        if os.name != 'nt': self.assertTrue(os.access(self.dir/'z/zig', os.X_OK)); self.assertFalse(os.access(self.dir/'z/lib/include/a.h', os.X_OK))
    def test_only_ffmpeg_itself(self):
        a = self.tar('f.tar.xz', ('f/bin/ffmpeg', b'yes'), ('f/bin/ffplay', b'no'), ('f/doc/x.html', b'no'), ('f/LICENSE.txt', b'yes'))
        only = {i['only'] for s in toolchain.TOOLS.values() for i in s if i['name'] == 'FFmpeg'}; self.assertEqual(len(only), 1)
        toolchain.unpack(a, {'name': 'f', 'url': 'x/f.tar.xz', 'to': 'f', 'strip': 1, 'only': only.pop()}, self.dir, quiet)
        self.assertEqual({p.relative_to(self.dir/'f').as_posix() for p in (self.dir/'f').rglob('*') if p.is_file()} - {'.patcher-file'}, {'bin/ffmpeg', 'LICENSE.txt'})
    def test_ffmpeg_is_downloaded(self):
        for system in ('windows', 'linux'):
            item = [i for i in toolchain.TOOLS[system] if i['name'] == 'FFmpeg'][0]
            self.assertEqual((item['to'], item['strip']), ('.tooling/ffmpeg', 1)); self.assertEqual(len(item['sha256']), 64); self.assertIn('-gpl-', item['url'])
    def test_tar_cannot_leave(self):
        item = dict(name='x', url='http://h/a.tar.gz', to='tool', strip=0)
        with self.assertRaises(tarfile.FilterError): toolchain.unpack(self.tar('a.tar.gz', ('../../out', b'1')), item, self.dir, quiet)
        self.assertFalse((self.dir.parent/'out').exists())
    def test_kit_update(self):
        def kit(files):
            p = self.dir/'kit.zip'
            with zipfile.ZipFile(p, 'w') as z:
                for n, b in files.items(): z.writestr(n, b)
                z.writestr('licenses.txt', 'l'); z.writestr('kit.json', json.dumps({'files': {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}}))
            return p
        work = self.dir/'w'; work.mkdir()
        with mock.patch.object(toolchain, 'kit_file', lambda: kit({'port/a': b'1', 'port/b': b'2'})): toolchain.unpack_kit(work, quiet)
        os.utime(work/'port/a', (1000, 1000))
        with mock.patch.object(toolchain, 'kit_file', lambda: kit({'port/a': b'1', 'port/c': b'3'})): toolchain.unpack_kit(work, quiet)
        self.assertEqual((work/'port/a').stat().st_mtime, 1000); self.assertEqual(sorted(p.name for p in (work/'port').iterdir()), ['a', 'c'])


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.dir = Path(self.tmp.name).resolve(); self.addCleanup(self.tmp.cleanup); d = self.dir/'Blasphemous/Blasphemous_Data'
        for n in ('data.unity3d', 'app.info', 'sharedassets126.resource', 'Managed/Assembly-CSharp.dll', 'Managed/PlayMaker.dll', 'StreamingAssets/Master Bank.bank'): (d/n).parent.mkdir(parents=True, exist_ok=True); (d/n).touch()
        self.game = build.Game(d.parent)
    def run_(self, out, work, **k): return build.build_vpk(self.game, out, work, progress=quiet, log=quiet, **k)
    def test_game(self):
        self.assertEqual(build.Game(self.game.data).root, self.game.root)
        with self.assertRaises(PatcherError): build.Game(self.dir)
        (self.game.data/'app.info').unlink()
        with self.assertRaisesRegex(PatcherError, 'incomplete'): build.Game(self.game.root)
    def test_defaults_leave_the_game_alone(self):
        here = os.getcwd(); os.chdir(self.game.data)
        try: self.assertEqual(build.default_output(self.game), self.dir/'blasphemous.vpk'); self.assertFalse(self.game.holds(build.default_work(self.game)))
        finally: os.chdir(here)
    def test_refusals(self):
        with self.assertRaisesRegex(PatcherError, 'game'): self.run_(self.game.root/'a.vpk', self.dir/'w')
        self.assertTrue(build.work_problem(Path('/a b/c'))); self.assertTrue(build.work_problem(Path('/josé/c'))); self.assertTrue(build.work_problem(self.game.root/'w', self.game)); self.assertFalse(build.work_problem(Path('/a/c')))
        (self.dir/'mine').mkdir(); (self.dir/'mine/photo.jpg').write_text('x'); (self.dir/'mine/kit.json').write_text('{"files": {"port/patch.py": ""}}')
        with mock.patch.object(build, 'work_problem', lambda *a: ''), self.assertRaisesRegex(PatcherError, 'not empty'): self.run_(self.dir/'a.vpk', self.dir/'mine')
        self.assertTrue((self.dir/'mine/photo.jpg').exists())
        (self.dir/'out/blasphemous_vita').mkdir(parents=True); (self.dir/'out/blasphemous_vita/photo.jpg').write_text('x')
        with self.assertRaisesRegex(PatcherError, 'data folder'): self.run_(self.dir/'out/a.vpk', self.dir/'w2', kind=build.SPLIT)
        with self.assertRaisesRegex(PatcherError, 'data folder'): self.run_(self.dir/'out', self.dir/'w2', kind=build.DATA)
        self.assertTrue(build.data_folder_problem(self.game.root, self.game)); self.assertTrue(build.data_folder_problem(self.dir, self.game))
        self.assertFalse(build.data_folder_problem(self.dir/'elsewhere/blasphemous_vita', self.game))
    def test_kinds(self):
        """What each kind of package asks port/patch.py for, and where its things go."""
        out = self.dir/'out'; out.mkdir(); asked = []
        def fake(command, *a):
            asked.append(command); at = lambda k: Path(command[command.index(k) + 1]) if k in command else None
            if at('--out'): at('--out').write_bytes(b'vpk')
            if at('--data-folder'): at('--data-folder').mkdir(exist_ok=True); (at('--data-folder')/'radical-files.bin').touch()
        with mock.patch.object(build, '_run', fake), mock.patch.object(build, 'work_problem', lambda *a: ''), mock.patch.object(build, 'check_ffmpeg', lambda *a: ''), \
             mock.patch.object(toolchain, 'prepare', lambda *a: None), mock.patch.object(build, 'free_gb', lambda *a: 99.):
            r = {k: self.run_(out if k == build.DATA else out/'a', self.dir/f'w-{k}', kind=k) for k in (build.ONE, build.SPLIT, build.DATA)}
        self.assertEqual([('--out' in c, '--data-folder' in c) for c in asked], [(True, False), (True, True), (False, True)])
        self.assertEqual([(r[k]['vpk'], r[k]['data_folder'], r[k]['vpk_bytes']) for k in r], [(str(out/'a.vpk'), '', 3), (str(out/'a.vpk'), str(out/'blasphemous_vita'), 3), ('', str(out/'blasphemous_vita'), 0)])
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.startswith('w-')], [])
        self.assertEqual(build.saves_folder(out), build.saves_folder(out/'a.vpk'))
    def test_lines(self):
        seen, logged = [], []; code = "print('@step 2 5 Doing it');print('@progress 3 9');print('hello')"
        build._run([sys.executable, '-u', '-c', code], lambda *a: seen.append(a), logged.append, lambda: False)
        self.assertEqual(seen, [('Step 2 of 5: Doing it', 0, 0), ('Step 2 of 5: Doing it', 3, 9)]); self.assertEqual(logged, ['hello'])
        with self.assertRaisesRegex(PatcherError, '^no\nmore$'): build._run([sys.executable, '-c', "print('@error no');print('more');raise SystemExit(1)"], quiet, quiet, lambda: False)
    def test_cancel_ends_the_children_too(self):
        mark = self.dir/'mark'; child = f"import time\nwhile True: open({str(mark)!r},'a').write('x'); time.sleep(.05)"
        code = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{child!r}]); time.sleep(60)"; t = time.time()
        with self.assertRaises(Cancelled): build._run([sys.executable, '-c', code], quiet, quiet, lambda: mark.exists())
        self.assertLess(time.time() - t, 20); size = mark.stat().st_size; time.sleep(.5); self.assertEqual(mark.stat().st_size, size)


class Saves(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.dir = Path(self.tmp.name).resolve(); self.addCleanup(self.tmp.cleanup)
        self.pc = self.dir/'pc/Savegames'; self.out = self.dir/'out/Savegames'; self.lines = []
        p = mock.patch.object(saves, 'installed', lambda *a: [self.pc]); p.start(); self.addCleanup(p.stop)
    def put(self, name, value): p = self.pc/name; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(saves.encode(value)); return p
    def slot(self, name, time_=3700, **state): return self.put(name, {'commonElements': {'ID_PERSISTENT_MANAGER': {'Time': time_, 'Percent': 12.34, **state}}, 'sceneElements': {}})
    def convert(self, source=None, **k): return saves.convert(source or self.pc/'1', self.out, log=self.lines.append, **k)
    def time(self, n): return saves.decode(self.out/f'savegame_{n}.save')['commonElements']['ID_PERSISTENT_MANAGER']['Time']
    def test_converts_and_leaves_the_source_alone(self):
        p = self.slot('1/savegame_0.save'); self.put('1/app_settings', {'skin_unlocked': True}); before = {f: f.read_bytes() for f in self.pc.rglob('*') if f.is_file()}
        self.assertTrue(self.convert()); self.assertEqual((self.out/'savegame_0.save').read_bytes(), p.read_bytes()); self.assertEqual((self.out/'savegame_0.save_backup').read_bytes(), p.read_bytes())
        self.assertTrue((self.out/'savegame_0').is_dir()); self.assertTrue((self.out/'app_settings').is_file()); self.assertIn('1h 1m, 12.3%', ' '.join(self.lines))
        self.assertEqual({f: f.read_bytes() for f in self.pc.rglob('*') if f.is_file()}, before)
    def test_keeps_other_slots_and_asks_before_replacing(self):
        self.slot('1/savegame_0.save', 1); self.convert(); self.slot('1/savegame_0.save', 2)
        with self.assertRaisesRegex(PatcherError, 'already has slot 1'): self.convert()
        self.convert(pairs=[(0, 2)]); self.assertEqual((self.time(0), self.time(2)), (1, 2)); self.convert(overwrite=True); self.assertEqual(self.time(0), 2)
        with self.assertRaisesRegex(PatcherError, 'empty'): self.convert(pairs=[(1, 1)])
        with self.assertRaisesRegex(PatcherError, 'only once'): self.convert(pairs=[(0, 1), (0, 2)])
    def test_damaged(self):
        self.slot('1/savegame_0.save').write_bytes(b'??'); self.slot('1/savegame_0.save_backup', 7); self.slot('1/savegame_1.save', Corrupted=True); self.assertFalse(self.convert()); self.assertEqual(self.time(0), 7)
        self.assertFalse((self.out/'savegame_1.save').exists()); (self.pc/'1/savegame_0.save_backup').unlink()
        with self.assertRaisesRegex(PatcherError, 'no usable save'): self.convert(overwrite=True)
    def test_unlocked_on_the_vita_stays(self):
        self.slot('1/savegame_0.save'); self.put('1/local_achievements.data', ['A', 'B']); self.out.mkdir(parents=True); (self.out/'local_achievements.data').write_bytes(saves.encode(['C', 'A']))
        self.convert(); self.assertEqual(saves.decode(self.out/'local_achievements.data'), ['C', 'A', 'B'])
    def test_finds_the_last_played_account(self):
        self.assertIsNone(saves.find()); os.utime(self.slot('1/savegame_0.save'), (9, 9)); os.utime(self.slot('2/savegame_0.save'), (5, 5)); self.assertEqual(saves.find(), self.pc/'1')
        with self.assertRaisesRegex(PatcherError, 'Several'): saves.pick(self.pc)
    def test_never_into_the_games_own(self):
        self.slot('1/savegame_0.save')
        for out in (self.pc, self.pc/'1', self.pc/'new'):
            with self.assertRaisesRegex(PatcherError, 'own save folder'): saves.convert(self.pc/'1', out, overwrite=True, log=quiet)
    def test_with_a_build(self):
        d = self.dir/'Blasphemous/Blasphemous_Data'
        for n in ('data.unity3d', 'app.info', 'sharedassets126.resource', 'Managed/Assembly-CSharp.dll', 'Managed/PlayMaker.dll', 'StreamingAssets/Master Bank.bank'): (d/n).parent.mkdir(parents=True, exist_ok=True); (d/n).touch()
        self.slot('1/savegame_0.save'); vpk = self.dir/'out/a.vpk'
        def run(after=lambda: None):
            def made(*a): vpk.parent.mkdir(exist_ok=True); vpk.write_bytes(b'x'); after()
            with mock.patch.multiple(build, _run=made, check_ffmpeg=quiet, free_gb=lambda p: 99, work_problem=lambda *a: ''), mock.patch.multiple(toolchain, prepare=quiet, ffmpeg_exe=quiet, python_exe=quiet):
                return build.build_vpk(build.Game(d), vpk, self.dir/'w', saves=self.pc/'1', progress=quiet, log=quiet)
        self.assertEqual(run()['saves'], str(self.out)); self.assertEqual(self.time(0), 3700)
        with mock.patch.object(toolchain, 'prepare', side_effect=AssertionError), self.assertRaisesRegex(PatcherError, 'already has slot'): build.build_vpk(build.Game(d), vpk, self.dir/'w', saves=self.pc/'1', progress=quiet, log=quiet)
        shutil.rmtree(self.out); r = run(lambda: shutil.rmtree(self.pc)); self.assertEqual(r['saves'], ''); self.assertTrue(r['saves_problem']); self.assertEqual(r['vpk_bytes'], 1)


class Engine(unittest.TestCase):
    """The ready-made engine and the merged C++ (port/engine.py)."""
    NINJA = """build build.ninja: RERUN_CMAKE | C$:/w/CMakeLists.txt

build CMakeFiles/radical_runtime.dir/a.cpp.obj: CXX_COMPILER__radical_runtime_unscanned_Release C$:/w/references/a.cpp || order
  DEFINES = -DA
  FLAGS = -O3{plain}
  INCLUDES = -IC$:/w/references

build CMakeFiles/radical_audio.dir/b.c.obj: C_COMPILER__radical_audio_unscanned_Release C$:/w/references/b.c
  FLAGS = -O3

build libradical_audio.a: C_STATIC_LIBRARY_LINKER__radical_audio_Release CMakeFiles/radical_audio.dir/b.c.obj

build CMakeFiles/radical_game_code.dir/g.cpp.obj: CXX_COMPILER__radical_game_code_unscanned_Release C$:/w/g.cpp
  FLAGS = -O2

build radical_vita_game: CXX_EXECUTABLE_LINKER__radical_vita_game_Release CMakeFiles/radical_runtime.dir/a.cpp.obj | libradical_audio.a
"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.dir = Path(self.tmp.name); self.addCleanup(self.tmp.cleanup)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'port')); import engine; self.engine = engine
        self.build, self.ready, self.sdk = (self.dir/n for n in ('build', 'ready', 'sdk')); self.files = {'references/radical/a.cpp': '1', 'port/x.py': '2'}
        for d in (self.build, self.ready, self.sdk): d.mkdir()
        (self.sdk/'version_info.txt').write_text('Built at now\nnewlib 1\n'); self.ninja('')
        _, need, options = engine.plan(self.build/'build.ninja', {Path('C:/w'): '@'}); self.need = need
        for n in need: (self.ready/n).parent.mkdir(parents=True, exist_ok=True); (self.ready/n).write_bytes(n.encode())
        (self.ready/'engine.json').write_text(json.dumps({'format': engine.FORMAT, 'sources': engine.sources(self.files), 'compiler': engine.compiler(self.sdk), 'options': options,
                                                          'files': {n: hashlib.sha256(n.encode()).hexdigest() for n in need}}))
    def ninja(self, plain): (self.build/'build.ninja').write_text(self.NINJA.replace('{plain}', plain))
    def use(self, files=None): return self.engine.use(self.ready, self.build, files or self.files, self.sdk, {Path('C:/w'): '@'})
    def test_takes_the_engine_steps_out(self):
        self.assertEqual(self.need, ['CMakeFiles/radical_runtime.dir/a.cpp.obj', 'libradical_audio.a']); self.assertEqual(self.use({**self.files, 'port/x.py': 'new'}), '')
        text = (self.build/'build.ninja').read_text(); self.assertEqual([l.split(':')[0] for l in text.splitlines() if l.startswith('build ')], ['build build.ninja', 'build CMakeFiles/radical_game_code.dir/g.cpp.obj', 'build radical_vita_game'])
        self.assertEqual((self.build/'libradical_audio.a').read_bytes(), b'libradical_audio.a')
    def test_the_kits_own_paths_do_not_matter(self): self.ninja(' -ffile-prefix-map=C$:/w=.'); self.assertEqual(self.use(), '')
    def test_compiles_when_anything_differs(self):
        before = (self.build/'build.ninja').read_bytes(); self.assertIn('sources', self.use({'references/radical/a.cpp': 'new'})); self.assertEqual((self.build/'build.ninja').read_bytes(), before)
        self.ninja(' -DB'); self.assertIn('options', self.use()); self.ninja('')
        (self.ready/'libradical_audio.a').write_bytes(b'x'); self.assertIn('damaged', self.use()); self.assertEqual((self.build/'build.ninja').read_bytes(), before)
        (self.sdk/'version_info.txt').write_text('newlib 2\n'); self.assertIn('compiler', self.use()); shutil.rmtree(self.ready); self.assertIn('none', self.use())
    def test_merge(self):
        d = self.dir/'cpp'; d.mkdir(); same = 'static int help(int a) { return a; }\n'
        for n in range(8): (d/f'generated_m{n}.cpp').write_text(f'#include "generated.h"\n{same}static const int own_{n}[] = {{ {n} }};\nint f{n}() {{ return help(own_{n}[0]); }}\n')
        for n in range(3): (d/f'generated_data_{n}.cpp').write_text(f'static int pool = {n};\n')
        for n in range(2): (d/f'generated_b{n}.cpp').write_text(f'static int clash = {n};\n')
        self.assertEqual(self.engine.merge(d), (13, 7)); self.assertEqual(sorted(f.name for f in d.iterdir() if '_m' in f.name), ['generated_mx0.cpp', 'generated_mx1.cpp'])
        text = (d/'generated_mx0.cpp').read_text(); self.assertEqual(text.count(same), 1); self.assertEqual([n for n in range(8) if f'int f{n}()' in text], list(range(6)))
        self.assertEqual({f.name for f in d.glob('generated_b*')}, {'generated_b0.cpp', 'generated_b1.cpp'})
    def test_jobs(self):
        for memory, cpus, jobs in ((7.31, 12, 6), (3.9, 4, 1), (15.9, 12, 11), (2, 2, 1)):
            with mock.patch.object(build, 'memory_gb', lambda: memory), mock.patch.object(os, 'cpu_count', lambda: cpus): self.assertEqual(build.default_jobs(), jobs)


class Llvm(unittest.TestCase):
    """The step before every g++ command (port/llvm.py), with stand-ins for the compilers."""
    RULES = """rule CXX_COMPILER__radical_runtime_unscanned_Release
  command = {gxx} $FLAGS -o $out -c $in

rule CXX_COMPILER__radical_game_code_unscanned_Release
  depfile = $DEP_FILE
  command = ${{LAUNCHER}}{gxx} $DEFINES -o $out -c $in

rule CXX_EXECUTABLE_LINKER__radical_vita_game_Release
  command = cmd.exe /C "$PRE_LINK && {gxx} $FLAGS @$RSP_FILE -o $TARGET_FILE && $POST_BUILD"
  rspfile = $RSP_FILE
"""
    TOOL = """import sys; from pathlib import Path
a = sys.argv[1:]; Path(__file__).with_suffix('.log').open('a').write(' '.join(a) + chr(10))
if '-E' in a: sys.stderr.write('#include <...> search starts here:\\n /sdk/include/c++/15\\n /sdk/lib/gcc/arm/15/include\\n /sdk/include\\nEnd of search list.\\n')
elif '-S' in a: print('__emutls_v.emulated:\\nTABLE:\\n' + ('\\t.word\\t%d\\n' % {size})*40 + '\\t.size\\tTABLE, 160')
elif {fails}: sys.exit('x.cpp:1: error: no')
else: Path(a[a.index('-o') + 1]).write_bytes({writes})
"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='two words '); self.dir = Path(self.tmp.name); self.addCleanup(self.tmp.cleanup)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'port')); import llvm; self.llvm = llvm
        (self.dir/'build/CMakeFiles').mkdir(parents=True); self.rules = self.dir/'build/CMakeFiles/rules.ninja'
        # Both compilers are Python scripts here: every program llvm.py starts is run through this Python.
        real = subprocess.run; self.enterContext(mock.patch.object(llvm.subprocess, 'run', lambda c, **k: real([sys.executable, *map(str, c)], **k)))
        self.gxx, self.zig = self.tool('arm-vita-eabi-g++'), self.tool('zig')
    def tool(self, name, size=4, fails=False, writes=b'GCC'):
        p = self.dir/name; p.write_text(self.TOOL.format(size=size, fails=fails, writes=writes)); p.with_suffix('.log').unlink(missing_ok=True); return p
    def log(self, p): return p.with_suffix('.log').read_text().splitlines() if p.with_suffix('.log').is_file() else []
    def use(self, gxx=None): self.rules.write_text(self.RULES.format(gxx=gxx or 'C:/sdk/bin/arm-vita-eabi-g++.exe')); return self.llvm.use(self.zig, self.dir/'build', self.gxx, 'py')
    def compile_(self, *args): return self.llvm.compile_(json.loads((self.dir/'build/llvm.json').read_text()), str(self.gxx), [*args, '-o', str(self.dir/'x.obj'), '-c', str(self.dir/'x.cpp')])
    def test_rules(self):
        for gxx in ('C:/sdk/bin/arm-vita-eabi-g++.exe', '"C:/two words/bin/arm-vita-eabi-g++.exe"', '/sdk/bin/arm-vita-eabi-g++'):
            self.assertEqual(self.use(gxx), ''); lines = [l for l in self.rules.read_text().splitlines() if 'command' in l]; self.assertNotIn('llvm.py', lines[0])
            for l, what in zip(lines[1:], ('compile', 'link')): self.assertRegex(l, rf'"py" "-I" "[^"]*llvm.py" "{what}" "[^"]*llvm.json" {re.escape(gxx)} \$')
            self.assertTrue(lines[2].strip().startswith('command = cmd.exe /C "$PRE_LINK && "py"'))
    def test_not_used_when_it_differs(self):
        self.zig = self.tool('zig', size=8); self.assertIn('differently', self.use()); self.assertNotIn('llvm.py', self.rules.read_text())
        self.zig = self.dir/'none'; self.assertIn('not there', self.use())
    def test_arguments(self):
        self.assertEqual(self.use(), ''); conf = json.loads((self.dir/'build/llvm.json').read_text())
        self.assertEqual([x for x in conf['headers'] if x != '-isystem'][1], (self.zig.parent/'lib/include').as_posix())
        a = self.llvm.clang(conf, ['-DA', '-Wl,-q', '-O2', '-Wno-x', '-include', 'p.hxx', '-MD', '-o', 'g.obj', '-c', 'g.cpp']); self.assertEqual(a[a.index('-DA'):], ['-DA', '-O2', '-include-pch', 'p.hxx.gch', '-MD', '-o', 'g.obj', '-x', 'c++', '-c', 'g.cpp'])
        for f in ('-fshort-enums', '-fsigned-char', '-femulated-tls'): self.assertIn(f, a)
        a = self.llvm.clang(conf, ['-x', 'c++-header', '-include', 'p.hxx', '-o', 'p.hxx.gch', '-c', 'p.hxx.cxx']); self.assertEqual(a[-1], 'p.hxx'); self.assertNotIn('-include', a)
    def test_gcc_does_what_clang_does_not(self):
        self.assertEqual(self.use(), ''); done = len(self.log(self.gxx)); self.tool('zig', writes=b'Clang'); (self.dir/'p.hxx.gch').write_bytes(b'CPCH')
        args = ('-DA', '-include', str(self.dir/'p.hxx')); self.assertEqual(self.compile_(*args), 0); self.assertEqual((self.dir/'x.obj').read_bytes(), b'Clang'); self.assertEqual(len(self.log(self.gxx)), done)
        self.tool('zig', fails=True)
        with mock.patch('builtins.print') as p: self.assertEqual(self.compile_(*args), 0)
        self.assertIn('x.cpp', p.call_args[0][0]); self.assertEqual((self.dir/'x.obj').read_bytes(), b'GCC'); self.assertTrue(self.log(self.gxx)[-1].startswith('-DA -include'))
        self.tool('zig'); (self.dir/'p.hxx.gch').write_bytes(b'gpch'); self.compile_(*args); self.assertEqual(self.log(self.zig), [])  # GCC's header: Clang is not asked
        self.tool('arm-vita-eabi-g++', fails=True); self.tool('zig', fails=True)
        with mock.patch('builtins.print'): self.assertNotEqual(self.compile_(*args), 0)
    def test_second_try_and_one_gcc_at_a_time(self):
        self.assertEqual(self.use(), ''); self.zig = self.tool('zig', fails="len(Path(__file__).with_suffix('.log').read_text().splitlines()) < 2", writes=b'Clang'); done = len(self.log(self.gxx))
        self.assertEqual(self.compile_(), 0); self.assertEqual((self.dir/'x.obj').read_bytes(), b'Clang'); self.assertEqual(len(self.log(self.gxx)), done)
        inside, most = [0], [0]
        def work():
            with self.llvm.alone(self.dir/'lock'): inside[0] += 1; most[0] = max(most[0], inside[0]); time.sleep(.05); inside[0] -= 1
        threads = [threading.Thread(target=work) for _ in range(4)]; [t.start() for t in threads]; [t.join() for t in threads]; self.assertEqual((most[0], inside[0]), (1, 0))
    def test_old_linker_when_lld_fails(self):
        self.assertEqual(self.use(), ''); out = self.dir/'game'; conf = json.loads((self.dir/'build/llvm.json').read_text())
        with mock.patch('builtins.print') as p: self.assertEqual(self.llvm.link(conf, str(self.gxx), ['a.o', '-o', str(out)]), 0)
        self.assertIn('LLD', p.call_args[0][0]); self.assertEqual(out.read_bytes(), b'GCC')
    def test_check(self):
        def elf(*loads): return b'\x7fELF\x01\x01'.ljust(28, b'\0') + struct.pack('<I', 52) + bytes(10) + struct.pack('<HH', 32, len(loads)) + bytes(6) + b''.join(struct.pack('<8I', 1, 0, a, a, n, n, f, 4) for a, n, f in loads)
        p = self.dir/'elf'; p.write_bytes(elf((0x81000000, 99, 5), (0x81010000, 9, 6))); self.llvm.check(p)
        for bad in (elf((0x81000000, 99, 7)), elf((0x81000000, 0x20000, 5), (0x81010000, 9, 6)), b'no'):
            p.write_bytes(bad)
            with self.assertRaises((OSError, struct.error)): self.llvm.check(p)


class Sheets(unittest.TestCase):
    """Needs numpy: skipped where the build Python has none."""
    def test_frames_keep_their_pixels(self):
        root = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(root/'port/convert')]
        try: import numpy as np, sheets
        except ImportError as e: self.skipTest(str(e))
        rng = np.random.default_rng(1); W, H, N = 4400, 800, 8; px = np.zeros((H, W), '<u4'); frames = []
        for n in range(N):
            x, w, h = n * 550, 60 + n * 9, 40 + n * 5; px[100:100 + h, x + 80:x + 80 + w] = rng.integers(0, 60, (h, w)) + n * 60 | 0xFF000000
            corner = [(x, 0), (x + 500, 0), (x, 400), (x + 500, 400)]; data = b''.join(struct.pack('<5f', (a - 7.5) / 32, (b - 3.25) / 32, 0, 0, 0) for a, b in corner)
            frames.append((n + 2, {'m_Name': f'f_{n}', 'm_RD': {'texture': {'m_FileID': 0, 'm_PathID': 1}, 'm_VertexData': {'m_DataSize': data, 'm_VertexCount': 4}, 'uvTransform': dict(x=32., y=7.5, z=32., w=3.25),
                           'textureRect': dict(x=float(x), y=0., width=500., height=400.), 'textureRectOffset': dict(x=0., y=0.)}}))
        before = [sheets.vertices(s)[0].min(0) for _, s in frames]
        parts = sheets.repack({'m_Name': 's', 'm_Width': W, 'm_Height': H, 'image data': px.tobytes()}, frames, 50); tex = {p or 1: t for p, t in parts}
        self.assertGreater(len(parts), 1); self.assertLessEqual(max(tex), 50 + len(parts) - 2)
        for t in tex.values(): self.assertLessEqual(max(t['m_Width'], t['m_Height']), 4096); self.assertLess(len(np.unique(np.frombuffer(t['image data'], '<u4'))), 257)
        for n, (_, s) in enumerate(frames):
            t = tex[s['m_RD']['texture']['m_PathID']]; a = np.frombuffer(t['image data'], '<u4').reshape(t['m_Height'], t['m_Width']); r = s['m_RD']['textureRect']; o = s['m_RD']['textureRectOffset']
            x, y, w, h = (int(r[k]) for k in ('x', 'y', 'width', 'height')); sx, sy = int(n * 550 + o['x']), int(o['y'])
            np.testing.assert_array_equal(a[y:y + h, x:x + w], px[sy:sy + h, sx:sx + w]); self.assertEqual(int((px[:, n * 550:n * 550 + 500] != 0).sum()), int((a[y:y + h, x:x + w] != 0).sum()))
            np.testing.assert_allclose(sheets.vertices(s)[0].min(0), [x, y], atol=.01)


class Package(unittest.TestCase):
    """port/patch.py's last step, on a made-up build: the three kinds of package, and what the console needs in each."""
    def setUp(self):
        import importlib.util
        self.tmp = tempfile.TemporaryDirectory(); d = self.dir = Path(self.tmp.name).resolve(); self.addCleanup(self.tmp.cleanup)
        spec = importlib.util.spec_from_file_location('patch_under_test', Path(__file__).resolve().parents[1]/'port/patch.py')
        p = self.p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)
        p.BUILD, p.W, p.R, p.DATA = d/'build', d/'work', d/'kit', d/'data'; p.progress = lambda *a: None
        for n in ('engine.bin', 'game.suprx'): self.mk(f'build/{n}').write_bytes(b'SCE\0' + n.encode())
        self.mk('build/engine.sfo').write_bytes(b'sfo'); self.mk('work/cg/cg-programs.txt').write_bytes(b'x'); self.mk('work/typetrees/6000.3.23f1.bin').write_bytes(b'x')
        with zipfile.ZipFile(self.mk('build/radical_vita_game.vpk'), 'w') as z:
            z.writestr('eboot.bin', b'SCE\0rest'); z.writestr('radical-game.txt', p.settings(False))
            for n in ('sce_sys/param.sfo', 'cg/cg-programs.txt', 'typetrees/6000.3.23f1.bin'): z.writestr(n, b'x')
        for n in ('icon0.png', 'pic0.png', 'bg0.png', 'startup.png', 'template.xml'): self.mk(f'work/livearea/{n}').write_bytes(b'p')
        self.mk(f'work/trophies/TROPHY.TRP').write_bytes(b't'); self.mk('kit/licenses.txt').write_text('l')
        for n in (*p.DATA_FILES, 'StreamingAssets/Video/intro.mp4'): self.mk(f'data/{n}').write_bytes(n.encode())
    def mk(self, name):
        path = self.dir/name; path.parent.mkdir(parents=True, exist_ok=True); return path
    def package(self, vpk=True, card=False):
        import argparse
        a = argparse.Namespace(out=self.dir/'out/blasphemous.vpk' if vpk else None, data_folder=self.dir/'out/blasphemous_vita' if card else None)
        (self.dir/'out').mkdir(exist_ok=True); self.p.package(a); z = zipfile.ZipFile(a.out) if vpk else None
        if z: self.addCleanup(z.close)
        return z, a.data_folder
    def test_integral(self):
        z, _ = self.package(); names = set(z.namelist())
        for n in (*self.p.DATA_FILES, 'StreamingAssets/Video/intro.mp4', 'DLC/note.txt', 'StreamingAssets/DLC/note.txt'): self.assertIn(f'data/{n}', names)
        self.assertIn(b'data app0:/data\n', z.read('radical-game.txt')); self.assertFalse((self.dir/'out/blasphemous_vita').exists())
    def folder(self, folder):
        for n in (*self.p.DATA_FILES, 'StreamingAssets/Video/intro.mp4'): self.assertEqual((folder/n).read_bytes(), n.encode())
        for n in ('DLC/note.txt', 'StreamingAssets/DLC/note.txt', 'cg/cg-programs.txt', 'typetrees/6000.3.23f1.bin'): self.assertTrue((folder/n).is_file())
        self.assertEqual((folder/'game.suprx').read_bytes(), b'SCE\0game.suprx')
    def test_vpk_and_data(self):
        for _ in range(2):  # the second build replaces the first
            z, folder = self.package(card=True); names = set(z.namelist())
            self.assertFalse([n for n in names if n.startswith(('data/', 'cg/', 'typetrees/'))]); self.assertEqual(z.read('eboot.bin'), b'SCE\0engine.bin'); self.assertEqual(len(names), len(z.namelist()))
            said = z.read('radical-game.txt').decode(); self.assertNotIn('app0:', said); self.assertIn('platform WindowsPlayer\n', said)
            for l in ('data ux0:data/blasphemous_vita', 'cg_programs ux0:data/blasphemous_vita/cg/cg-programs.txt', 'schemas ux0:data/blasphemous_vita/typetrees'): self.assertIn(l + '\n', said)
            self.folder(folder); self.assertEqual(sorted(p.name for p in (self.dir/'out').iterdir()), ['blasphemous.vpk', 'blasphemous_vita'])
            z.close()
    def test_data_only(self):
        (self.dir/'build/radical_vita_game.vpk').unlink(); (self.dir/'build/engine.bin').unlink(); (self.dir/'build/engine.sfo').unlink()  # not made then
        for _ in range(2): self.folder(self.package(vpk=False, card=True)[1])
        self.assertEqual([p.name for p in (self.dir/'out').iterdir()], ['blasphemous_vita'])
        (self.dir/'build/game.suprx').write_bytes(b'')
        with self.assertRaises(self.p.Failed): self.package(vpk=False, card=True)
        self.folder(self.dir/'out/blasphemous_vita')  # a failed build leaves the earlier one
    def test_package_needs_the_folders_the_game_would_make(self):
        """The installed package is read-only on the console: a missing DLC folder is a black screen after the title."""
        z, _ = self.package(); z.close()
        self.assertEqual({n.rsplit('/', 1)[0] for n in self.p.MADE_BY_GAME}, {'data/DLC', 'data/StreamingAssets/DLC'})
        for lost in self.p.MADE_BY_GAME:
            f = io.BytesIO()
            with zipfile.ZipFile(self.dir/'out/blasphemous.vpk') as src, zipfile.ZipFile(f, 'w') as dst:
                for i in src.infolist():
                    if i.filename != lost: dst.writestr(i.filename, src.read(i))
            self.assertRaises(self.p.Failed, self.p.check, f)


class Split(unittest.TestCase):
    """port/split.py: the two halves of the program agree on what they give each other."""
    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'port')); import split; self.s = split
    def test_lists(self):
        l = self.s.lists()
        for names in l.values(): self.assertEqual(names, sorted(set(names)))
        self.assertFalse(set(l['imports']) & set(l['exports'])); self.assertIn(self.s.THREAD, l['exports']); self.assertIn('GC_set_abort_func', l['exports']); self.assertIn('malloc', l['imports'])
    def test_tables(self):
        self.assertEqual(self.s._table(['b', 'a'], 't').split('t:\n')[-1].split(), ['.word', 'b', '.word', 'a'])
        s = self.s._stubs(['b', 'a'], 't'); self.assertLess(s.index('b:\n movw ip,#:lower16:(t+0)'), s.index('a:\n movw ip,#:lower16:(t+4)')); self.assertIn('t: .space 8\n', s); self.assertIn('t_count: .word 2\n', s)
    def test_abi_changes_with_the_headers_only(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d)/'runtime/a.h'; h.parent.mkdir(); h.write_bytes(b'int a;\n'); one = self.s.abi(Path(d)); (h.parent/'a.cpp').write_text('x'); self.assertEqual(self.s.abi(Path(d)), one)
            h.write_bytes(b'int a;\r\n'); self.assertEqual(self.s.abi(Path(d)), one); h.write_bytes(b'long a;\n'); self.assertNotEqual(self.s.abi(Path(d)), one)


if __name__ == '__main__': unittest.main()
