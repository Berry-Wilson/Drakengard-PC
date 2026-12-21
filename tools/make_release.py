#!/usr/bin/env python3
"""Build the player's zip: the launcher, the renderer (PCSX2's GS, built) and the sources and tools setup
needs. The only thing from the game in it is the crest used as the launcher's icon.

The fork in external/PS2Recomp is taken at its HEAD commit. The zip is refused if any file derived from
the game is found in it.

Usage: python tools/make_release.py --version v1.6.0 [--allow-dirty] [--name DrakengardPC-x.y] [--no-zip]
Build the launcher with llvm-mingw first (see launcher/README.md), and the renderer into the runner's pcsx2-gs folder
(see external/PS2Recomp/ps2xRuntime/pcsx2-gs/README.md).
"""
import argparse
import datetime
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from setup_game import GAME_ICON, PACKAGED_RENDERER, RENDERER_DIR, TOOLS  # noqa: E402

DIST = ROOT / "out" / "dist"
FORK = ROOT / "external" / "PS2Recomp"
LAUNCHER_BUILD = ROOT / "launcher" / "out" / "build-mingw"
PYTHON_VERSION = "3.12.10"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"

# What the package takes from this repository is read from git, so a new source file or setup script
# is in the next package without a list to keep: everything tracked in these folders, and these files.
PROJECT_FOLDERS = ("src/", "recomp/", "tools/")
PROJECT_FILES = ("LICENSE", "tools/settings.json")
# Tools for working on the project, which setup doesn't run.
DEVELOPER_ONLY = ("tools/testing/", "tools/make_release.py", "tools/make_launcher_icon.py", "tools/check_settings.py",
                  "tools/build_launcher.py",
                  "tools/elf_analyzer.py")
# FetchContent names, taken from setup's build (out/build-game/_deps); setup_game.py passes deps/<name> as FETCHCONTENT_SOURCE_DIR_<NAME>.
DEPENDENCIES = ["elfio", "fmt", "imgui", "libdwarf", "nlohmann_json", "rabbitizer", "raylib", "sdl3", "toml11", "zstd"]
# Folders setup's build never reads: tests (some hold foreign ELFs), samples, documentation, other
# platforms' projects and single-file copies. Checked by a full setup from a package without them.
SKIP_IN_EVERY_DEPENDENCY = (".github", ".vscode", "tests", "test", "fuzz", "benchmarks")
SKIP_IN_DEPENDENCY = {
    "elfio": ("doc", "examples"),
    "fmt": ("doc",),
    "imgui": ("docs", "examples"),
    "libdwarf": ("bugxml",),  # its doc folder is part of its CMake build
    "nlohmann_json": ("docs", "single_include", "tools"),
    "rabbitizer": ("docs", "rabbitizer", "rust"),  # "rabbitizer" is its Python module
    "raylib": ("examples", "logo", "parser", "projects"),
    "sdl3": ("VisualC", "VisualC-GDK", "Xcode", "android-project", "docs", "examples", "wayland-protocols"),
    "toml11": ("docs", "examples", "single_include"),
    "zstd": ("contrib", "doc", "examples", "zlibWrapper"),
}
# The same for the fork: its tests, its editor and its ports.
SKIP_IN_FORK = (".github", "android", "ps2xStudio", "ps2xTest", "vita")

PLAYER_README = """Drakengard PC (work in progress)
================================

You need your own Drakengard disc image (USA, SLUS-20732, .iso). No game files are included; the
launcher's icon is the game's crest.

1. Unzip this folder to a short path, such as C:\\Games\\Drakengard.
2. Run drakengard-launcher.exe. Windows may warn about an unknown publisher:
   choose More info > Run anyway.
3. Choose your disc image and press "Set up the game". The game is built on this PC from your disc:
   20 to 60 minutes the first time, about 10 GB of disk space, and internet for the build tools
   (llvm-mingw, CMake and Ninja, about {tools_mb} MB, kept in the toolchain folder).
   With "Delete After Setup" ticked (it is by default), setup then moves the game to the game folder
   and deletes the build tools and build files, about 3 GB. A later update downloads and builds
   them again.
4. Press Play.

Saves are in iso_extracted\\mc0. tools\\settings.json lists every option. If setup fails, setup.log in this folder has the details.

To uninstall, use Uninstall... on the launcher's Game tab. It copies your saves, screenshots and
settings to a folder you choose, then deletes this folder. Build tools you installed yourself
(Visual Studio, Python, Git...) are listed too, unticked, in case you want them gone as well.
"""

