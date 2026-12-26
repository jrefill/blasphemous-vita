#!/bin/bash
# The code half of the build: rewriter tool, retargeted assemblies, player folder, link. Usage: rebuild.sh <Blasphemous_Data> [build.py stages]
set -e; cd "$(dirname "$0")/.."; R=$(cygpath -m $PWD); G="$1"; shift; PY=.tooling/venv/Scripts/python.exe
export PYTHONUTF8=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false DOTNET_CLI_HOME=$R/.tooling/cache/dotnet-home NUGET_PACKAGES=$R/.tooling/cache/nuget
.tooling/dotnet/dotnet.exe build port/code -c Release -o work/code/tool -nologo -p:CecilDll=$R/.tooling/kit/mono.cecil-0.11.6/Mono.Cecil.dll "-p:BaseIntermediateOutputPath=$R/work/code/obj/" > work/code/tool-build.log || { grep error work/code/tool-build.log; exit 1; }
$PY port/code_stage.py "$G/Managed" > work/code/stage.log || { grep -v "^rule" work/code/stage.log | cut -c1-400; exit 1; }
$PY port/player.py "$G" work/player/Blasphemous_Data
$PY port/radical/build.py ${@:-recover repair link} > work/build.txt 2>&1 || { tail -15 work/build.txt | cut -c1-600; exit 1; }
