Blasphemous - PS Vita patcher
=============================

This tool turns YOUR OWN copy of Blasphemous (PC) into a PS Vita package
(VPK). The tool comes without the game: it takes the pictures, sounds, levels and
code from the game folder you choose, and converts and compiles them on your
computer.

You need
  * Blasphemous for PC, Steam build 20206233, installed.
  * A 64-bit PC with 8 GB of memory, about 13 GB of free space for the work
    folder, and an internet connection for the first build.
  * A PS Vita with HENkaku/Enso and VitaShell, and on it:
      - ur0:data/libshacccg.suprx, the Vita's shader compiler (search for
        "extract libshacccg.suprx" or use the ShaRKBR33D app). Without it the
        game cannot draw.
      - for trophies, the NoTrpDrm plugin. The game runs without it.

Use
  1. Run BlasphemousVitaPatcher (Linux: chmod +x it first).
  2. Pick the game folder, the output and where to save (default:
     blasphemous.vpk in the current folder). Output:
       - One file: one VPK with everything (about 550 MB).
       - Small VPK + data folder: a VPK of about 5 MB with the engine, and
         beside it a blasphemous_vita folder with the game, to copy into
         ux0:data/ on the Vita (so that it becomes ux0:data/blasphemous_vita).
         Quicker to install; the game starts about 5 seconds later.
       - Data folder only: just that folder, for when the small VPK is
         already installed.
  3. Build. The first build downloads its tools (VitaSDK, Zig, FFmpeg,
     Python, .NET and Unity's class libraries, each from its own publisher
     and checked by hash) and compiles the game: about 16
     minutes on a 6-core laptop with 8 GB of memory, longer on slower PCs.
     A build that was stopped goes on from its last finished step.
  4. Copy the VPK to the Vita and install it with VitaShell. If you made a
     blasphemous_vita folder, copy it into ux0:data/, in place of any older
     one. It and the small VPK have to come from matching versions of the
     patcher; if they don't, the game says so when it starts.

PC saves
  Tick "Also convert my saves for the Vita" before you build. A Savegames
  folder is made beside the package. With the game closed, copy it into
  ux0:data/radical/Blasphemous/ on the Vita. It replaces saves in the same
  slots there, so back those up first. Your PC saves are only read.

The work folder needs a short path with plain letters and no spaces. It is
removed when the build is done, unless you choose to keep it.

Controls (the game's defaults; you can change them in its options)
  Left stick, D-pad   Move
  Cross               Jump; skip dialogue; confirm in menus
  Square              Attack
  Circle              Ranged attack; let go of a ledge; back in menus
  Triangle            Interact; an item's lore in the inventory
  L                   Use a flask; previous inventory tab
  R                   Parry; next inventory tab
  L2                  Use a prayer
  R2                  Dodge
  Right stick         Scroll in the inventory
  Start               Inventory
  Select              Pause

  L2 and R2 are the top left and top right corners of the rear touch panel.
  Put a finger down in the corner; it counts as held until you lift it. They
  do nothing until you have pressed a real button once. On a wireless
  controller (PS TV) they are the controller's own L2 and R2.

Command line (same program):
  BlasphemousVitaPatcher build --game "<game folder>" [--with-saves]
                               [--with-data-folder | --data-only]
  BlasphemousVitaPatcher saves        (only converts the saves)
  BlasphemousVitaPatcher --help