NOTICES = """Third-party software in this package
=====================================

Qt 6 (Qt6Core, Qt6Gui, Qt6Widgets and plugins) is used under the GNU LGPL version 3, dynamically linked.
Source: https://download.qt.io/official_releases/qt/ and https://github.com/qt/qtbase

libc++.dll and libunwind.dll beside the launcher are LLVM's C++ runtime from llvm-mingw
(https://github.com/mstorsjo/llvm-mingw), under the Apache License 2.0 with LLVM exceptions.

Python is in python\\ under the Python Software Foundation License (python\\LICENSE.txt).

Microsoft Visual C++ runtime DLLs (in pcsx2-gs\\) are redistributed under the Visual Studio license
terms.

The renderer in pcsx2-gs\\ is PCSX2's GS (https://pcsx2.net), under the GNU GPL version 3 or later; the
text is in LICENSE. pcsx2-gs\\SOURCE.txt says which PCSX2 source it was built from and how to build it.
PCSX2's resources (pcsx2-gs\\resources) come with it. The DLLs beside it are its dependencies, each
under its own license: SDL 3 (zlib), FreeType (FreeType License), HarfBuzz (MIT), libpng (libpng),
libjpeg-turbo (IJG and BSD), libwebp (BSD), LZ4 (BSD), Zstandard (BSD), zlib (zlib), rapidyaml (MIT),
PlutoVG and PlutoSVG (MIT), Shaderc (Apache 2.0) and Microsoft's DirectX Shader Compiler (dxcompiler.dll,
University of Illinois/NCSA and Microsoft's terms).

The sources in deps\\ and external\\ carry their own license files: raylib, Dear ImGui, ELFIO, fmt,
toml11, nlohmann/json, libdwarf, rabbitizer and PS2Recomp.
FFmpeg (LGPL build) is downloaded during setup from https://github.com/System233/ffmpeg-msvc-prebuilt

Setup also downloads the build tools into toolchain\\, each from its official release:
llvm-mingw (https://github.com/mstorsjo/llvm-mingw; LLVM under Apache 2.0 with LLVM exceptions,
mingw-w64 under its own permissive licenses), CMake (https://cmake.org, BSD 3-clause) and Ninja
(https://ninja-build.org, Apache 2.0).

This project: GPL-3.0, see LICENSE.

The launcher's icon is the crest from Drakengard's memory card icon, (C) cavia inc. / Square Enix Co., Ltd.
It isn't covered by the licenses above.
"""

RENDERER_SOURCE = """Where this renderer comes from
==============================

ps2x-gs.dll is PCSX2's GS (graphics) code built as a library, licensed under the GNU GPL version 3 or
later (see LICENSE in the folder above).

Source:
  PCSX2      https://github.com/PCSX2/pcsx2 at commit {commit}
  The DLL    external\\PS2Recomp\\ps2xRuntime\\pcsx2-gs in this package (Ps2xGS.cpp, ps2x_gs_api.h, CMakeLists.txt)

README.md in that folder has the build steps: the three lines to add to PCSX2's root CMakeLists.txt,
build-dependencies-gs.bat for the dependency DLLs here (it names their versions and where each is
downloaded from) and build-ps2x-gs.bat for the DLL. The resources folder is PCSX2's bin\\resources.
"""

GUARD_SUFFIXES = (".iso", ".irx", ".img")
GUARD_FOLDERS = ("recomp/output/", "recomp/batched/", "iso_extracted/", "unpacked/", "mc0/", "analysis/", "input_recordings/")
GUARD_PREFIXES = ("SLUS_", "SCUS_", "SLES_", "vu0_programs", "vu1_programs")
MAX_FILE = 200 * 1024 * 1024


