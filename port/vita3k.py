"""Runs a Vita build in the project's own Vita3K (its own settings and storage; the user's Vita3K isn't touched).
vita3k.py game <name> [--frames N] [--seconds S] [--shots a,b] [--input script] [--saves folder] [NAME=VALUE ...]
vita3k.py shaders                compiles work/cgjobs/out/cg-jobs.bin into the game's shader-cache.bin"""
import argparse, shutil, subprocess, sys, time, zipfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]; FS = R/'work/vita3k-fs/ux0'; EMU = R/'.tooling/vita3k/Vita3K.exe'
sys.path.insert(0, str(R/'references/radical/tools/recovered'))


def install(vpk, title):
    app = FS/'app'/title
    if app.exists(): shutil.rmtree(app)
    with zipfile.ZipFile(vpk) as z: z.extractall(app)


def run(title, seconds, log, ends, out):
    """Runs until `log` holds one of `ends`, the emulator quits, or the time is up; then closes the emulator it started."""
    out.mkdir(parents=True, exist_ok=True); log.unlink(missing_ok=True); t0 = time.time(); why = 'out of time'
    with open(out/'vita3k.txt', 'wb') as f:
        p = subprocess.Popen([str(EMU), '-r', title], cwd=EMU.parent, stdout=f, stderr=subprocess.STDOUT)
        try:
            while time.time() - t0 < seconds:
                time.sleep(2)
                if p.poll() is not None: why = f'emulator quit ({p.returncode})'; break
                if log.exists() and any(e in log.read_text('utf-8', 'replace') for e in ends): why = 'finished'; time.sleep(3); break
        finally:
            if p.poll() is None: p.terminate(); p.wait(30)
    print(f'{why} after {time.time() - t0:.0f} s')
    return log.read_text('utf-8', 'replace') if log.exists() else ''


def shaders():
    import precompile_shaders as ps
    title, base = 'RDCL00010', FS/'data/radical-engine'
    install(R/'work/vita-engine/radical_vita.vpk', title); base.mkdir(parents=True, exist_ok=True)
    raw = (R/'work/cgjobs/out/cg-jobs.bin').read_bytes(); (base/'compile-jobs.bin').write_bytes(raw); jobs = ps.parse_cg_jobs(raw)
    text = run(title, 900, base/'log.txt', ['RESULT '], R/'work/runs/vita-shaders'); (R/'work/runs/vita-shaders/log.txt').write_text(text, 'utf-8')
    print('\n'.join(l[:400] for l in text.splitlines() if ' E ' in l or l.startswith('E ') or 'cg-jobs' in l or 'RESULT' in l)[:6000])
    good, bad = [], 0
    for j in jobs:
        k = j['key'] if isinstance(j, dict) else j.key if hasattr(j, 'key') else j[0]; p = base/'shader-cache'/f'{k:016x}.gxp'
        e = ps.verify_rgxc_entry(p.read_bytes(), k) if p.exists() else 'missing'
        if e: bad += 1
        else: good.append((k, p.read_bytes()))
    print(f'{len(good)} of {len(jobs)} shaders compiled and valid')
    (R/'work/shaders/cache/shader-cache.bin').write_bytes(ps.encode_cache_pack(good))


def game(a):
    title = 'BLSR00001'; base = FS/'data/radical-game'/title; out = R/'work/runs'/a.name
    if out.exists(): shutil.rmtree(out)
    if not a.keep: install(a.vpk or R/'work/vita-game/radical_vita_game.vpk', title)
    load = base/'splash-load.txt'; load = load.read_bytes() if a.keep and load.exists() else None  # --keep: a second start of the same install
    if base.exists(): shutil.rmtree(base)
    base.mkdir(parents=True)
    if load: (base/'splash-load.txt').write_bytes(load)
    lines = [f'frames {a.frames}', 'save_root ux0:data/radical-test/blasphemous'] + ([] if a.saves else ['clear_saves 1'])
    if a.saves:  # the test sandbox's Savegames, as vita_patcher/saves.py writes them
        box = FS/'data/radical-test/blasphemous/Blasphemous/Savegames'
        if box.exists(): shutil.rmtree(box)
        shutil.copytree(a.saves, box)
    if a.input: shutil.copyfile(a.input, base/'input.txt'); lines.append(f'env RADICAL_INPUT_SCRIPT=ux0:data/radical-game/{title}/input.txt')
    if a.shots: lines += [f'env RADICAL_RENDER_SHOT={a.shots}']
    lines += [f'env {e}' for e in a.env]; (base/'run.txt').write_text('\n'.join(lines) + '\n', newline='\n')
    text = run(title, a.seconds, base/'radical.log', ['RESULT ', 'uncaught C++ exception'], out); shutil.copytree(base, out/'out', ignore=shutil.ignore_patterns('shader-cache'))
    print('\n'.join(l[:300] for l in text.splitlines()[-25:]))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('what', choices=['game', 'shaders']); ap.add_argument('name', nargs='?', default='vita')
    ap.add_argument('--frames', type=int, default=600); ap.add_argument('--seconds', type=int, default=500); ap.add_argument('--shots')
    ap.add_argument('--input'); ap.add_argument('--vpk', type=Path, help='another package, such as the patcher'"'"'s'); ap.add_argument('--saves'); ap.add_argument('--keep', action='store_true'); a, a.env = (lambda r: (r[0], r[1]))(ap.parse_known_args())
    shaders() if a.what == 'shaders' else game(a)
