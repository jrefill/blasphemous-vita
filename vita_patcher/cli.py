from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import PatcherError, __version__


def _slots(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"([1-3])=([1-3])", text)
    if not m:
        raise argparse.ArgumentTypeError(f"{text!r}: give PC slot=Vita slot, each 1 to 3")
    return int(m[1]) - 1, int(m[2]) - 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vita_patcher", description="Turns your own copy of Blasphemous (PC) into a PS Vita package.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("gui", help="open the patcher window (the default with no command)")
    build = commands.add_parser("build", help="build the package")
    build.add_argument("--game", type=Path, required=True, help="the folder with Blasphemous.exe")
    build.add_argument("--output", type=Path, help="VPK file to write (default: blasphemous.vpk in the current folder); with --data-only, the folder to write in")
    kinds = build.add_mutually_exclusive_group()
    kinds.add_argument("--with-data-folder", action="store_true",
                       help="small VPK + data folder: the game goes to a blasphemous_vita folder beside the VPK, to copy into ux0:data/ (default: all in the VPK)")
    kinds.add_argument("--data-only", action="store_true", help="only that folder, when the small VPK is installed already")
    build.add_argument("--work", type=Path, help="work folder; a short path without spaces, on a drive with 13 GB free")
    build.add_argument("--jobs", type=int, default=0, help="compilers to run at once (default: by memory and processors)")
    build.add_argument("--keep-work", action="store_true", help="keep the work folder (tools, converted data) when done")
    build.add_argument("--with-saves", action="store_true", help="also convert the PC game's saves, to a Savegames folder beside the package")
    build.add_argument("--saves-from", type=Path, metavar="FOLDER", help="the same, from this folder instead of the installed game's")
    saves = commands.add_parser("saves", help="only convert the PC game's saves for the Vita, without building anything")
    saves.add_argument("source", nargs="?", type=Path, help="a folder with savegame_N.save files, or one above it (default: the installed game's)")
    saves.add_argument("--game", type=Path, help="the game's folder, to find its saves on Linux when it is in another Steam library")
    saves.add_argument("--output", type=Path, default=Path("Savegames"),
                       help="folder to write (default: Savegames in the current folder); a copy of the Vita's own Savegames keeps its other slots")
    saves.add_argument("--slot", type=_slots, action="append", metavar="PC=VITA", help="only this PC slot, as this Vita slot, such as 1=3; may be repeated")
    saves.add_argument("--overwrite", action="store_true", help="replace slots the output folder already has")
    scan = commands.add_parser("scan", help="check an installation and what a build would use, without downloading anything")
    scan.add_argument("--game", type=Path, required=True)
    commands.add_parser("self-check", help="check that this copy of the patcher is whole")
    return parser


def _console_progress():
    last: list = [None, -1]

    def report(stage: str, done: int, total: int) -> None:
        step = 10 * done // total if total else 0
        if [stage, step] != last:
            print(f"  {stage}" + (f": {done}/{total}" if total else ""), file=sys.stderr, flush=True)
            last[:] = [stage, step]
    return report


def self_check() -> dict:
    import hashlib
    import zipfile
    from . import toolchain
    with zipfile.ZipFile(toolchain.kit_file()) as z:
        files = json.loads(z.read("kit.json"))["files"]
        for name, digest in files.items():
            if hashlib.sha256(z.read(name)).hexdigest() != digest:
                raise PatcherError(f"{name} in this patcher is damaged. Download it again.")
    toolchain._context()
    return {"version": __version__, "kit_files": len(files), "packages": len(toolchain.wheels()), "download_mb": toolchain.download_size() // 10**6}


def _saves(folder: Path | None, game) -> Path:
    from . import saves
    found = saves.pick(folder.resolve()) if folder else saves.find(game.root if game else None)
    if not found:
        raise PatcherError("No saves of the PC game found. Name their folder.")
    return found


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command in (None, "gui"):
        from .gui import run
        return run()
    from . import saves as pc_saves
    from .build import DATA, ONE, SPLIT, Game, build_vpk, default_jobs, default_output, default_work, free_gb
    try:
        if args.command == "self-check":
            result = self_check()
        elif args.command == "saves":
            source = _saves(args.source, Game(args.game) if args.game else None)
            whole = pc_saves.convert(source, args.output, pairs=args.slot, overwrite=args.overwrite, log=lambda line: print(line, file=sys.stderr))
            print(f"Copy this folder to {pc_saves.VITA} on the Vita while the game is closed.", file=sys.stderr)
            result = {"saves": str(args.output.resolve()), "complete": whole}
        else:
            game = Game(args.game)
            if args.command == "scan":
                work = default_work(game)
                result = {"game": str(game.data), "output": str(default_output(game)),
                          "work": str(work), "work_free_gb": round(free_gb(work)), "jobs": default_jobs()}
            else:
                saves = _saves(args.saves_from, game) if args.with_saves or args.saves_from else None
                result = build_vpk(game, args.output or (default_output(game).parent if args.data_only else default_output(game)), args.work or default_work(game),
                                   kind=DATA if args.data_only else SPLIT if args.with_data_folder else ONE,
                                   jobs=args.jobs, keep=args.keep_work, saves=saves,
                                   progress=_console_progress(), log=lambda line: print(line, file=sys.stderr, flush=True))
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except PatcherError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Stopped. The same command goes on from the last finished step.", file=sys.stderr)
        return 130