def git(*args, cwd=ROOT):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, check=True).stdout


def copy_tracked(source, target, recurse=False, skip=None):
    args = ["ls-files", "-z"] + (["--recurse-submodules"] if recurse else [])
    for name in git(*args, cwd=source).decode("utf-8").split("\0"):
        path = source / name
        if not name or not path.is_file() or (skip and skip(name)):
            continue
        out = target / name
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, out)


def project_files():
    tracked = git("ls-files", "-z").decode("utf-8").split("\0")
    missing = [name for name in PROJECT_FILES if name not in tracked]
    if missing:
        sys.exit(f"Not in the repository: {', '.join(missing)}")
    return [name for name in tracked
            if name in PROJECT_FILES or (name.startswith(PROJECT_FOLDERS) and not name.startswith(DEVELOPER_ONLY))]


def stage_fork(target):
    head = git("rev-parse", "--short", "HEAD", cwd=FORK).decode().strip()
    dirty = git("status", "--short", cwd=FORK).strip()
    print(f"PS2Recomp at commit {head}" + (" (uncommitted changes in its working tree are NOT included)" if dirty else ""))
    target.mkdir(parents=True)
    archive = git("archive", "--format=tar", "HEAD", "--", ".", *(f":(exclude){name}" for name in SKIP_IN_FORK), cwd=FORK)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")


def stage_dependency(name, target):
    skipped = {folder.lower() for folder in SKIP_IN_EVERY_DEPENDENCY + SKIP_IN_DEPENDENCY.get(name, ())}
    copy_tracked(FORK / "out" / "build-game" / "_deps" / f"{name}-src", target,
                 skip=lambda path: "/" in path and path.split("/")[0].lower() in skipped)


def stage_renderer(target):
    """The renderer as build-ps2x-gs.bat left it beside the runner, without what running it adds."""
    source = FORK / "ps2xRuntime" / "pcsx2-gs"
    dll = RENDERER_DIR / "ps2x-gs.dll"
    commit_file = RENDERER_DIR / "pcsx2-commit.txt"
    if not dll.is_file() or not commit_file.is_file():
        sys.exit(f"The renderer isn't built in {RENDERER_DIR}. Run build-ps2x-gs.bat: see {source / 'README.md'}")
    newer = [p.name for p in (source / "Ps2xGS.cpp", source / "ps2x_gs_api.h", source / "CMakeLists.txt")
             if p.stat().st_mtime > dll.stat().st_mtime]
    if newer:
        sys.exit(f"The renderer is older than its source ({', '.join(newer)}). Run build-ps2x-gs.bat again.")
    commit = commit_file.read_text(encoding="ascii").strip()
    print(f"Renderer: PCSX2 at commit {commit[:9]}")
    # gs-data is what PCSX2 writes while running: logs and shader caches.
    shutil.copytree(RENDERER_DIR, target, ignore=shutil.ignore_patterns("gs-data", "*.pdb", commit_file.name))
    (target / "SOURCE.txt").write_text(RENDERER_SOURCE.format(commit=commit), encoding="utf-8")


def stage_launcher(target):
    """The launcher as windeployqt left it: the exe, its DLLs and Qt's plugin folders, not the build files."""
    if not (LAUNCHER_BUILD / "libc++.dll").is_file():
        sys.exit(f"{LAUNCHER_BUILD} isn't an llvm-mingw build of the launcher: see launcher/README.md")
    for path in LAUNCHER_BUILD.iterdir():
        if path.is_file() and path.suffix.lower() in (".exe", ".dll"):
            shutil.copy2(path, target / path.name)
        elif path.is_dir() and any(path.glob("*.dll")) and all(f.suffix.lower() == ".dll" for f in path.rglob("*") if f.is_file()):
            shutil.copytree(path, target / path.name)


