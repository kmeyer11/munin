"""Build the engine with PyInstaller and put it where the app bundles it.

Run from anywhere: python3 scripts/build-sidecar.py
Output: app/src-tauri/engine/munin-engine[.exe] plus its libraries.

A folder build, not --onefile: one file unpacks itself on every call
(about 1.6 s per analysis on an M4 against 0.2 s for the folder).
Tauri's externalBin only takes single files, so the folder ships as a
bundle resource and the Rust side starts it directly.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
TARGET = ROOT / "app" / "src-tauri" / "engine"


def main() -> int:
    work = ENGINE / "build" / "pyinstaller"
    subprocess.run(
        [
            "uv", "run", "--group", "build", "pyinstaller",
            "--onedir", "--noconfirm", "--clean", "--console",
            "--name", "munin-engine",
            "--distpath", str(work / "dist"),
            "--workpath", str(work / "work"),
            "--specpath", str(work),
            # Fonts and the paper logo for the PDF report.
            "--collect-data", "munin_engine",
            # pillow-heif ships native libheif; its hook alone misses the plugin data.
            "--collect-all", "pillow_heif",
            str(ENGINE / "sidecar.py"),
        ],
        cwd=ENGINE,
        check=True,
    )
    shutil.rmtree(TARGET, ignore_errors=True)
    shutil.copytree(work / "dist" / "munin-engine", TARGET, symlinks=True)
    print(f"engine: {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
