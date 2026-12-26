# Third-party software

This project's own code is [MIT-licensed](LICENSE). It builds on the software below, which keeps its own licences. Full
licence texts for everything in `kit.zip` are in [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt); the same text goes
into every VPK as `licenses.txt`.

## In this repository and in `vita_patcher/kit.zip`

| Software | Used for | Licence |
|---|---|---|
| [Radical](https://github.com/xob0t/radical), © xob0t (modified) | The engine that runs the game | MIT |
| [mrb-radical](https://github.com/xob0t/mrb-radical), © xob0t (adapted) | Basis of `port/code` and `port/convert` | MIT |
| [rubinite-radical](https://github.com/xob0t/rubinite-radical) and [rubinite-vita](https://github.com/xob0t/rubinite-vita), © xob0t (adapted) | Basis of the FMOD bank reader and runtime (`port/fmod`, `port/compat/Fmod*.cs`) | MIT |
| [dn2cpp](https://github.com/takuma-komatsu/dn2cpp), © Takuma Komatsu (modified) | Translates .NET code to C++, and its runtime | MIT |
| [bdwgc](https://github.com/bdwgc/bdwgc) (modified) | Garbage collector | bdwgc licence (MIT-style) |
| [Mono.Cecil](https://github.com/jbevain/cecil), © Jb Evain, Novell | Reads and rewrites .NET assemblies | MIT |
| [tpk_ar](https://github.com/K0lb3/tpk_ar), © K0lb3 | Reads type-tree packages | MIT |
| [Box2D](https://github.com/erincatto/box2d), © Erin Catto | 2D physics | MIT |
| [libogg](https://github.com/xiph/ogg), [libvorbis](https://github.com/xiph/vorbis), © Xiph.Org Foundation | Sound decoding | BSD-3-Clause |
| [LZ4](https://github.com/lz4/lz4), [xxHash](https://github.com/Cyan4973/xxHash), © Yann Collet | Compression, digests | BSD-2-Clause (library files) |
| [Wuffs](https://github.com/google/wuffs), © The Wuffs Authors | PNG decoding | Apache-2.0 (or MIT) |
| [stb](https://github.com/nothings/stb), © Sean Barrett | Image reading and writing | MIT or public domain |
| [bcdec](https://github.com/iOrange/bcdec), © Sergii Kudlai | Texture block decoding | MIT or Unlicense |
| [TLSF](https://github.com/mattconte/tlsf), © Matt Conte | Memory allocator | BSD-3-Clause |
| [zlib](https://zlib.net), © Jean-loup Gailly, Mark Adler | Compression | zlib |

## Bundled in the release executables

Built with [PyInstaller](https://pyinstaller.org) (GPL-2.0-or-later, with an exception that lets programs built with it
use any licence). They include [Python](https://www.python.org) (PSF License 2.0) with the libraries it comes with, among
them [Tcl/Tk](https://www.tcl-lang.org) (Tcl/Tk licence) and [OpenSSL](https://www.openssl.org) (Apache-2.0).

## Downloaded on the player's PC, not distributed here

| Software | Used for | Licence |
|---|---|---|
| [VitaSDK](https://vitasdk.org) | Compiler and Vita libraries; its runtime libraries are linked into the VPK | GCC and binutils: GPL (GCC runtime: with the Runtime Library Exception). Newlib and others: see the package |
| [Zig](https://ziglang.org), © Zig contributors, with [LLVM](https://llvm.org)'s Clang and LLD | Compiles the game's code and links the program | MIT; LLVM: Apache-2.0 with LLVM exceptions |
| [FFmpeg](https://ffmpeg.org) with [x264](https://www.videolan.org/developers/x264.html), [BtbN's build](https://github.com/BtbN/FFmpeg-Builds) | Converts the cutscenes; run as a separate program | GPL |
| [CPython](https://www.python.org), [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | Runs the conversion | PSF-2.0 / see the package |
| [.NET runtime](https://dotnet.microsoft.com) and .NET Standard library, © .NET Foundation and Microsoft | Runs the .NET tools; its class library is compiled into the VPK | MIT source; Microsoft's Windows packages also carry their own terms (`LICENSE.txt` in the package) |
| Unity 6 class libraries, © Unity Technologies | The game's code is compiled against and with them | **Proprietary**, under Unity's terms |
| [UnityPy](https://github.com/K0lb3/UnityPy), © K0lb3 | Reads Unity files | MIT; its type-tree data states no licence, so nothing made from it is included here |
| [NumPy](https://numpy.org) | Texture work | BSD-3-Clause |
| [Pillow](https://python-pillow.org) | Images | MIT-CMU |
| [python-lz4](https://github.com/python-lz4/python-lz4), [Brotli](https://github.com/google/brotli) | Compression | BSD-3-Clause, MIT |
| [texture2ddecoder](https://github.com/K0lb3/texture2ddecoder), [astc-encoder-py](https://github.com/K0lb3/astc-encoder-py), [fmod_toolkit](https://github.com/K0lb3/fmod_toolkit), [pyfmodex](https://github.com/tyrylu/pyfmodex) | UnityPy's dependencies | MIT; `fmod_toolkit` carries FMOD's own library, which is **proprietary** and is not used by the port |
| [archspec](https://github.com/archspec/archspec), [fsspec](https://github.com/fsspec/filesystem_spec), [attrs](https://www.attrs.org) | UnityPy's dependencies | Apache-2.0 or MIT, BSD-3-Clause, MIT |
| [CMake](https://cmake.org), [Ninja](https://ninja-build.org) | Build tools | BSD-3-Clause, Apache-2.0 |

[Vita3K](https://vita3k.org) (GPL-2.0) was used for testing during development. It is not part of the patcher.
