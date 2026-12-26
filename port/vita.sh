#!/bin/bash
# Builds Radical for the PS Vita on this PC (Radical's own recipe uses a Linux host over ssh; the CMake steps are the same).
# Usage: vita.sh engine [jobs]   the engine-only probe VPK, to check the engine compiles
#        vita.sh game [jobs]     the game VPK from work/radical/recovered-build/armv7-dn2cpp
# Libraries come only from the local fetch cache: nothing is downloaded here.
set -e; cd "$(dirname "$0")/.."; R=$(cygpath -m "$PWD"); kind=$1; jobs=${2:-3}
export VITASDK=$R/.tooling/vitasdk PATH="$PWD/.tooling/vitasdk/bin:$PWD/.tooling/gcc/mingw64/bin:$PWD/.tooling/venv/Scripts:$PATH"
export CPLUS_INCLUDE_PATH=$R/port/radical/vita-include C_INCLUDE_PATH=$R/port/radical/vita-include  # dlfcn.h
defs=(-DCMAKE_TOOLCHAIN_FILE=$VITASDK/share/vita.toolchain.cmake -DCMAKE_BUILD_TYPE=Release -DFETCHCONTENT_FULLY_DISCONNECTED=ON)
for c in .tooling/cache/fetch/*/; do n=$(basename "$c"); n=${n%-*}; defs+=("-DFETCHCONTENT_SOURCE_DIR_${n^^}=$R/${c%/}"); done
case $kind in
  engine) B=work/vita-engine; defs+=(-DRADICAL_VITA_LTO=${LTO:-OFF});;
  game) B=work/vita-game; defs+=(-DRADICAL_VITA_GAME=$R/work/radical/recovered-build/armv7-dn2cpp -DRADICAL_AOT_BACKEND=dn2cpp
        -DDN2CPP_ROOT=$R/references/radical/work/dn2cpp -DRADICAL_VITA_HEAP_MB=${HEAP_MB:-192} "-DRADICAL_DN2CPP_OPT=${OPT:--O2}"
        -DRADICAL_VITA_LTO=${LTO:-OFF} -DRADICAL_VITA_TEST_CONTROLS=${TEST:-OFF} -DRADICAL_GC_INCREMENTAL=ON -DRADICAL_GC_TIME_SLICE_MS=3);;
  *) sed -n 3,4p "$0"; exit 2;;
esac
if [ $kind = game ]; then  # the game's shaders go into the package beside its code, as Radical's package stage would put them
  P=work/radical/recovered-build/armv7-dn2cpp; rm -rf $P/cg; cp -r work/shaders/cg $P/cg; cp work/shaders/cache/shader-cache.bin $P/  # compiled by port/vita3k.py shaders
  grep -q '^cg_programs' $P/radical-game.txt || echo 'cg_programs app0:cg/cg-programs.txt' >> $P/radical-game.txt
  rm -rf $P/typetrees; mkdir $P/typetrees; cp references/radical/work/typetrees/6000.3.23f1.bin $P/typetrees/  # in the package, so it can't be left off the console
  grep -q '^schemas' $P/radical-game.txt || echo 'schemas app0:typetrees;ux0:radical-data/typetrees' >> $P/radical-game.txt
  grep -q '^env RADICAL_VITA_PAD' $P/radical-game.txt || echo 'env RADICAL_VITA_PAD=ds4' >> $P/radical-game.txt  # Rewired knows a DualShock 4 by this name; Cross jumps; a rear-panel touch starting in a top corner = L2/R2 (held until lifted), after the first button press (RADICAL_VITA_REAR_TRIGGERS=0 turns them off)
  grep -q '^env RUBINITE_FMOD_GAIN' $P/radical-game.txt || echo 'env RUBINITE_FMOD_GAIN=1' >> $P/radical-game.txt  # the FMOD runtime's Vita make-up gain (+10 dB for Rubinite) off: Blasphemous peaks near 0 dBFS already
  grep -q '^env RADICAL_VIDEO_RESERVE' $P/radical-game.txt || echo 'env RADICAL_VIDEO_RESERVE=960x544x1' >> $P/radical-game.txt  # the cutscenes as port/video.py makes them; the decoder's contiguous memory is gone later
  grep -q '^env RADICAL_VITA_PAD_SLOT' $P/radical-game.txt || echo 'env RADICAL_VITA_PAD_SLOT=2' >> $P/radical-game.txt  # the game's InputManager lacks Joy1Axis4/5 (the DS4 triggers), which Rewired reads; joystick 2 has them
fi
mkdir -p $B; cmake -S references/radical -B $B -G Ninja "${defs[@]}" > $B/cmake.log 2>&1 || { tail -30 $B/cmake.log; exit 1; }
ninja -C $B -k 0 -j$jobs > $B/build.log 2>&1 || { grep -E "error|undefined reference|FAILED|multiple definition" $B/build.log | head -60; exit 1; }
if [ $kind = game ]; then  # the bubble, LiveArea and boot splash, cut from the player's own game files
  PYTHONUTF8=1 .tooling/venv/Scripts/python.exe port/livearea.py work/player/Blasphemous_Data work/livearea --vpk $B/radical_vita_game.vpk
  PYTHONUTF8=1 .tooling/venv/Scripts/python.exe port/trophies.py work/player/Blasphemous_Data work/trophies --vpk $B/radical_vita_game.vpk  # the console needs NoTrpDrm for them; without it the game runs on without trophies (RADICAL_TROPHIES=0 turns them off)
fi
ls -la $B/*.vpk $B/eboot.bin
