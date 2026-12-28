# For developers (or sloppers)

What we learned porting *Blasphemous* (Unity 2017.4, Mono, 2D, FMOD) to the PS Vita on
[Radical](https://github.com/xob0t/radical), written for whoever does the next game on a similar stack, by hand or with an AI.

It covers what to check first, how each part of the conversion works, which bugs cost the most time and what caused them. To
rebuild *this* port, see [BUILDING.md](BUILDING.md).

> Figures are from this game. Guesses are marked as guesses. Radical
> moves fast: check its current state before you copy a workaround.

## Contents

1. [The stack in one page](#1-the-stack-in-one-page)
2. [Is your game a good candidate?](#2-is-your-game-a-good-candidate)
3. [A sensible order of work](#3-a-sensible-order-of-work)
4. [Converting the data](#4-converting-the-data)
5. [Converting the code](#5-converting-the-code)
6. [Ahead-of-time compilation and reflection](#6-ahead-of-time-compilation-and-reflection)
7. [Shaders](#7-shaders)
8. [Textures](#8-textures)
9. [Audio: FMOD Studio](#9-audio-fmod-studio)
10. [Video](#10-video)
11. [Input](#11-input)
12. [Memory](#12-memory)
13. [Loading times](#13-loading-times)
14. [Vita3K is not a Vita](#14-vita3k-is-not-a-vita)
15. [Bugs worth knowing](#15-bugs-worth-knowing)
16. [Debugging and test tools](#16-debugging-and-test-tools)
17. [LiveArea, trophies and saves](#17-livearea-trophies-and-saves)
18. [Shipping it as a patcher](#18-shipping-it-as-a-patcher)
19. [Where to look in this repository](#19-where-to-look-in-this-repository)

## 1. The stack in one page

```
PC game (Unity 2017.4, Mono)
 ├─ data.unity3d ──► port/convert   ──► Unity 6000.3 player files ──► texture pack + one packed file
 ├─ Managed/*.dll ─► port/code      ──► same assemblies, Unity 6 API ─► dn2cpp ─► C++ ─► Clang, LLD ─► eboot.bin
 ├─ DXBC shaders ──► port/shaders   ──► Cg, compiled on the console by libshacccg
 ├─ FMOD .bank ────► port/fmod      ──► events.json (the audio stays in the banks)
 └─ video ─────────► port/video.py  ──► 960x544 30 fps H.264
```

- **Radical** loads Unity's own data files and reimplements the engine natively (sceGxm on the Vita, D3D11 on Windows). It is
  not Unity, so any Unity behaviour your game relies on may be missing or slightly different.
- **dn2cpp** turns .NET IL into C++. There is no JIT and no interpreter: what isn't compiled in does not exist.
- **We upgrade the game to Unity 6000.3 first**, instead of teaching the engine about 2017.4. The idea and much of the code
  come from [mrb-radical](https://github.com/xob0t/mrb-radical), which did it for Unity 5.3.
- **Everything runs on Windows too.** The same converted game runs in `radical.exe`. That is where most bugs should be found.

Sizes for orientation: `data.unity3d` is over 6 GB unpacked. The Vita data ends at about 740 MB, the VPK at about 550 MB.

## 2. Is your game a good candidate?

Answer these before writing any code. `tools/inventory.py` answers several of them read-only.

| Question | Why it matters |
|---|---|
| Mono or IL2CPP? | Mono ships real IL (`Managed/*.dll`), which can be rewritten and translated. IL2CPP games need their IL recovered first: a much larger job (see Radical's `docs/recovered.md`). |
| Which Unity version? | Decides whether the data must be converted. Look at what Radical supports today. |
| 2D or 3D? | This port only exercised 2D: sprites, Box2D, uGUI, 2D particles. Nothing here tells you how 3D will do. |
| Which middleware? | FMOD, Rewired, PlayMaker, Odin, NodeCanvas, I2, DOTween, TextMeshPro: each has its own trap below. |
| Native plugins? | Every P/Invoke must be stubbed, redirected or reimplemented. Steam and Epic were stubs; FMOD was a large piece of work that xob0t had already done. |
| Does it generate code at run time? | `Reflection.Emit`, `Expression.Compile` and similar cannot work. Is there a reflection fallback? |
| How big are the textures? | The Vita's limit is 4096x4096, and memory is small. Anything larger is halved unless you repack it. |
| Which shaders? | Shader model 4 sprite shaders translate well. Grab passes don't, and compute or geometry shaders are not handled here. |

## 3. A sensible order of work

What worked, and what we would do earlier next time:

1. **Inventory** the classes, scripts, shaders, textures and P/Invokes.
2. **Convert the data and read every file back.** The converter must fail loudly, never guess.
3. **Rewrite the assemblies** until no reference is left unresolved.
4. **Title screen on the PC**, then one gameplay room on the PC. Use scripted input and a fixed time step from day one.
5. **The same in Vita3K**, then **on a real console as early as possible.** Our first console boot was a black screen, and
   later tests kept finding bugs that Vita3K cannot show.
6. **Audio**, then **video**, then **loading times**, then extras (trophies, LiveArea).
7. **The patcher last**, but keep every step scriptable from the start, with no manual fixes to data. It makes this step small.

Rule of thumb: *PC for logic, Vita3K for "does it start and draw", the console for memory, speed, floats, alignment and files.*

## 4. Converting the data

`port/convert/`. Unity serializes each object by a class layout ("type tree"). Player builds strip those trees, so both the old
and the new layouts come from the type-tree package inside UnityPy.

The method:

1. Read the object with the 2017.4 layout. **It must consume exactly the object's bytes**; anything else is an error.
2. Run a rule for the class, if a match by name can't do it (`migrate.py`).
3. Fit the value to the 6000.3 layout by field name, with checked defaults for new fields (`values.py`, `defaults.json`).
4. Write it, then read it back.

`tools/layout_diff.py` lists the fields that differ between two versions for the classes your game really uses. Start there.

**Rules that a name match does not find** (2017.4 → 6000.3):

| Class | What changed |
|---|---|
| Sprite, Mesh | 8 vertex channels became 14 with a new order, and the format numbers changed |
| AnimationCurve keys | Need weighted-tangent fields: mode 0, weights 1/3 |
| AnimationClip | Discrete (object reference) curves are counted apart from continuous ones |
| Rigidbody, Rigidbody2D | `Drag` → `Damping` |
| 2D colliders | `UsedByComposite` → `CompositeOperation`; the new layer masks must be "all", not 0 |
| 2D joints | `BreakAction` must be 3 (Destroy) to behave as before |
| Renderers | `RenderingLayerMask` must be 1 |
| Material | The keyword string became lists of valid and invalid keywords |
| TimeManager | The fixed time step became a rational number |
| RenderTexture | Colour and depth formats became `GraphicsFormat` numbers |
| PlayableDirector | Exposed reference ids became strings |
| AudioManager | The game had Unity's audio **disabled** because it used FMOD. If you replace FMOD with Unity audio sources, clear the flag, or everything is silently mixed to nothing |

**MonoBehaviours** need the layouts of the game's own scripts. `port/code/Layouts.cs` works them out from the assemblies by
Unity's serialization rules, before and after the rewrite. Two traps: an abstract class has only a 32-byte header, and enum
fields and generic classes are treated differently between versions.

**Memory on the PC.** Loading the whole bundle took 12.3 GB. `archive.py` unpacks only the blocks an object lives in, and brought
the peak to 1.2 GB. Do this early if ordinary players will run your converter.

## 5. Converting the code

`port/code/` is a Mono.Cecil tool driven by one table, [`retarget.json`](../port/code/retarget.json). It rewrites the game's
assemblies so that every reference resolves in Unity 6.

- **Never edit the game's code by hand.** A table of rules can be shipped; modified game assemblies cannot.
- **Every rule must match**, or the run fails. **Every reference must resolve**, or nothing is written.
- **Keep assembly names.** PlayMaker, Rewired and Odin find types by assembly-qualified names stored in the data.
- **Use a compatibility assembly** (`port/compat/`, "BlasCompat") for everything that was removed or changed.

| Kind of rule | Used for |
|---|---|
| `types` | Removed classes (`GUIText`, `MovieTexture`, old networking) → empty stand-ins |
| `members` | A method that changed or misbehaves → a static replacement |
| `fields` | `UIVertex.uv0..3` went from `Vector2` to `Vector4`: reads and writes go through converters |
| `stub_pinvoke` | Steam and Epic: calls that do nothing |
| `redirect_pinvoke` | `fmodstudio` → our C# replacement, by entry point name |
| `calls` | Adds a call at the start of a method, or after a local is set. This is how trophies are hooked in |
| `throw_methods` | Methods that cannot work here and are never needed |
| `odin_types` | Generic types that only the data names (see the next section) |

**uGUI traps.** We kept the game's 2017 `UnityEngine.UI.dll` instead of moving it to Unity 6's.

- The 2017 text generator ended with an extra quad, and 2017's `Text` drops the last four vertices. Unity 6's has no such quad,
  so the last character vanished and empty strings threw. The fix adds four vertices back.
- `new TextGenerator(capacity)` reserves 432 bytes per character. With 134,000 characters of credits that ran out of memory.
  Capacity is only a hint: pass 0. The managed heap went from 131 to 63 MiB.

## 6. Ahead-of-time compilation and reflection

If your game uses Odin, PlayMaker, NodeCanvas, Rewired or FullSerializer, expect to spend real time here. They name types and
members **in the data**, so the compiler can't see that they are used.

- **Keep the game's classes:** `RADICAL_KEEP_APP_REFLECTION=1` keeps every class of the game's own assemblies.
- **Keep the engine classes the data names:** `RADICAL_KEEP_REFLECTION_TYPES=UnityEngine.SpriteRenderer,...`. List base classes
  too: `SpriteRenderer.enabled` belongs to `Renderer`.
- **Generic instantiations must be named somewhere.** Odin calls `MakeGenericType` at run time. `OdinRoots.cs` adds a method that
  is never called, but mentions every formatter the data needs. Struct fields need a boxed form too.
- **Turn off code generation.** Odin's `EmitUtilities.CanEmit` returns false and its getters and setters use reflection.
- **Precompute type scans.** Odin's `FormatterLocator` looks at every type of every assembly at start. Its answer never
  changes, so it is worked out at build time and written in as two dictionaries.
- **`AppDomain.GetAssemblies()` was empty** and `Enum.GetValues` returned `object[]`. Libraries that cast or search the result
  need replacements (`port/compat/Misc.cs`).
- **UnityEvents** in scenes name their targets as strings. Radical's `persistent_calls.py` scans the data for them.

**Type lookup can be your loading time.** `Assembly.GetType(name)` walked the whole registry on every call, and some rooms
stalled for 30 to 63 seconds on the console. A sorted index of names fixed it. If loads are absurdly slow, look here first.

**Alignment.** `ReadOnlySpan<double>` over constant data is read in place. dn2cpp emitted those tables as plain bytes, and
`Math.Round(x, 2)` crashed on the console because `VLDR` faults on an address that isn't a multiple of 4. The tables now have
`alignas(8)`.

## 7. Shaders

`port/shaders/`. The PC build keeps the game's DXBC. The Vita needs Cg, which `libshacccg.suprx` compiles on the console.

1. `extract.py` collects every DXBC program with its keywords and bindings.
2. `disasm.py` disassembles it on any system, so the patcher doesn't need Windows' `d3dcompiler`.
3. `translate.py` writes Cg.
4. **Each translation is checked**: the Cg is compiled back to Direct3D code, and both programs are run on the same random inputs
   by the small interpreter in `dxbc.py`. This caught mistakes no screenshot would have.

Worth knowing:

- **Precision:** colour arithmetic can be `half`. Texture coordinates, positions and anything from `_Time` must stay `float`.
- **Reading the screen while drawing** isn't possible. The one shader that did so got a constant instead.
- **All constants are floats** in our Vita programs. An integer's bits read as a denormal, which is zero.
- **When a material lists the same property as a float and a colour**, use the type the shader declares. We used the wrong one, and
  enemies flashed orange when hit.
- **Precompiled shaders are compiled game code.** Radical can put them into the VPK for your own builds. A patcher can't ship them, so
  here the console compiles each shader itself.

## 8. Textures

`port/texpack.py` writes Radical's texture substitution pack.

- **Try palettes first.** Pixel art often has 256 colours or fewer per sheet. An 8-bit palette is then *lossless* at a quarter of
  the size of RGBA32. Use lossy formats only for what is left.
- **Repack sheets over 4096 pixels** instead of letting them be halved. `convert/sheets.py` cuts out each frame's own rectangle,
  packs them again, and splits a sheet where its frames together have more than 256 colours. Five boss sheets: the Vita data
  went from 1298 to 739 MB, with identical pixels.
- **Leave palette textures alone.** This game stores character palettes as textures that shaders read. Repacking or recolouring those
  breaks skins.
- **Strip the original pixels** from the data once the pack holds them (`port/stage_vita.py`).

**Seams between tiles** had two separate causes, both only visible on the console:

1. An edge exactly on a pixel centre can sample outside its rectangle on GXM. The viewport is moved by 1/16 pixel
   (`RADICAL_GXM_RASTER_NUDGE`).
2. Tiled sprites whose size isn't a whole number of tiles: vertices snap to a 1/16-pixel grid and land on the next atlas row. Tile
   UVs are pulled in by 1/64 texel.

## 9. Audio: FMOD Studio

The port doesn't use FMOD's own library: it reads the banks itself. The runtime comes from
[rubinite-radical](https://github.com/xob0t/rubinite-radical), which targets FMOD 2.x. We adapted it to **1.10**.

- `port/fmod/` reads the banks and writes `events.json`: events, timelines, parameters, buses, snapshots.
- `port/compat/Fmod*.cs` plays them on Unity audio sources. The game's P/Invokes are redirected to it.
- **Sounds are not re-encoded.** Radical decodes the Vorbis data directly from the shipped `.bank` files.

**What differs in 1.10 banks** (format 0x67) from 2.x; details are in the comments in `fmod_bank.py`:

- Several fields are narrower or missing, some records have an extra GUID, and transition conditions are a list that must all hold.
- **The pan effect has 22 parameters**, and number 17 is the 2D/3D blend. We read it wrongly at first, every event became 3D with a
  20-unit range, and sound effects were silent away from the origin.
- **Parameter-sheet instruments carry a start and a length.** Dropping them made 68 events play all their sounds at once: bosses
  struck before their sound cue, and two languages spoke together.

Also:

- **Voice-over** used "programmer sounds": a callback asks for a key, which names a sound in another bank. Keys are exported to
  `keys.txt`.
- **Gain:** the runtime we adapted adds 10 dB on the Vita for a quiet game. Ours was already near full scale, so it is set to 1
  (`RUBINITE_FMOD_GAIN`).
- **Keep decoding off the game's core.** The decoding threads run above the game's priority and pushed it off its core. With the
  game on one core and the engine's other threads on the other two, frames over 25 ms halved in four rooms on the console; the
  average frame rate stayed the same. `RADICAL_VITA_PIN=0` turns it off.
- **Check saved options.** Early builds with silent audio saved a volume of 0, which looked like a bug in later builds.
- Not done here: reverb on effects, 3-band EQ, echo, and 29 transition timelines.

If you port a game with a different FMOD version, dump the chunks first (`port/fmod/dump.py`) and make the reader check that every
chunk is consumed to its last byte.

## 10. Video

The game plays 1920x1080, mostly 60 fps H.264 through Unity's `VideoPlayer`. The hardware decoder can't keep up with that.

- **Re-encode** to 960x544, 30 fps, H.264 Main 3.1, BT.709, **one reference frame and no B-frames**. The exact options are in
  `port/video.py`. Fewer reference frames means less decoder memory.
- **Don't use `sceAvPlayer` in a big game.** It wanted one 14 MiB physically contiguous block. We drive `sceAvcdec` directly with a
  small MP4 reader (`runtime/bindings/video_decoder_vita.cpp`, `mp4_index.h`).
- **Reserve the decoder's memory at boot.** It needs 4864 KiB of contiguous memory for such a clip. 26 MiB were free at boot and
  0 when the first cutscene played. `RADICAL_VIDEO_RESERVE=960x544x1` takes it before the game starts. Until then: black
  cutscenes with sound.
- **Colour order:** the decoder's NV12 is `YVU420P2_CSC1` in GXM's naming. Vita3K doesn't show the difference.

## 11. Input

- **Give the pad a name the input library knows.** Rewired recognises pads by name. `RADICAL_VITA_PAD=ds4` presents the Vita as a
  "Wireless Controller" with a DualShock 4's layout.
- **Missing axes look like dead buttons.** L2 and R2 did nothing because this game's InputManager defines no axes 4 and 5 for
  joystick 1, while joysticks 2 to 9 have all of them. `RADICAL_VITA_PAD_SLOT=2` solved it. `RADICAL_TRACE_AXIS=1` shows which axis names
  the game reads.
- **Rear touch as L2/R2 needs care,** because fingers rest there. A touch must *start* in a top outer corner, it then holds until lifted,
  and it does nothing until a real button was pressed. Otherwise "press any key" skips itself.
- **A PS TV has no rear panel, and its controller's L2 and R2 are not in `sceCtrlPeekBufferPositive`.** Only the calls ending in 2
  report them, with L1 and R1 as separate bits. The first wireless controller is port 1; a handheld without one has only port 0, where
  L and R come back as L1 and R1.
- **Use a large dead zone.** 20% here, rescaled, for worn sticks.

## 12. Memory

The Vita gives an application a few hundred MiB in total, split into pools that don't share.

- **Contiguous memory** runs out first, and only system modules tell you so. Reserve what you need before the game starts.
- **The managed heap** was set to 192 MiB, with incremental collection in 3 ms slices.
- **The C heap** peaked at about 60 of 80 MiB on the console.
- **Look for things loaded and thrown away.** The map assets were parsed again on every reset; keeping them saved seconds.
- **Read sizes on the console,** never in Vita3K.

## 13. Loading times

On the first console build that worked, the main menu took 74 seconds to appear and the first level another 18. What helped:

1. **Fast type lookup** (section 6): some room changes had stalled for 30 to 63 seconds; a normal one then took about 1.5.
2. **Fewer files.** Opening a file cost about **146 ms** in a folder of 3967. `stage_vita.py` packs levels and shared assets into one
   `radical-files.bin`, small files side by side.
3. **Reading sprites in file order.** Entering a level went from 3585 reads (98 MB) to 808 (33 MB).
4. **Not doing work twice:** cached map assets and the precomputed Odin tables.
5. **Hiding the rest behind the splash screens.** Radical shows the game's boot logos while the first scene loads.

Still there: about 0.5 s per room change in `Resources.UnloadUnusedAssets`, and several seconds when entering a new zone, because the game
preloads all of its rooms.

To see where a stall is, map the addresses in the log to code with
`arm-vita-eabi-addr2line -e <work folder>/work/build/radical_vita_game <address>`.

## 14. Vita3K is not a Vita

Vita3K was essential, but each of these passed there and failed on the console:

| On the console | Vita3K |
|---|---|
| Unaligned `VLDR`, `LDRD` and `LDM` fault | Works |
| **Denormal floats become 0** (flush to zero) | Kept, as on the PC |
| `app0:` (the installed package) is **read-only** | Writable |
| Decoder needs 4864 KiB of contiguous memory | Reports 768 KiB |
| Contiguous memory runs out | Doesn't |
| NV12 plane order matters | Both orders look the same |
| Pixel-centre sampling shows tile seams | Not seen |
| Trophy signatures are checked (NoTrpDrm needed) | Not checked |

## 15. Bugs worth knowing

The ones that took longest, because the symptom pointed somewhere else.

| Symptom | Cause | Fix |
|---|---|---|
| Black screen, 60 fps, no crash | The type-tree file was not on the console, so every scene was empty | Ship it in the VPK, and show an error when it's missing |
| Crash after 2523 frames | Unaligned constant table in `Math.Round` | `alignas(8)` |
| Player vanishes after a door, console only | The game casts a ray of length `float.MaxValue`. The hit fraction, 0.4 / 3.4e38, is a denormal: 0 on the Vita, and the game skips hits at fraction 0. The player was placed at y = -3.4e38 | Return at least `FLT_MIN` for a hit at a positive distance |
| Black screen after the title, console only | The game creates a missing folder inside the read-only package and doesn't survive the exception | Ship the folders, with a small file in each |
| Two players drawn at level start | `FindWithTag` returned a tagged child of the player | Search in activation order, as Unity does |
| Hit flash never ends | `Renderer.material` made a new copy each time instead of returning the renderer's own | Remember which renderer owns the copy |
| Orange hit flash | The same property name stored as float and as colour | The type the shader declares wins |
| Boss attacks sound too early | Parameter-sheet start times dropped (section 9) | Export start and length |
| A prayer fires one orb instead of two, with `ArgumentNullException` | An object cast a ray on the frame it was made, before its `Start` had created the result array. Unity 2017 passes a null array to the engine; Unity 6 throws | `members` rules send the `Physics2D` queries that fill an array to versions that return 0 for null |
| No sound effects | Pan parameters read wrongly (section 9) | Correct indices for 1.10 |
| An NPC walks on the spot for ever, input blocked, no dialogue ([issue 1](https://github.com/jrefill/blasphemous-vita/issues/1)) | iTween turns every int in its arguments into a float, so "walk finished" (`iTweenOnComplete(int)`) was sent with a float. Radical found no method that takes one and said nothing | `SendMessage` converts between int and float, as Unity does |
| Menu dead after a sub-menu | `CanvasGroup` changes were not reported to the UI | Send `OnCanvasGroupChanged` |

## 16. Debugging and test tools

- **Scripted, repeatable runs.** `port/radical/run.py` runs the PC build for a fixed number of frames with a fixed time step, an input
  script and screenshots at chosen frames. `port/vita3k.py` does the same in Vita3K. Both keep test saves apart from real ones.
- **The console log** is `ux0:data/radical-game/<TITLE_ID>/radical.log`. Ask for it with every bug report.
- **Settings without a rebuild:** `radical-game.txt` in the package takes `env NAME=value` lines.
- **The FPS cap** in the video options is the game's own V-sync setting: on is 60, off is 30 (`port/compat/FpsCap.cs`, rule `FpsCap` in
  `Rewriter.cs`). `env RADICAL_VSYNC=1` or `2` in `radical-game.txt` overrides it, whatever the menu says.
  At 30, the wait for a steady frame rate after a load goes by the real clock: neither `smoothDeltaTime` nor `unscaledDeltaTime`
  shows how slow the frames of a loading room are.

| Switch | Use |
|---|---|
| `RADICAL_FIXED_DT`, `RADICAL_INPUT_SCRIPT`, `RADICAL_RENDER_SHOT` | Repeatable runs and screenshots |
| `RADICAL_TRACE_OBJECT=<name>` | Follows one object: position, colliders, renderer on and off |
| `RADICAL_TRACE_FIND`, `RADICAL_TRACE_INPUT`, `RADICAL_TRACE_AXIS`, `RADICAL_TRACE_SPRITES` | Logs lookups, pad, axis names, sprites |
| `RADICAL_AUDIO_LOG=1` | Logs every sound, not just the first 32 |
| `RADICAL_VIDEO_TEST=<clip>,<seconds>,<path prefix>` | Plays one clip alone and saves pictures |
| `RADICAL_TROPHIES_TEST=1` | Logs trophies on the PC |

Several of these are this port's additions and are in `port/radical/patches/runtime-blasphemous.patch`. Radical's own switches are in its
`docs/engine-switches.md` and `docs/run-harness.md`. Its `tools/vita-console/` can also drive a console over Wi-Fi; we did not use it.

**Compare with the real game.** When something looks wrong, check the PC original first.

**When a bug is only on the console,** go through: denormals, alignment, read-only `app0:`, contiguous memory, missing files. That list
explains nearly all of ours.

## 17. LiveArea, trophies and saves

- **LiveArea** pictures are cut from the player's own game (`port/livearea.py`), so none are shipped.
- **Trophies:** `port/trophies.py` builds `TROPHY.TRP` from the game's achievements, icons and languages. Points must add up to between 950
  and 1050. **Never renumber trophies** after release: the console stores progress by number. Unsigned packs need NoTrpDrm.
- Achievements that a loaded save already holds are unlocked on load, so moved saves count.
- **Saves** used the same format on both systems. `vita_patcher/saves.py` mostly drops the Steam ID folder. Check this early: it gives you test
  saves for late areas.

## 18. Shipping it as a patcher

`eboot.bin` and the shaders are compiled from the game's code, so they can't be handed out. The patcher therefore carries only open
source and our scripts, and **compiles on the player's PC**.

- **Pin every download** by size and hash, from its original publisher (`vita_patcher/toolchain.py`). Check how long the publisher
  keeps the file: daily builds disappear.
- **Pin the game version** by hash. Conversion tables are made for one build.
- **Stamp each finished step**, so that a stopped build continues.
- **Refuse to write into the game folder,** and check free disk space before each step.
- **Clean the environment** you pass to child processes. A player's own `PYTHONPATH` or `CXXFLAGS` will break a build.
- **Keep paths short and plain.** The Windows toolchain dislikes long paths and spaces.
- **Scan what you ship.** `packaging/build_kit.py` stops if a file of the game's, Unity's or Sony's, or a path of the build PC, gets into
  the kit.
- **Offer data outside the VPK.** Installing a small VPK and copying a folder is far quicker than reinstalling 550 MB.
- **The game's code can be a file of its own too.** `port/split.py` links the translated C# as a module that the engine loads from
  `ux0:data/`, so one engine VPK serves everyone. Give the module the engine's memory, threads and exceptions rather than a second
  C library, and have both halves carry a version number, so that a mismatch gives a message instead of a crash. It cost us
  about 5 seconds at start-up and no speed in play.
- **Test the finished patcher output on the console,** not just your developer build. Ours differed: it read data from `app0:`, which
  led to the read-only bug above.

## 19. Where to look in this repository

| Path | What | Reuse it? |
|---|---|---|
| `port/convert/` | Data conversion, 2017.4 → 6000.3 | Yes, for other 2017.4 games. Other versions need new rules |
| `port/code/` | Assembly rewriter | Yes. The table is per game |
| `port/compat/Misc.cs`, `Ugui2017.cs` | Fixes for Odin, Rewired, text and uGUI | Mostly |
| `port/compat/Fmod*.cs`, `port/fmod/` | FMOD 1.10 | Yes, for 1.10 games. For 2.x start from rubinite-radical |
| `port/shaders/` | DXBC → Cg, with checks | Yes, for shader model 4 sprite shaders |
| `port/texpack.py`, `convert/sheets.py`, `stage_vita.py` | Textures, big sheets, packed files | Yes. `sheets.py` was only tried on this game's sheets |
| `port/video.py` | Video | Yes |
| `port/trophies.py`, `port/livearea.py`, `vita_patcher/saves.py` | Extras | As examples |
| `port/llvm.py`, `port/radical/abi.cpp`, `vita-lld.ld` | Clang and LLD for the Vita, beside VitaSDK's GCC | Yes, for any dn2cpp game on Radical |
| `port/split.py`, `port/radical/split*` | Engine and game code as two files | Yes, for dn2cpp games on Radical; make the lists again |
| `port/patch.py`, `vita_patcher/`, `packaging/` | The patcher | As a base. Names and steps are this game's |
| `port/radical/patches/` | Our changes to Radical and dn2cpp | See which are upstream by now |

Useful upstream reading: Radical's `docs/` (`game-pack.md`, `vita-game.md`, `vita-shaders.md`, `texture-subst.md`, `vita-gc.md`,
`aot-runtime.md`), and `docs/converter.md` and `docs/upgrade.md` in mrb-radical.

This project's code is [MIT](../LICENSE). Parts come from others: keep their notices ([list](../THIRD_PARTY_NOTICES.md)). If you improve
something general, consider offering it to [Radical](https://github.com/xob0t/radical), without which none of this would exist.
