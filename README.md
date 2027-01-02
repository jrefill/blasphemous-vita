# [HAAIP] Blasphemous for PS Vita: port and patcher

**[HAAIP] = Human-Assisted Artificial Intelligence Programming.** Most of the code and documentation here was written by an
AI (Anthropic's Claude, in Claude Code). A person directed the work, made the decisions and tested the builds on a real
PS Vita.

This tool turns **your own PC copy** of *Blasphemous* (The Game Kitchen, published by Team17) into an installable PS Vita
package. It runs the real game on [Radical](https://github.com/xob0t/radical), an open-source engine that plays Unity games
without Unity.

> **The patcher comes without the game.** It takes the art, sound, levels and code from the copy you choose, and converts them
> on your own computer. Unofficial fan project; please read the [legal notice](DISCLAIMER.md).

**You need your own copy of the game: [buy *Blasphemous* on Steam](https://store.steampowered.com/app/774361/Blasphemous/).**

## Contents

- [Director's Notes](#directors-notes)
- [Tips](#tips)
- [Features of the port](#features-of-the-port)
- [Features of the patcher](#features-of-the-patcher)
- [What you need](#what-you-need)
- [How to use it](#how-to-use-it)
  - [Bringing over PC saves](#bringing-over-pc-saves)
- [Controls](#controls)
- [For developers (or sloppers)](#for-developers-or-sloppers)
- [Licence and legal](#licence-and-legal)
- [Credits](#credits)

## Director's Notes

Hey, the Director here.

This is a port of Blasphemous for the PS Vita. A very nice one if I say so myself, 50ish fps.
It's completely written by Opus 5.5 (and 5.6) under my direction. Even so, it was made possible by Radical from xob0t.

There was a previous attempt by gl00mm that was very limited by the tools at the time, this one is like 99% (config?) the whole game.

It runs great, but it might have a couple of hicks here and there, though.

I would appreciate any Issues with bugs you find out. I tested it, but not that thoroughly.

The patcher is made to be as straight-forward as possible, very user friendly. You can build it from source or download the release.

If you liked the... attention to detail (not to say work, even if it did take a week to slop it up), you can send me some crypto idk. 

## Tips

<div align="center">
  <a href="https://buymeacoffee.com/jrefill">
    <img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="48">
  </a>
</div>
<div><p></p></div>

| Coin | Address |
|---|---|
| Soylana (SOL) | `146DASjG8fNzrCv6f7tXJXppML5Wfu6GDfZGH8e4RJbb` |
| Bitcoin (BTC) | `bc1prfkvf3fr4t7uz46xzd9g3xsnpupe2ydtuxkj3fs6nkghyq6z0e8sga39l4` |
| Ethereum (ETH) | `0xA21d2955Ab19871aB09d75bd8168752b343d523C` |

## Features of the port

- **The real game, compiled for the Vita.** The game's own code is translated to C++ and built as a native Vita program;
- **Sound:** music, effects and voice-over from the game's own FMOD banks, on an open-source replacement for FMOD.
- **Cutscenes:** re-encoded to 960x544 at 30 fps for the Vita's hardware video decoder.
- **Graphics:** shaders translated for the Vita's GPU. Textures are packed for its memory, without loss where a texture has few
  enough colours, and boss sheets too large for the Vita are rearranged at full detail.
- **Shorter loading:** level files are packed into one archive and sprites are read in the order they are stored.
- **FPS cap** in the video options: 60, or a steadier 30.
- **Controls:** the Vita's buttons and sticks, with L2 and R2 on the top outer corners of the rear touch panel
  ([full list](#controls)).
- **45 trophies and a platinum**, made from the game's achievements in the game's languages (needs the NoTrpDrm plugin).
- **LiveArea:** bubble, background and start screen cut from the game's own art.
- **PC saves:** the patcher can convert them for the Vita ([how](#bringing-over-pc-saves)).

## Features of the patcher

- **One program**, with a window or a command line, for Windows and Linux (64-bit).
- **Finds the game** in the usual Steam folders and checks its version before it starts.
- **Three kinds of output:**
  - *One file*: a VPK with everything, about 550 MB.
  - *Small VPK + data folder*: a VPK of about 5 MB with the engine, and a `blasphemous_vita` folder for `ux0:data/` with the
    game. Quicker to install; the game takes about 5 seconds longer to start.
  - *Data folder only*: just that folder, for when the small VPK is already installed.
- **Fetches its own tools** (VitaSDK, Zig, FFmpeg, Python, .NET, Unity's class libraries) from their publishers, about 510 MB.
  Every file is pinned and checked by hash.
- **Picks up where it stopped:** broken downloads and cancelled builds go on from the last finished step.
- **Cleans up:** the work folder is removed at the end unless you keep it for faster rebuilds.

## What you need

- *Blasphemous* for PC, Steam build, installed.
- About 13 GB of free space and an internet connection.
- A PS Vita with HENkaku/Enso and VitaShell, and on it:
  - `ur0:data/libshacccg.suprx`, the Vita's shader compiler. **Without it the game cannot draw.** It is Sony's and is not
    included here.
  - for trophies only, the NoTrpDrm plugin.

## How to use it

1. Download the patcher from the [Releases page](../../releases/latest) and unpack it:
   - **Windows:** `BlasphemousVitaPatcher-<version>-windows-x64.zip`
   - **Linux:** `BlasphemousVitaPatcher-<version>-linux-x86_64.tar.gz`

   Then run `BlasphemousVitaPatcher`. The program isn't signed, so Windows may warn about it the first time.
2. Choose the game folder, the package type and where to save.
3. Press **Build**.
4. Copy the VPK to the Vita and install it with VitaShell. If you made a `blasphemous_vita` folder, copy it into `ux0:data/`,
   in place of any older one.

The small VPK and the data folder have to come from matching versions of the patcher. If they don't match, the game says so when
it starts.

The work folder needs a short path with plain letters and no spaces.

To run it from source instead, use `python -m vita_patcher` in this repository, with Python 3.11.4 or newer (with Tkinter).

Without the window (the downloaded program takes the same commands, in place of `python -m vita_patcher`):

```
python -m vita_patcher scan  --game "<game folder>"
python -m vita_patcher build --game "<game folder>" [--with-data-folder | --data-only] [--with-saves]
```

### Bringing over PC saves

Tick **Also convert my saves for the Vita** before you build. The patcher finds the PC game's saves and puts a `Savegames` folder
beside the VPK. If several Steam accounts have saves, it takes the one that played last.

Then, with the game closed, copy the `Savegames` folder to `ux0:data/radical/Blasphemous/` on the Vita. It replaces saves in the
same slots there, so back those up first. Your PC saves are only read. Unlocked skins, boss rush and achievements come along;
options and key bindings don't.

To convert the saves without building anything:

```
python -m vita_patcher saves [<folder with saves>] [--slot 1=3] [--overwrite]
```

`--slot 1=3` takes only PC slot 1 and makes it slot 3 on the Vita.

## Controls

These are the game's own defaults for a DualShock 4, which is what it takes the Vita for. You can change them in the game's
options.

| Vita | In the game |
|---|---|
| Left stick or D-pad | Move |
| Cross | Jump; skip dialogue |
| Square | Attack |
| Circle | Ranged attack; let go of a ledge |
| Triangle | Interact |
| L | Use a flask |
| R | Parry |
| L2 (rear touch, top left corner) | Use a prayer |
| R2 (rear touch, top right corner) | Dodge |
| Start | Inventory |
| Select | Pause |

With a wireless controller (PS TV, or a plugin on a handheld) L2 and R2 are the controller's own.

## For developers (or sloppers)

- **[docs/FOR_DEVELOPERS.md](docs/FOR_DEVELOPERS.md)**: everything useful we learned, for porting other Unity games with Radical.
- **[docs/BUILDING.md](docs/BUILDING.md)**: how to rebuild and change this port and its patcher, including
  [building the patcher's window from source](docs/BUILDING.md#building-the-executables).

## Licence and legal

- This project's own code: [MIT](LICENSE).
- Other people's software in it: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), with full texts in
  [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
- [Legal notice](DISCLAIMER.md): no affiliation, trademarks, your responsibilities, no warranty.

**Do not share the one-file VPK or the data folder the patcher makes.** They contain the
game, and the licences above do not cover them.

## Credits

**[Radical](https://github.com/xob0t/radical) by [xob0t](https://github.com/xob0t)** is the engine that makes this port
possible. The port also builds on xob0t's [mrb-radical](https://github.com/xob0t/mrb-radical) (the data and code converter),
[rubinite-radical](https://github.com/xob0t/rubinite-radical) and [rubinite-vita](https://github.com/xob0t/rubinite-vita) (the
FMOD replacement). Thank you.

- **[dn2cpp](https://github.com/takuma-komatsu/dn2cpp)** by Takuma Komatsu: turns the game's .NET code into C++.
- **[VitaSDK](https://vitasdk.org)** and its contributors: the open-source Vita toolchain.
- **[Zig](https://ziglang.org)** and **[LLVM](https://llvm.org)** contributors: the compiler and linker for the game's code.
- **[Vita3K](https://vita3k.org)** team: the emulator used for testing.
- **[UnityPy](https://github.com/K0lb3/UnityPy)** and **tpk_ar** by K0lb3, with type-tree data from
  [AssetRipper](https://github.com/AssetRipper)'s TypeTreeDumps: reading Unity's files.
- **[Mono.Cecil](https://github.com/jbevain/cecil)** by Jb Evain: rewriting .NET assemblies.
- **[FFmpeg](https://ffmpeg.org)** and **x264** developers, and **[BtbN](https://github.com/BtbN/FFmpeg-Builds)** for the
  builds: the cutscenes.
- **[bdwgc](https://github.com/bdwgc/bdwgc)** by Hans Boehm, Ivan Maidanski and contributors: garbage collection.
- **Box2D** (Erin Catto), **libogg** and **libvorbis** (Xiph.Org), **LZ4** and **xxHash** (Yann Collet), **Wuffs** (its authors at
  Google and beyond), **stb** (Sean Barrett), **bcdec** (Sergii Kudlai), **TLSF** (Matt Conte) and **zlib** (Jean-loup Gailly,
  Mark Adler).
- **Python**, **PyInstaller**, **python-build-standalone**, **.NET**, **NumPy**, **Pillow**, **CMake** and **Ninja**.
- The authors of **HENkaku/Enso**, **VitaShell** and **NoTrpDrm**, and the PS Vita homebrew community.

And above all **The Game Kitchen**, who made *Blasphemous*, and **Team17**, who published it. If you like it,
[buy the game](https://store.steampowered.com/app/774361/Blasphemous/).
