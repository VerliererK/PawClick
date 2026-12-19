"""Build one Windows x64 portable distribution on a native Windows runner."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
ICON = "src/pawclick/assets/icon.ico"
# These backends are selected via importlib at runtime.
BACKENDS = ("pynput.keyboard._win32", "pynput.mouse._win32", "pystray._win32")


def build(builder, work):
    if builder == "nuitka":
        args = [
            "nuitka", "--mode=standalone", "--msvc=latest", "--assume-yes-for-downloads",
            "--enable-plugin=tk-inter", "--windows-console-mode=disable",
            f"--windows-icon-from-ico={ICON}", "--output-filename=PawClick.exe",
            f"--output-dir={work}", "--include-package-data=customtkinter",
            f"--include-data-files={ICON}=pawclick/assets/icon.ico",
            *(f"--include-module={module}" for module in BACKENDS),
        ]
    else:
        args = [
            "PyInstaller", "--onedir", "--windowed", "--name=PawClick",
            f"--icon={ICON}", f"--distpath={work}", f"--specpath={work}",
            f"--workpath={work / 'build'}", "--collect-data=customtkinter",
            f"--add-data={ROOT / ICON}:pawclick/assets",
            *(f"--hidden-import={module}" for module in BACKENDS),
        ]
    subprocess.run([sys.executable, "-m", *args, str(ROOT / "app.py")], cwd=ROOT, check=True)
    # Both tools emit one directory containing the executable and its runtime.
    executable, = work.glob("*/PawClick.exe")
    return executable.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("builder", choices=("nuitka", "pyinstaller"))
    builder = parser.parse_args().builder
    if sys.platform != "win32" or platform.machine().upper() != "AMD64" or sys.maxsize <= 2**32:
        parser.error("Run this build on native Windows x64 with 64-bit Python.")

    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    name = f"PawClick-{builder}-windows-x64"
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        package = build(builder, work)
        scripts = package / "scripts"
        scripts.mkdir()
        shutil.copy2(ROOT / "scripts/auto_click.py", scripts)

        # Smoke-test a relocated copy, outside the source tree, before publishing.
        archive = Path(shutil.make_archive(str(work / name), "zip", package))
        extracted = work / "portable test"
        shutil.unpack_archive(archive, extracted)
        env = os.environ.copy()
        for key in ("PYTHONHOME", "PYTHONPATH", "TCL_LIBRARY", "TK_LIBRARY"):
            env.pop(key, None)
        try:
            subprocess.run(
                [str(extracted / "PawClick.exe"), "--self-test"],
                cwd=work, env=env, check=True, timeout=90,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            log = extracted / "pawclick.log"
            if log.is_file():
                print(log.read_text(encoding="utf-8", errors="replace")[-4000:])
            raise

        output = dist / archive.name
        shutil.copyfile(archive, output)
        print(f"Verified {output.name} ({output.stat().st_size / 2**20:.1f} MiB)")


if __name__ == "__main__":
    main()
