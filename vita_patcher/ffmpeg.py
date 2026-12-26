"""Checking the FFmpeg the patcher downloads (toolchain.TOOLS): it must run and have the encoders the cutscenes need."""
from __future__ import annotations

import subprocess

from . import PatcherError

# H.264 for the cutscenes, as the Vita's decoder takes it.
REQUIRED_ENCODERS = ("libx264",)


def check_ffmpeg(path: str) -> str:
    """Returns FFmpeg's version line, or raises if it can't do the job."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def ask(option: str) -> subprocess.CompletedProcess:
        return subprocess.run([path, "-hide_banner", option], capture_output=True, text=True,
                              errors="replace", stdin=subprocess.DEVNULL, creationflags=flags, timeout=30)

    try:
        version, encoders = ask("-version"), ask("-encoders")
    except (OSError, subprocess.SubprocessError) as exc:
        raise PatcherError(f"Cannot run FFmpeg at {path}: {exc}") from exc
    if version.returncode != 0 or not version.stdout.startswith("ffmpeg"):
        raise PatcherError(f"{path} is not a working FFmpeg")
    missing = [name for name in REQUIRED_ENCODERS if f" {name} " not in encoders.stdout]
    if missing:
        raise PatcherError(f"This FFmpeg lacks the {', '.join(missing)} encoder(s); use a full build")
    return version.stdout.splitlines()[0]
