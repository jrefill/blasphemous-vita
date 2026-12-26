#!/usr/bin/env sh
# Builds packaging/dist/BlasphemousVitaPatcher (x86-64 ELF) and a release tarball. Run on Linux.
# Needs python3 (3.11.4+) with Tkinter, venv and its shared library, and binutils (Debian/Ubuntu:
# apt install python3-tk python3-venv binutils libpython3.X, e.g. libpython3.12t64 on Ubuntu 24.04), and vita_patcher/kit.zip,
# which packaging/build_kit.py makes where the port was developed; it is the same file on every system.
set -eu
packaging=$(cd "$(dirname "$0")" && pwd)
root=$(dirname "$packaging")
venv="$root/.tooling/patcher-venv-linux"
python=${PYTHON:-python3}

[ -f "$root/vita_patcher/kit.zip" ] || { echo "Missing vita_patcher/kit.zip: make it with packaging/build_kit.py and copy it here" >&2; exit 1; }
"$python" -c "import tkinter" || { echo "$python has no Tkinter (install python3-tk)" >&2; exit 1; }
# PyInstaller bundles libpython; Debian and Ubuntu ship it apart from python3.
"$python" -c "import ctypes, sysconfig; ctypes.CDLL(sysconfig.get_config_var('INSTSONAME'))" 2> /dev/null ||
    { echo "$python has no shared library $("$python" -c "import sysconfig; print(sysconfig.get_config_var('INSTSONAME'))") (install its libpython3.X package)" >&2; exit 1; }
command -v objdump > /dev/null || { echo "objdump not found (install binutils)" >&2; exit 1; }
[ -x "$venv/bin/python" ] || "$python" -m venv "$venv"
"$venv/bin/python" -m pip install --quiet --disable-pip-version-check "pyinstaller>=6.10"
"$venv/bin/python" -m PyInstaller --noconfirm --clean \
    --distpath "$packaging/dist" --workpath "$packaging/build" "$packaging/blasphemous_vita_patcher.spec"

exe="$packaging/dist/BlasphemousVitaPatcher"
"$exe" self-check > /dev/null
version=$("$venv/bin/python" -c "import sys; sys.path.insert(0, '$root'); import vita_patcher; print(vita_patcher.__version__)")
tarball="$packaging/dist/BlasphemousVitaPatcher-$version-linux-x86_64.tar.gz"
tar -czf "$tarball" -C "$packaging/dist" BlasphemousVitaPatcher -C "$packaging" README-release.txt \
    -C "$root" LICENSE DISCLAIMER.md THIRD_PARTY_NOTICES.md THIRD_PARTY_LICENSES.txt
ls -l "$exe" "$tarball"