def stage_python(target):
    cache = DIST / f"python-{PYTHON_VERSION}-embed-amd64.zip"
    if not cache.is_file():
        print(f"Downloading {PYTHON_URL}")
        urllib.request.urlretrieve(PYTHON_URL, cache)
    with zipfile.ZipFile(cache) as z:
        z.extractall(target)


def vc_runtime_dlls():
    """Microsoft's C++ runtime DLLs from this PC's Visual Studio, for the renderer."""
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    out = subprocess.run([str(vswhere), "-latest", "-products", "*", "-utf8", "-format", "json"],
                         capture_output=True, encoding="utf-8", errors="replace") if vswhere.is_file() else None
    try:
        install = Path(json.loads(out.stdout)[0]["installationPath"])
    except (AttributeError, ValueError, IndexError, KeyError):
        sys.exit("Visual Studio wasn't found")
    crt = sorted((install / "VC" / "Redist" / "MSVC").glob("*/x64/Microsoft.VC*.CRT"))
    if not crt:
        sys.exit("The Visual C++ redistributable DLLs weren't found")
    return sorted(crt[-1].glob("*.dll"))


def stage_vc_runtime(*targets):
    for dll in vc_runtime_dlls():
        for target in targets:
            shutil.copy2(dll, target / dll.name)


def guard(stage):
    """Lists anything in the package that looks like it came from the disc."""
    problems = []
    for path in stage.rglob("*"):
        if not path.is_file():
            continue
        name = path.relative_to(stage).as_posix()
        if path.suffix.lower() in GUARD_SUFFIXES or path.name.startswith(GUARD_PREFIXES):
            problems.append(f"{name}: named like a disc file or translated game code")
        if name.startswith(GUARD_FOLDERS):
            problems.append(f"{name}: in a generated or game folder")
        size = path.stat().st_size
        if size > MAX_FILE:
            problems.append(f"{name}: over 200 MB")
        with open(path, "rb") as f:
            head = f.read(20)
            if len(head) == 20 and head[:4] == b"\x7fELF" and struct.unpack("<H", head[18:20])[0] == 8:
                problems.append(f"{name}: a MIPS ELF")
            if size > 32774:
                f.seek(32769)
                if f.read(5) == b"CD001":
                    problems.append(f"{name}: an ISO 9660 image")
    return problems


def home_path_patterns():
    """Patterns for this PC's home folder (C:\\Users\\<name>, any case and slash), as ASCII and UTF-16."""
    home = Path.home()
    parent = re.escape(home.parent.name).encode()  # "Users"
    name = re.escape(home.name).encode()
    ascii_pattern = re.compile(rb"(?i)(" + parent + rb"[\\/])" + name + rb"(?=[\\/])")
    wide = lambda text: b"".join(re.escape(bytes([c])) + b"\x00" for c in text)  # noqa: E731
    wide_pattern = re.compile(rb"(?i)(" + wide(home.parent.name.encode()) + rb"(?:\\\x00|/\x00))"
                              + wide(home.name.encode()) + rb"(?=\\\x00|/\x00)")
    return home.name, ascii_pattern, wide_pattern


def scrub_home_paths(stage):
    """Build tools bake source and debug-file paths into binaries (asserts, __FILE__, PDB paths), and they
    hold the user's name. The name is replaced with a placeholder of the same length, so nothing moves."""
    user, ascii_pattern, wide_pattern = home_path_patterns()
    placeholder = ("user" * len(user))[:len(user)].encode()
    wide_placeholder = b"".join(bytes([c]) + b"\x00" for c in placeholder)
    scrubbed = []
    for path in stage.rglob("*"):
        if not path.is_file():
            continue
        data = path.read_bytes()
        new = ascii_pattern.sub(lambda m: m.group(1) + placeholder, data)
        new = wide_pattern.sub(lambda m: m.group(1) + wide_placeholder, new)
        if new != data:
            assert len(new) == len(data)
            path.write_bytes(new)
            scrubbed.append(path.relative_to(stage).as_posix())
    if scrubbed:
        print(f"Removed this PC's home folder from build paths in: {', '.join(scrubbed)}")


