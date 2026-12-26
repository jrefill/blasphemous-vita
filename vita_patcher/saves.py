"""Turns the PC game's saves into the Savegames folder the Vita port reads. The PC saves are only read, never changed.

Both versions write the same data: base64 over JSON. The PC game keeps it in a folder named after the Steam account, the
port has no Steam and reads Savegames itself. Each slot is checked; a damaged one is replaced by the game's own backup.
Unlocked skins, boss rush and achievements come along. Options and key bindings don't: they describe the PC's display and pads."""
from __future__ import annotations

import base64, json, os
from pathlib import Path
from typing import Callable

from . import PatcherError

SLOTS = 3
FOLDER = "Savegames"  # the name the port looks for
VITA = "ux0:data/radical/Blasphemous/"
WINDOWS = "AppData/LocalLow/TheGameKitchen/Blasphemous/Savegames"
PROTON = "compatdata/774361/pfx/drive_c/users/steamuser"  # Steam's Windows folders for the game on Linux, in steamapps


def decode(path):
    """The file's JSON value; ValueError if it is damaged."""
    return json.loads(base64.b64decode(b''.join(path.read_bytes().split()), validate=True).decode('utf-8'))


def encode(value):
    return base64.b64encode(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def write(path, data):
    """Through a temporary file, so that an interrupted copy never leaves half a save."""
    tmp = path.with_name(path.name + '.tmp'); tmp.write_bytes(data); os.replace(tmp, path)


def installed(game_root: Path | None = None) -> list[Path]:
    """The folders the PC game itself saves in, whether there or not."""
    if os.name == 'nt': return [Path(os.environ.get('USERPROFILE') or Path.home())/WINDOWS]
    steam = [game_root.parents[1]] if game_root and len(game_root.parents) > 1 else []
    steam += [Path.home()/d/'steamapps' for d in ('.steam/steam', '.local/share/Steam', '.var/app/com.valvesoftware.Steam/.local/share/Steam')]
    return [s/PROTON/WINDOWS for s in steam]


def holders(root: Path) -> list[Path]:
    """The folders at or below `root` that hold slots, the last played first."""
    files = [f for d in ('', '*/', '*/*/', '*/*/*/') for f in root.glob(d + 'savegame_*.save*') if f.is_file()]
    newest = {}
    for f in files: newest[f.parent] = max(newest.get(f.parent, 0), f.stat().st_mtime)
    return sorted(newest, key=lambda d: (-newest[d], str(d)))


def find(game_root: Path | None = None) -> Path | None:
    """The installed game's saves; of several Steam accounts, the one that played last."""
    for root in installed(game_root):
        if found := holders(root): return found[0]
    return None


def pick(root: Path) -> Path:
    """The one folder at or below a folder the player named."""
    if not root.is_dir(): raise PatcherError(f'No such folder: {root}')
    found = holders(root)
    if not found: raise PatcherError(f'No savegame_N.save files in {root}')
    if len(found) > 1: raise PatcherError('Several save folders; name the one you want:\n' + '\n'.join(f'  {f}' for f in found))
    return found[0]


def read_slot(folder, n):
    """(file bytes, common data, note) of slot n, or None if there is no such slot; ValueError if nothing in it is usable."""
    errors = []
    for name in (f'savegame_{n}.save', f'savegame_{n}.save_backup'):
        path = folder/name
        if not path.is_file(): continue
        try:
            value = decode(path); common = value['commonElements']; state = common['ID_PERSISTENT_MANAGER']
            if not isinstance(value['sceneElements'], dict): raise ValueError('no scene data')
            if state.get('Corrupted'): raise ValueError('the game marked it as corrupted')
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            errors.append(f'{name}: {type(e).__name__}: {e}'); continue
        return b''.join(path.read_bytes().split()), common, f' (from the backup; {errors[0]})' if errors else ''
    if errors: raise ValueError('; '.join(errors))
    return None


def merge(name, old, new):
    """What the Vita has unlocked stays unlocked; its other values win over the PC's."""
    if name == 'local_achievements.data': return old + [a for a in new if a not in old]
    if name == 'app_settings': return {**new, **old, **{k: True for k, v in new.items() if v is True and k.lower().endswith('_unlocked')}}
    courses = dict(old['Data'])  # boss rush: the Vita's scores, and the courses and modes unlocked on either
    for k, c in new['Data'].items():
        mine = courses.get(k); courses[k] = {**mine, 'unlocked': {**c['unlocked'], **{m: u or c['unlocked'].get(m, False) for m, u in mine['unlocked'].items()}}} if mine else c
    return {**old, 'Data': courses}


def read(folder: Path, only=None) -> tuple[list, list[str]]:
    """([(slot, file bytes, common data, note)], [what is wrong with the others]); slots count from 0."""
    slots, bad = [], []
    for n in range(SLOTS) if only is None else only:
        try: slot = read_slot(folder, n)
        except ValueError as e: bad.append(f'slot {n + 1} is damaged and left out: {e}'); continue
        except OSError as e: bad.append(f"slot {n + 1} can't be read: {e}"); continue
        if slot: slots.append((n, *slot))
        elif only is not None: raise PatcherError(f'PC slot {n + 1} is empty')
    return slots, bad


def describe(common: dict) -> str:
    state = common['ID_PERSISTENT_MANAGER']; t = int(state.get('Time', 0))
    return f'{t // 3600}h {t // 60 % 60}m, {state.get("Percent", 0):.1f}%'


def taken(out: Path, slots) -> list[int]:
    """Which of these Vita slots the output folder already has."""
    return [n for n in slots if any((out/f'savegame_{n}.save{s}').exists() for s in ('', '_backup'))]


def convert(source: Path, out: Path, *, pairs=None, overwrite: bool = False, log: Callable[[str], None] = print, check: bool = False) -> bool:
    """Writes the Vita's folder; False if something damaged was left out. `pairs`: (PC slot, Vita slot), counted from 0.
    `out` may be a copy of the Vita's own Savegames: its other slots are kept. With `check`, only looks whether it would work."""
    source, out = source.resolve(), out.resolve()
    if out == source or out in source.parents or any(root in (out, *out.parents) for root in map(Path.resolve, installed())):
        raise PatcherError("The converted saves can't go in the PC game's own save folder.")
    to = dict(pairs) if pairs else {n: n for n in range(SLOTS)}
    if len(to) < len(pairs or to) or len(set(to.values())) < len(to): raise PatcherError('Each PC slot and each Vita slot can be named only once.')
    slots, bad = read(source, list(to) if pairs else None)  # everything is read and checked before anything is written
    if not slots: raise PatcherError('\n'.join(['There is no usable save.', *bad]))
    if not overwrite and (there := taken(out, [to[n] for n, *_ in slots])):
        raise PatcherError(f'{out} already has slot {", ".join(str(n + 1) for n in there)}. Move that folder away first, or use the saves command with --overwrite or --slot.')
    if check: return not bad

    log(f'Reading the saves in {source}')
    for line in bad: log(f'  {line}')
    out.mkdir(parents=True, exist_ok=True)
    for pc, data, common, note in slots:
        # The backup too: one left from another game in this slot would be loaded if the save ever failed to.
        for s in ('', '_backup'):
            (out/f'savegame_{to[pc]}{s}').mkdir(exist_ok=True); write(out/f'savegame_{to[pc]}.save{s}', data)
        log(f'  PC slot {pc + 1} -> Vita slot {to[pc] + 1}: {describe(common)}{note}')
    for name in ('app_settings', 'local_achievements.data', 'BossRushData.config'):
        if not (source/name).is_file() or not (source/name).stat().st_size: continue
        try: value = decode(source/name)
        except ValueError as e: log(f'  {name} is damaged and left out: {e}'); bad.append(name); continue
        data, how = b''.join((source/name).read_bytes().split()), 'copied'
        if (out/name).is_file() and (out/name).stat().st_size:
            try: data, how = encode(merge(name, decode(out/name), value)), 'merged'
            except (ValueError, KeyError, TypeError, AttributeError): how = 'replaced a damaged one'
        write(out/name, data); log(f'  {name}: {how}')
    return not bad
