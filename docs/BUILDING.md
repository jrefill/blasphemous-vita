# How it works, and how to build it

Porting another game? See [FOR_DEVELOPERS.md](FOR_DEVELOPERS.md).

## What happens on the player's PC

`vita_patcher/` is the window and command line (Python standard library only). It carries `kit.zip`: the engine (Radical,
dn2cpp and their libraries) as source and compiled for the Vita, the port's scripts and its .NET tools. It

1. unpacks the kit into a work folder and downloads pinned, hash-checked tools into it (`toolchain.py`, `wheels.json`);
2. runs `port/patch.py` there, which converts the data, rewrites the game's code and translates it to C++, compiles it and
   writes the VPK, the data folder or both. Each step leaves a stamp, so a stopped build goes on from there.

Compiling is most of the time, so `port/engine.py` keeps it short:

- The kit's compiled engine takes the place of the engine's compile steps, if its sources, compiler and options are the
  build's own. If anything differs, the engine is compiled from the kit's source instead; the log says which.
- dn2cpp's 800 or so C++ files are put together into about 220. Every compiler loads the game's precompiled header (900 MB)
  first, so fewer files are less work.
- `port/llvm.py` has Clang compile the game's C++ and LLD link the program, both from Zig's package. The engine stays compiled by GCC, so Clang gets the options that make it
  lay out data as GCC does, and `port/radical/abi.cpp` is compiled with both first to see that they agree. If they don't, or
  Zig is missing, GCC compiles everything; a file Clang refuses twice goes to GCC, one at a time (3.5 GB each); if LLD fails, VitaSDK's ld links. The log
  says so each time. `port/radical/vita-lld.ld` is the memory layout, as LLD cannot read the SDK's own.

## The two halves

*Small VPK + data folder* links the program twice (`port/split.py`): the engine alone, for the VPK, and `game.suprx`, a module with
the game's code and dn2cpp's runtime, for `ux0:data/blasphemous_vita/`. *Data folder only* makes just the second.

- `port/radical/split_engine.c` loads the module before `main()`, and each half gives the other a table of functions. Their names
  are in `port/radical/split.json`. After a change to the engine or dn2cpp that a link complains about, write it again from a
  finished one-file build: `python port/split.py lists <build folder>`.
- The module has no C library of its own: memory, threads and exceptions are the engine's.
- Both carry a number made from the engine's headers, those files and `split.FORMAT`. If it differs, the game shows a message and
  ends. **Raise `FORMAT` when a change leaves an older half unusable without touching a header**, such as a new engine function the
  game's code needs. Every new number means that players need a new VPK *and* a new data folder, so mention it in the release.
- The game's shaders and type data are in the data folder too; `radical-game.txt` in the VPK says where.

FFmpeg is BtbN's GPL build (libx264 for the cutscenes), pinned to a month-end release, which BtbN keeps for about two years;
renew the pin in `toolchain.py` before then.

## Layout

| Folder | What it holds |
|---|---|
| `vita_patcher/` | The patcher, and `kit.zip` |
| `port/` | The converter (`convert/`), code rewriter (`code/`), stand-ins for missing APIs (`compat/`), FMOD reader (`fmod/`), shader translator (`shaders/`), engine patches (`radical/patches/`) |
| `packaging/` | Scripts that make `kit.zip` and the release executables |
| `tests/` | `python -m unittest discover tests` (Python 3.11.4 or newer; one test also needs NumPy) |
| `tools/` | Small inspection scripts used during development |

`port/vita.sh`, `port/rebuild.sh`, `port/vita3k.py` and `port/radical/` are the developer's own build path. They expect a
prepared `.tooling/` and are not needed to use or package the patcher.

## Building the executables

Ready-made ones are on the [Releases page](../../../releases/latest). The patcher's window and command line are one program, made into a single file with PyInstaller. To only run it, nothing has to
be built: `python -m vita_patcher` opens the window from source.

`kit.zip` is in the repository, so it doesn't have to be made first. Each executable has to be built on its own system. The
scripts make a virtual environment under `.tooling/` and install PyInstaller in it, which needs an internet connection the first
time.

**Windows** needs 64-bit Python 3.11.4 or newer with Tkinter (python.org's installer includes it). From the repository's folder:

```
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

`-Python <python.exe>` picks another Python than the one on the PATH.

**Linux** (x86-64) needs Python 3.11.4 or newer with Tkinter, venv and its shared library, and binutils. On Ubuntu 24.04:

```
sudo apt install python3-tk python3-venv binutils libpython3.12t64
sh packaging/build_linux.sh
```

Elsewhere the last package is the `libpython3.X` of your Python. `PYTHON=<python>` picks another Python.

The results are in `packaging/dist/`, after the script has run the program's own self-check:

| System | Program | Release archive |
|---|---|---|
| Windows | `BlasphemousVitaPatcher.exe` | `BlasphemousVitaPatcher-<version>-windows-x64.zip` |
| Linux | `BlasphemousVitaPatcher` | `BlasphemousVitaPatcher-<version>-linux-x86_64.tar.gz` |

The two archives are what goes on the Releases page. `packaging/dist/` is not in the repository. Build both from the same commit,
and raise `__version__` in `vita_patcher/__init__.py` for each release: it is in their names.

After a change to `vita_patcher/` alone, running the script again is enough. After a change to `port/`, rebuild `kit.zip` too:

## Rebuilding kit.zip

Needed after any change to `port/` or to the engine. First recreate the engine's source from upstream:

```
git clone https://github.com/xob0t/radical references/radical
git -C references/radical checkout 9fa10379a416b04748cb43d414a1b518c10c4e03
git -C references/radical apply --whitespace=nowarn ../../port/radical/patches/runtime-blasphemous.patch

git clone https://github.com/takuma-komatsu/dn2cpp references/radical/work/dn2cpp
git -C references/radical/work/dn2cpp checkout abfc70f3d411756154766634ff7270ac769db5d7
git -C references/radical/work/dn2cpp apply --whitespace=nowarn ../../tools/dn2cpp-radical/dn2cpp-radical.patch

git clone https://github.com/xob0t/rubinite-radical references/rubinite-radical
```

`runtime-blasphemous.patch` is every change this port makes to Radical, the dn2cpp patch included. The other files in
`port/radical/patches/` are the individual dn2cpp and tool changes, already part of it.

`packaging/build_kit.py` also reads these, which are not in the repository:

- `.tooling/dotnet` (.NET 8 SDK) and `.tooling/dotnet11` (.NET 11 SDK);
- `.tooling/kit/mono.cecil-0.11.6/Mono.Cecil.dll`, and its NuGet package in `.tooling/kit/nuget-local`;
- `.tooling/cache/fetch`: the libraries Radical's CMake files fetch;
- `.tooling/venv` with `tpk_ar`, `cmake` and `ninja`, and `.tooling/vitasdk`, the snapshot `toolchain.py` pins: they compile the
  engine. That takes about ten minutes, and again only after a change to it (`.tooling/cache/engine` keeps the result);
- `work/unity-runtime/Managed` and `/netstandard`: the class libraries `port/patch.py`'s `unity` step unpacks. They are only
  compiled against, and never go into the kit.

Then:

```
packaging\build_windows.ps1 -RebuildKit
```

`build_kit.py` refuses to finish if a file of the game's, Unity's or Sony's, or a path of this PC, got in. After it, copy
`licenses.txt` from the kit over `THIRD_PARTY_LICENSES.txt`. `packaging/lock_wheels.py` renews the pinned Python packages.
