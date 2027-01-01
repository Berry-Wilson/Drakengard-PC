# Drakengard-PC

Need help or found a problem? [![Join the Discord](https://img.shields.io/badge/Discord-Join%20the%20server-5865F2?logo=discord&logoColor=white)](https://discord.gg/cJaq36Skf3)

A work-in-progress native PC port of **Drakengard** (PS2, USA, SLUS-20732), built by
statically recompiling the original game executable with
[PS2Recomp](https://github.com/ran-j/PS2Recomp).

This repository contains **no game data**. You need your own legally dumped copy of the game.

## Layout

| Path | What it is |
| --- | --- |
| `tools/` | ELF analysis, recomp config generation, VU0/VU1 microcode translation, source packing |
| `tools/testing/` | Replay runs, frame comparison, GIF capture reader, profiler (see its README) |
| `docs/` | Local notes, not committed. `python tools/check_settings.py --write` writes the options list there |
| `input_recordings/` | Recorded pad input, replayed for testing. Local only, ignored by git |
| `recomp/` | `recompile.txt`, the library functions to translate. PS2Recomp's config and function map are generated here from your disc |
| `src/` | Game-specific runtime overrides (translated VU programs are generated here at build time) |
| `launcher/` | Qt desktop launcher for the recompiled game (see its README) |
| `external/` | Submodule: a fork of PS2Recomp, with Drakengard fixes |

## Playing (Windows)

Download the release zip, unzip it to a short path, and run `drakengard-launcher.exe`. It asks for your
disc image and builds the game on your PC from it. See [launcher/README.md](launcher/README.md).

## Building (Windows)

1. Clone with the submodules:
   ```
   git clone --recursive https://github.com/Berry-Wilson/Drakengard-PC.git
   ```

2. Build the game with the same script the launcher runs. It downloads its own build tools
   (llvm-mingw, CMake and Ninja) into `toolchain/`, so it needs only Python, extracts the disc to
   `iso_extracted/` and builds into `external/PS2Recomp/out/build-game`:
   ```
   python tools/setup_game.py run --iso "path\to\Drakengard.iso"
   ```
   The runner ends up at `external/PS2Recomp/out/build-game/ps2xRuntime/ps2EntryRunner.exe`. Once you
   have the launcher's icon (`launcher/res/drakengard.ico`, see [launcher/README.md](launcher/README.md)),
   the game window gets the same icon.
   Setup's last step needs the renderer from step 3: if it isn't there yet, build it and run setup
   again, which skips the steps already done.
3. Build the renderer, PCSX2's GS as `ps2x-gs.dll`, into the runner's `pcsx2-gs` folder
   (`external/PS2Recomp/out/build-game/ps2xRuntime/pcsx2-gs`). It is built from a PCSX2 source tree; see
   [external/PS2Recomp/ps2xRuntime/pcsx2-gs/README.md](external/PS2Recomp/ps2xRuntime/pcsx2-gs/README.md).
   A release's `pcsx2-gs` folder at the top of the clone works too: setup copies it in. The release zip
   has it built already (`tools/make_release.py` packs the one from this step).
4. After changing the code, rebuild with `python tools/setup_game.py build`. The testing tools
   ([tools/testing/README.md](tools/testing/README.md)) and the launcher use this build.

## Options

The launcher's tabs cover the common options. All of them, with their values and defaults, are in
[tools/settings.json](tools/settings.json). Each is an environment variable; without the launcher, put
`NAME=value` lines in `ps2x.ini` in the game's folder, for example:

```
PS2X_ASPECT=16:9
PS2X_PCSX2_UPSCALE=4
```

While playing: F1 shows PCSX2's statistics, F3 shows the game's speed (VSync/s, 60 is full speed), F5
steps the internal resolution, F9 and F10 turn the volume down and up and keep the change for next
time, F11 switches between full screen and a window, F12 saves a screenshot to `screenshots\` in the game's folder.

Japanese voices: with your own Japanese disc (Drag-On Dragoon, SLPM-65266), the launcher's Game tab
adds its voices, sound banks and movies, about 3.5 GB, and Voices picks them. The title screen then
shows the DRAG-ON DRAGOON logo. Text and subtitles stay in the language you chose.

Holding Tab, or both triggers on a controller, speeds the game up (2x by default; the launcher's
Game tab offers 3x, 4x and unlimited) and shows `>>` in the top-left corner. The sound skips while
it is held. Select is Backspace on the keyboard.

F6 saves a save state, F8 loads it and F7 picks the slot (1 to 5). States are kept in `savestates\`
beside the memory card. A state only loads in the build that made it, so after an update use the
memory card. Saving waits for the end of a frame and gives up after two seconds if the game is busy,
for example while a movie plays.

Memory card saves are backed up by themselves to `mc0-backups\` beside the card: when the game
starts and every 15 minutes, if the card has changed, keeping the newest 3. The launcher's Saves tab changes both.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| The window opens but stays black, or the log says `PCSX2's GS did not start` | The renderer DLL, its DLLs or PCSX2's `resources` folder are missing from `pcsx2-gs\` next to the runner (build step 3). Try another graphics API with `PS2X_PCSX2_RENDERER=dx11`. |
| The game runs below 60 VSync/s (F3 shows the counter in the top-left corner) | Lower the internal resolution with F5. Check the runner was built as Release. |
| A movie stutters when it starts or ends | Movies switch to PCSX2's software renderer and back. |
| Something on screen is stretched or misplaced in 16:9 | 16:9 is experimental. Press F12 and report it with the screenshot; 4:3 is unaffected. |
| The game closes with no message | Look for a `crash-*.txt` report in `iso_extracted`, which says what went wrong and where, and at `launch_console.log` in this folder, which the launcher writes. Attach both when reporting it. A few kinds of crash leave no report. |

For checking a change, see [tools/testing/README.md](tools/testing/README.md).

## Credits

- **Berry**: project author.
- **[Claude](https://claude.com/claude-code)** (Anthropic): AI pair programmer. Claude helped write
  and debug this project, including tooling, runtime fixes and repository setup.
  Commits it worked on carry a `Co-Authored-By: Claude` trailer.
- [PS2Recomp](https://github.com/ran-j/PS2Recomp) by ran-j and contributors.
- [PCSX2](https://github.com/PCSX2/pcsx2) by the PCSX2 team: its GS draws the game.

## License

GPL-3.0. See [LICENSE](LICENSE).
