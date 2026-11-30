#!/usr/bin/env python3
"""Compile pico_wifi_ota/*.py -> dist/pico_wifi_ota/*.mpy via mpy-cross and optionally stage."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "pico_wifi_ota"
DIST_DIR = ROOT / "dist"


def build() -> None:
    mpy_cross = shutil.which("mpy-cross")
    if not mpy_cross:
        sys.exit("Error: mpy-cross not found. Run via `uv run python tools/build.py`.")

    out_pkg = DIST_DIR / "pico_wifi_ota"
    out_pkg.mkdir(parents=True, exist_ok=True)

    py_files = sorted(PKG_DIR.glob("*.py"))
    for src in py_files:
        dst = out_pkg / f"{src.stem}.mpy"
        subprocess.run([mpy_cross, "-O2", "-o", str(dst), str(src)], check=True)
        print(f"  compiled {src.name} -> {dst.relative_to(ROOT)} ({dst.stat().st_size} B)")

    shutil.copy2(ROOT / "boot.py", DIST_DIR / "boot.py")
    print(f"Built {len(py_files)} .mpy modules + boot.py in {DIST_DIR.relative_to(ROOT)}/")


def stage(target: Path) -> None:
    build()
    target = target.resolve()
    lib_pkg = target / "lib" / "pico_wifi_ota"
    lib_pkg.mkdir(parents=True, exist_ok=True)

    for old in list(lib_pkg.glob("*.mpy")) + list(lib_pkg.glob("*.py")):
        old.unlink()

    for mpy in sorted((DIST_DIR / "pico_wifi_ota").glob("*.mpy")):
        shutil.copy2(mpy, lib_pkg / mpy.name)

    shutil.copy2(DIST_DIR / "boot.py", target / "boot.py")
    print(f"Staged compiled pico_wifi_ota (.mpy) + boot.py -> {target}/")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and stage pico-wifi-ota .mpy modules")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="Compile .py -> .mpy into dist/")
    p_stage = sub.add_parser("stage", help="Build and stage .mpy binaries into <target>/lib/")
    p_stage.add_argument("target", type=Path, help="Target project's pico/ directory")

    args = parser.parse_args()
    if args.cmd == "build":
        build()
    elif args.cmd == "stage":
        stage(args.target)


if __name__ == "__main__":
    main()