def home_path_problems(stage):
    _, ascii_pattern, wide_pattern = home_path_patterns()
    return [f"{path.relative_to(stage).as_posix()}: holds this PC's home folder path"
            for path in stage.rglob("*")
            if path.is_file() and (ascii_pattern.search(data := path.read_bytes()) or wide_pattern.search(data))]


def write_zip(stage, target):
    # A day back, so no file looks newer than the build in any time zone.
    when = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)).timetuple()[:6]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo((Path(stage.name) / path.relative_to(stage)).as_posix(), when)
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(path, "rb") as src, z.open(info, "w", force_zip64=True) as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--allow-dirty", action="store_true", help="package uncommitted project files")
    parser.add_argument("--name", default="DrakengardPC")
    parser.add_argument("--no-zip", action="store_true", help="stop after the folder, for testing")
    parser.add_argument("--version", help="the release's version, such as v1.1.0, the tag it will be published "
                                          "under; written to VERSION.txt, which the launcher compares with "
                                          "GitHub's latest release to offer updates, and shown in its corner. "
                                          "Needed for a zip; only a --no-zip test folder may leave it out")
    args = parser.parse_args()
    if not args.version and not args.no_zip:
        sys.exit("Give the release's version, such as --version v1.6.0. The launcher shows it and compares it "
                 "with GitHub's latest release.")
    if args.version and not re.fullmatch(r"v?\d+(\.\d+)*", args.version):
        sys.exit(f"--version {args.version}: use dotted numbers, such as v1.1.0")

    if not (LAUNCHER_BUILD / "drakengard-launcher.exe").is_file():
        sys.exit("Build the launcher first: see launcher/README.md")
    if not args.allow_dirty and git("status", "--short").strip():
        sys.exit("The project has uncommitted changes. Commit them or pass --allow-dirty.")
    if not GAME_ICON.is_file():
        sys.exit("The launcher's icon is missing. Run tools/make_launcher_icon.py and rebuild the launcher.")
    if GAME_ICON.stat().st_mtime > (LAUNCHER_BUILD / "drakengard-launcher.exe").stat().st_mtime:
        sys.exit("The launcher's icon is newer than its build. Rebuild the launcher.")

    started = time.time()
    DIST.mkdir(parents=True, exist_ok=True)
    stage = DIST / args.name
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()

    stage_launcher(stage)
    for name in project_files():
        out = stage / name
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, out)
    tools_mb = sum(t["size"] for t in TOOLS.values()) // (1024 * 1024)
    (stage / "README.txt").write_text(PLAYER_README.format(tools_mb=tools_mb), encoding="utf-8")
    (stage / "THIRD_PARTY_NOTICES.txt").write_text(NOTICES, encoding="utf-8")
    if args.version:
        (stage / "VERSION.txt").write_text(args.version + "\n", encoding="utf-8")
    else:
        print("No --version: the test folder has no VERSION.txt, so its launcher says Development build.")

    stage_fork(stage / "external" / "PS2Recomp")
    for dep in DEPENDENCIES:
        stage_dependency(dep, stage / "deps" / dep)
    stage_python(stage / "python")
    stage_renderer(stage / PACKAGED_RENDERER.name)
    # Only the renderer is built with Visual Studio; the launcher and the game are built with llvm-mingw.
    stage_vc_runtime(stage / PACKAGED_RENDERER.name)

    problems = guard(stage)
    if problems:
        print("\n".join(problems[:40]))
        sys.exit(f"Refused: {len(problems)} file(s) look like game data or code. No zip was written.")
    print("Checked: no file in the package looks like it came from the game.")

    scrub_home_paths(stage)
    problems = home_path_problems(stage)
    if problems:
        print("\n".join(problems[:40]))
        sys.exit(f"Refused: {len(problems)} file(s) still hold this PC's home folder. No zip was written.")
    print("Checked: no file in the package holds this PC's home folder.")

    if not args.no_zip:
        target = DIST / f"{args.name}-windows.zip"
        write_zip(stage, target)
        print(f"{target} ({target.stat().st_size // (1024 * 1024)} MB)")
    print(f"Done in {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
