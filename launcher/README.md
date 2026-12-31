# Drakengard Launcher

A small Qt 6 desktop launcher for the recompiled game. On first run it sets the game up from the
player's disc image. After that it starts `ps2EntryRunner.exe` with the game ELF and the `PS2X_*`
options you pick, and shows the game's output.

## First-run setup

If the runner or the game ELF is missing, the launcher opens its setup page. The player picks an
`.iso`, and the launcher runs [`tools/setup_game.py`](../tools/setup_game.py), which also works by
hand:

1. Checks the disc: `SLUS_207.32` must match the supported version's SHA-256.
2. Extracts the disc to `iso_extracted/`.
3. Downloads its build tools into `toolchain/`, unless they are there already: llvm-mingw (clang),
   CMake and Ninja, about 234 MB, each pinned to a tested version and checked against its SHA-256.
   Nothing is installed in Windows and no administrator rights are needed. Then configures CMake
   into `external/PS2Recomp/out/build-game`.
4. Builds the recompiler.
5. Translates the game's code to C++ in `recomp/` and `src/`.
6. Compiles the runner and puts the renderer (`pcsx2-gs`) beside it.
7. With **Delete After Setup** ticked (the default), copies the runner, its DLLs and `pcsx2-gs` to
   `game\`, then deletes what only setup needs, about 3 GB: `toolchain\`, the build folder and the
   translated code in `recomp\` and `src\`. The sources and Python stay, so setup can run again for
   an update; it then downloads the tools and builds everything from the start. The option isn't
   offered in a git clone, whose build the developer tools use (`--remove-build-files` on the
   command line).

A finished step is skipped when setup runs again, so Stop can be followed by Continue. The log is
in `setup.log`. Apart from the launcher's icon, everything derived from the
game is made on the player's PC.

## Making the player's zip

```bash
python tools/make_release.py --version v1.6.0
```

`--version` is required and must be new for every zip: it is written to `VERSION.txt`, which the
launcher shows in the bottom-right corner beside Play and Stop, and compares with GitHub's latest
release to offer updates. Use the tag the release will be published under. A git clone has no
`VERSION.txt`, so its launcher says "Development build".

This writes `out/dist/DrakengardPC-windows.zip`. It holds the launcher, Python's embeddable
package, the sources setup builds and their dependencies, so the player needs neither git nor
Python. The FFmpeg DLLs are downloaded during setup.

- The script refuses to write the zip if any file looks like game data or translated game code.
- `external/PS2Recomp` is taken at its `HEAD` commit, so uncommitted runtime changes aren't included.
- `--allow-dirty` packages uncommitted project files, which is only for testing.
- The launcher's icon is the game's crest, the one piece of the game's art in the zip. The script
  refuses to run if the icon file is missing or newer than the launcher build.

## Build

The launcher is built with the same tools setup builds the game with: llvm-mingw, CMake and Ninja,
downloaded into `toolchain/`. It needs Qt 6.5 or newer built for llvm-mingw, with qtbase. From the
project root, get the tools, then Qt with [aqtinstall](https://github.com/miurahr/aqtinstall)
(about 140 MB):

```bash
python tools/setup_game.py get-tools
```

```bash
pip install aqtinstall
```

```bash
aqt install-qt windows desktop 6.10.3 win64_llvm_mingw --archives qtbase --outputdir C:/Qt
```

Then build. Qt in another folder is passed with `--qt`, and `--fresh` configures from scratch:

```bash
python tools/build_launcher.py
```

The script puts the toolchain on `PATH`, because Qt's own tools such as `moc` are llvm-mingw programs
too, and builds in `launcher/out/build-mingw`. A Visual Studio build with Qt's `msvc2022_64` still
works for development, but the release script packages only the llvm-mingw build.

To use the game's crest as the icon, run this before configuring (it needs Pillow, and a save
folder in `iso_extracted/mc0`). Git ignores the `.ico`, so make it once on each checkout. Without it
the launcher builds with Windows' default icon:

```bash
python tools/make_launcher_icon.py
```

Setup gives the game window the same icon: it builds the runner with this `.ico`, or, in a release,
with the icon it copies out of `drakengard-launcher.exe`.

The build copies the Qt DLLs and llvm-mingw's `libc++.dll` and `libunwind.dll` next to the exe, so it
runs without Qt or the toolchain on `PATH`. It never builds the game: setup does that.

## Run

```bash
launcher/out/build-mingw/drakengard-launcher.exe
```

Press **Play**. **Stop** asks the game window to close and force-kills it after 3 seconds.

The launcher finds the runner and the game in the project it sits under. The runner is in `game\`
after setup has deleted its build files, and otherwise still in the build. The game is
`iso_extracted/SLUS_207.32`, because the runner does not read `.iso` files. It runs from that
folder, and the `mc0` memory card is found next to it. If either is missing, setup opens.

## Options

| Tab | Controls |
| --- | --- |
| Controls | Keyboard and controller bindings for every PS2 button and stick direction |
| Video | Aspect ratio, window size, full screen, vsync, internal resolution, fog distance, sharpening, renderer, full-height picture |
| Picture | PCSX2's blending, texture filtering, trilinear, dithering and upscaling fixes |
| Sound | Volume and controller vibration |
| Saves | How often the memory card is backed up to `mc0-backups`, and how many backups are kept |
| Game | Fast loading; how fast Speed Up runs (2x, 3x, 4x or unlimited); language, and adding French, German, Italian and Spanish from the player's European disc, and deleting them again; voices, and adding the Japanese voices, movies and title logo from the player's Japanese disc (`tools/japanese.py`, into `japanese\`), and deleting them again. Language files made by an older `tools/languages.py` (`BUILDER_VERSION`, recorded in `languages/built.json`) are made again at start, from the disc recorded there, or from one the player is asked for |
| Log | Game output and the console log file's path |

The game is drawn by PCSX2's GS. F5 steps the internal resolution from 1x to 8x while playing and
shows the new one in the top-left corner; enlarge the window to see the extra detail. F12 saves a
screenshot to `screenshots\` in the game's folder. Every option is described in
[`tools/settings.json`](../tools/settings.json); those without a control on a tab, such as the saves
folder, pad recording or scripted presses, can be added to `ps2x.ini` by hand.

### Controls

The tab shows a controller with a box for each PS2 button, joined to it by a line; the stick
directions are grouped under each stick. Click a box, then press a key or a controller button (or
push a stick or trigger): whichever comes first is bound. Each PS2 button has one input, a key or a
controller input, so the new one replaces whatever the box had. Each input also works one PS2
button: one that another box had is taken off it, and that box is left unbound. Right-click a box to
unbind it; Escape or a second click cancels. Every controller connected counts. F1, F3 and F5 to F12 are kept for
the game; a row under the sticks lists what each does. If a controller was connected after the launcher started, press **Find controllers**.

**Speed Up (Hold)**, beside Start, isn't a PS2 button: holding it runs the game faster. It keeps a key
and a controller input at once (Tab and both triggers by default). To bind two controller inputs held
together, hold the first and press the second; let go of the first alone to bind it by itself. While
both are held, neither works its own PS2 button, so the triggers don't also press L2 and R2.

- **Bind all** goes through every PS2 button and stick direction in turn, lighting up each box and
  binding it to the next key or controller input pressed. **Skip** leaves one as it is; **Stop**,
  Escape, or clicking a box ends the run. Inputs bound so far are kept.
- **Auto Bind** finds the connected controller and binds every PS2 button to it in the standard
  layout, which unbinds the keys. Controller inputs are bound by position (the bottom face button
  is Cross), so that layout suits any controller GLFW knows.
- The stick directions show the controller stick that moves them, from the `[sticks]` section of
  `controls.ini`. A controller stick moves a whole PS2 stick, so binding one of its directions to
  something else, or unbinding it, takes the controller stick off all four.
- With an Xbox, PlayStation or Nintendo controller connected, the boxes use its own button names
  (A, Cross or B for the bottom button). Other controllers get generic names such as "South".
- **Unbind All** removes every key and controller binding at once, after asking. **Restore
  defaults** brings back the default controller layout if a controller is connected, otherwise the
  default keyboard layout (one key per PS2 button).

The picture is `launcher/res/controller.png`, built into the exe as a Qt resource. The file format allows two keys and two controller inputs per PS2 button, and the game reads them
all; without a `controls.ini` it has both the keyboard and the controller layout. The tab shows what
the file holds, and on the first change brings it to one input per button: where a button has both,
it keeps the controller input if a controller is connected, otherwise the key.

Changes are saved at once to `controls.ini` in the game's folder, or to the file `PS2X_CONTROLS`
names in `ps2x.ini`, a readable text file. The game reads the same file. The launcher reads controllers with GLFW 3.4, the same library and version as the game, so
captured buttons mean the same thing in both.

## Where options are kept

The launcher keeps no settings of its own. Each option on the Video, Picture, Sound, Saves and Game tabs is a
`NAME=value` line in `ps2x.ini` in the game's folder (the folder of the game ELF, `iso_extracted\`). It is written as
soon as an option changes, and only options that differ from the game's default get a line. The
game reads the file itself, so the options also apply when it is started without the launcher.
Lines the launcher doesn't know, and comments, are left as they are. The game writes one line itself:
the volume, when F9 or F10 changes it. The launcher shows the new value once the game closes.

- The console log path lasts until the launcher closes.
- `PS2X_*` variables the launcher inherited are removed before the game starts, since they would
  win over `ps2x.ini`. The `[launcher]` line at the top of the log shows the command; the game's `[config]` line says how many options it read from `ps2x.ini`.
- The log view keeps the last 5000 lines. The full output goes to the console log file
  (`launch_console.log` by default), which is rewritten on each start.
- When the game crashes it leaves a `crash-*.txt` in the game's folder, with the reason, the call
  stack and the options in use, and the log names it.

## Uninstalling

Uninstall... on the Game tab removes a release from the PC. It only works in a release folder (one
with `README.txt`, `THIRD_PARTY_NOTICES.txt` and no `.git`), so a developer's checkout can't be
deleted from it. The window lists, with ticks:

- the release folder, with its size;
- what the release used outside it: a saves folder or controls file `ps2x.ini` points elsewhere (the
  saves folder is not ticked, since another copy may share it), and the user's `PS2X_` environment
  variables;
- "Copy the saves, screenshots and settings first", to a folder the player picks (Documents by
  default): the memory card and its backups, `screenshots`, `ps2x.ini` and the controls file;
- build tools installed on their own (Visual Studio, the Visual C++ runtime, Python, Git, CMake...),
  found by `tools/build_tools.ps1 -List`, none ticked.

After a confirmation that names everything to be deleted, the launcher copies the saves (and stops,
deleting nothing, if that fails), then copies `tools/uninstall.ps1` and `tools/build_tools.ps1` to a
folder in Temp with a `plan.json`, starts the first in a console window and closes. A program can't
delete the folder it runs from, so the script waits for the launcher, checks again that the folder
is a release, removes the ticked build tools with administrator rights, then the variables, the
outside files and the folder, for good (not to the Recycle Bin), and says what it couldn't remove.
