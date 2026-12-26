"""The cutscene videos as the Vita's hardware decoder plays them: each VideoClip's MP4 (1920x1080 H.264, mostly 60 fps,
which the decoder can't keep up with) cut out of its .resource file and made 960x544 at 30 fps, H.264 Main 3.1, BT.709,
no sound (the game plays cutscene sound through FMOD). Each is its own <clip>.mp4 in the data folder (the Vita's
AvPlayer won't open a stream from a .resource file), and clips.json says where, for convert/migrate.py's VideoClip rule
(m_ExternalResources, size, frame rate and count).
Usage: video.py <game Blasphemous_Data> <converted Blasphemous_Data> <out dir>   (FFMPEG: ffmpeg.exe, else .tooling's)"""
import hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R/'.tooling/pylib'))
import UnityPy

W, H, FPS = 960, 544, 30
ARGS = ['-an', '-vf', f'scale={W}:{H}:flags=lanczos:in_color_matrix=bt709:out_color_matrix=bt709,fps={FPS}',
        '-c:v', 'libx264', '-profile:v', 'main', '-level', '3.1', '-pix_fmt', 'yuv420p', '-preset', 'slow', '-crf', '20',
        '-refs', '1', '-bf', '0', '-maxrate', '5M', '-bufsize', '2500k',  # one reference frame: the decoder's contiguous memory is scarce
        '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
        '-g', str(FPS * 2), '-movflags', '+faststart']
RECIPE = hashlib.sha256(json.dumps(ARGS).encode()).hexdigest()[:16]


def ffmpeg():
    if os.environ.get('FFMPEG'): return Path(os.environ['FFMPEG'])
    found = sorted((R/'.tooling/ffmpeg').glob('*/bin/ffmpeg.exe'))
    if not found: sys.exit('no ffmpeg: set FFMPEG or unpack one into .tooling/ffmpeg')
    return found[-1]


def clips(converted):
    """Every VideoClip of the data: (name, source file, offset, size)."""
    out = {}
    for f in sorted(converted.iterdir()):
        if not f.name.startswith('sharedassets') or f.suffix != '.assets': continue
        env = UnityPy.load(str(f))
        for o in env.objects:
            if o.type.name != 'VideoClip': continue
            t = o.read_typetree(); e = t['m_ExternalResources']
            out[t['m_Name']] = (e['m_Source'], int(e['m_Offset']), int(e['m_Size']))
    return out


def frames(mp4):
    """The video's frame count: the sample count in its one track's stsz box."""
    data = mp4.read_bytes(); at = data.find(b'stsz', data.find(b'moov'))
    if at < 0: sys.exit(f'{mp4}: not an MP4 this tool can read')
    return int.from_bytes(data[at + 12:at + 16], 'big')


def main(game, converted, out):
    table = clips(converted)
    if not table: sys.exit('no VideoClips in ' + str(converted))
    make(game, table, out)


def make(game, table, out):
    """Makes the clips of `table` (as clips() gives it; convert/stage.py reads it from the original data) and clips.json."""
    ff = ffmpeg(); out.mkdir(parents=True, exist_ok=True); (out/'clips').mkdir(exist_ok=True)
    old = json.loads((out/'clips.json').read_text()) if (out/'clips.json').is_file() else {}
    made, entries = 0, {}
    for n, (name, (source, offset, size)) in enumerate(sorted(table.items())):
        print(f'videos {n} of {len(table)}', flush=True)
        if source.endswith('.mp4') or source == 'videos.resource':  # already pointed at ours by an earlier conversion
            source, offset, size = old.get(name, {}).get('original', (None, 0, 0))
            if not source: sys.exit(f'{name}: converted data already points at videos.resource and clips.json has no original')
        mp4 = out/'clips'/f'{name}.mp4'; key = f'{source}:{offset}:{size}:{RECIPE}'
        if not mp4.is_file() or old.get(name, {}).get('key') != key:
            with open(game/source, 'rb') as f: f.seek(offset); data = f.read(size)
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp)/'in.mp4'; src.write_bytes(data); part = Path(tmp)/'out.mp4'
                p = subprocess.run([str(ff), '-hide_banner', '-v', 'error', '-y', '-i', str(src), *ARGS, str(part)],
                                   capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if p.returncode: sys.exit(f'{name}: ffmpeg failed: {p.stderr[-2000:]}')
                part.replace(mp4)
            made += 1
        entries[name] = {'key': key, 'original': [source, offset, size], 'frames': frames(mp4)}
    total = 0
    for name, e in entries.items():
        size = (out/'clips'/f'{name}.mp4').stat().st_size; total += size
        e.update(source=f'{name}.mp4', offset=0, size=size, width=W, height=H, fps=FPS)
    (out/'clips.json').write_text(json.dumps(entries, indent=1))
    orig = sum(e['original'][2] for e in entries.values())
    print(f'{len(entries)} clips ({made} made now): {total >> 20} MiB (were {orig >> 20} MiB)')


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
