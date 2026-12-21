#!/usr/bin/env python3
"""Make the game's Japanese voices from the player's own Japanese disc (Drag-On Dragoon, SLPM-65266).

The Japanese disc keeps the voices, the talking portraits' clips, the sound banks and the movies in
archives that hold the same entries as the USA disc's, in the same order: VOICE.BIN for VOICEUC.BIN,
FACE.BIN for FACEUC.BIN, SNDIMAGE.BIN for SNDIMGUC.BIN, MOVIE0JP.BIN and MOVIE1JP.BIN for
MOVIE0UC.BIN and MOVIE1UC.BIN. This copies them to japanese/ beside the game, where the game reads
them instead of the USA files when PS2X_VOICES=japanese. Their movies come with Japanese subtitles;
an overlay of each movie archive puts back the USA disc's English ones (japanese/eng/), and those of
each European language made by tools/languages.py (japanese/<language>/). The movies have the same
number of frames on both discs, so the subtitles keep their timing. Nothing from either disc is
shipped.

Usage:
  python tools/japanese.py --jp DISC.iso         the Japanese disc image (or its extracted folder)
                           [--game iso_extracted] the USA game files
  python tools/japanese.py --subtitles-only      only make the subtitle overlays again (after
                           [--game iso_extracted] adding languages)
"""
import argparse
import json
import os
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpk_unpacker import parse_fpk_header  # noqa: E402
from languages import BUILT, OVERLAY_MAGIC, Archive, write_overlay  # noqa: E402
from setup_game import GAME_DIR, SECTOR, SetupError, read_iso_files  # noqa: E402

JP_ELF = "SLPM_652.66"
# USA file -> the Japanese disc's file with the same entries.
FILES = {
    "VOICEUC.BIN": "VOICE.BIN",
    "FACEUC.BIN": "FACE.BIN",
    "SNDIMGUC.BIN": "SNDIMAGE.BIN",
    "MOVIE0UC.BIN": "MOVIE0JP.BIN",
    "MOVIE1UC.BIN": "MOVIE1JP.BIN",
}
MOVIES = ["MOVIE0UC.BIN", "MOVIE1UC.BIN"]
FOLDER = "japanese"
# Written to japanese/built.json with the disc the files came from. Raise it when files made by an
# older japanese.py are wrong.
BUILDER_VERSION = 1
COPY_CHUNK = 8 * 1024 * 1024


def progress(percent):
    print(f"@progress {int(percent)}", flush=True)


# --- Reading ------------------------------------------------------------------------------------


class Source:
    """A file on the Japanese disc: in an .iso (its first byte there) or in an extracted folder."""

    def __init__(self, path, start, size):
        self.path, self.start, self.size = Path(path), start, size


def disc_files(disc):
    """{name: Source} of the Japanese disc's files this needs."""
    disc = Path(disc)
    names = [JP_ELF] + list(FILES.values())
    if disc.is_dir():
        if not all((disc / name).is_file() for name in names):
            raise SetupError("This folder isn't the extracted Japanese Drakengard disc (Drag-On Dragoon, SLPM-65266).")
        return {name: Source(disc / name, 0, (disc / name).stat().st_size) for name in names}
    found = {name: (first, size) for name, first, size in read_iso_files(disc)}
    if not all(name in found for name in names):
        raise SetupError("This disc isn't the Japanese Drakengard (Drag-On Dragoon, SLPM-65266).")
    return {name: Source(disc, found[name][0] * SECTOR, found[name][1]) for name in names}


def kinds(archive):
    return [e["ext"] for e in archive.info["entries"]]


def check_layout(game, disc):
    """The Japanese archives must hold what the USA program asks the USA ones for, entry for entry."""
    for usa_name, jp_name in FILES.items():
        usa = Archive(game / usa_name)
        jp = Archive(disc[jp_name].path, disc[jp_name].start)
        usa_kinds, jp_kinds = kinds(usa), kinds(jp)
        if usa_name in MOVIES:
            # Subtitle packs are named for their language: 0eng on the USA disc, 0jpn on this one.
            usa_kinds = [k if k != "0eng" else "subtitles" for k in usa_kinds]
            jp_kinds = [k if k != "0jpn" else "subtitles" for k in jp_kinds]
        if usa_kinds != jp_kinds:
            raise SetupError(f"{jp_name} on this disc isn't laid out like {usa_name}: it isn't the Japanese "
                             "Drakengard disc this was made for.")


def copy_files(game, disc, report):
    """Copies the Japanese archives to japanese/, skipping one already there whole."""
    target = game / FOLDER
    target.mkdir(parents=True, exist_ok=True)
    total = sum(disc[name].size for name in FILES.values())
    done = 0
    for name in FILES.values():
        source, out = disc[name], target / name
        if out.is_file() and out.stat().st_size == source.size:
            done += source.size
            report(done / total)
            continue
        print(f"Copying {name} ({source.size / 1e6:.0f} MB)", flush=True)
        partial = out.with_name(name + ".part")
        with open(source.path, "rb") as src, open(partial, "wb") as dst:
            src.seek(source.start)
            left = source.size
            while left:
                chunk = src.read(min(COPY_CHUNK, left))
                if not chunk:
                    raise SetupError(f"{name} on the disc image is shorter than it should be.")
                dst.write(chunk)
                left -= len(chunk)
                done += len(chunk)
                report(done / total)
        os.replace(partial, out)


class OverlayFile:
    """A USA file as the game reads it through a language overlay, as a file object for Archive."""

    def __init__(self, base, overlay):
        self.base = open(base, "rb")
        self.overlay = open(overlay, "rb")
        head = self.overlay.read(28)
        if head[:8] != OVERLAY_MAGIC:
            raise SetupError(f"{overlay} isn't a language overlay.")
        _, self.size, count = struct.unpack_from("<QQI", head, 8)
        self.extents = [struct.unpack("<QQQII", self.overlay.read(32))[:4] for _ in range(count)]
        self.pos = 0

    def seek(self, pos):
        self.pos = pos

    def read(self, length):
        out = bytearray()
        for offset, size, source, kind in self.extents:
            if length <= 0:
                break
            if not offset <= self.pos < offset + size:
                continue
            take = min(length, offset + size - self.pos)
            if kind == 2:
                out += bytes(take)
            else:
                f = self.base if kind == 0 else self.overlay
                f.seek(source + self.pos - offset)
                out += f.read(take)
            self.pos += take
            length -= take
        return bytes(out)

    def fileno(self):
        return self.base.fileno()


def subtitle_archive(game, usa_name, lang):
    """The USA movie archive with `lang`'s subtitles (Archive), or None when that language isn't made."""
    if lang == "eng":
        return Archive(game / usa_name)
    overlay = game / "languages" / lang / (usa_name + ".ovl")
    if not overlay.is_file():
        return None
    archive = Archive.__new__(Archive)
    archive.file = OverlayFile(game / usa_name, overlay)
    archive.start = 0
    archive.head = archive.file.read(0x10000)
    archive.info = parse_fpk_header(archive.head)
    return archive


def make_subtitles(game, report=lambda fraction: None):
    """japanese/<language>/MOVIEnJP.BIN.ovl: the Japanese movie archive with the USA disc's list of
    names (which the program looks its subtitles up in) and the subtitle packs of English and each
    European language made."""
    languages = ["eng"] + [lang for lang in BUILT if (game / "languages" / lang).is_dir()]
    steps = len(languages) * len(MOVIES)
    for done, (lang, usa_name) in enumerate(((lang, name) for lang in languages for name in MOVIES), 1):
        source = subtitle_archive(game, usa_name, lang)
        if source is None:
            continue
        jp_name = FILES[usa_name]
        jp = Archive(game / FOLDER / jp_name)
        replaced = {0: [("data", source.raw(0))]}  # the list of names
        for index, kind in enumerate(kinds(jp)):
            if kind == "0jpn":
                replaced[index] = [("data", source.raw(index))]
        write_overlay(game / FOLDER / lang / (jp_name + ".ovl"), jp, replaced)
        print(f"{lang}: {len(replaced) - 1} subtitle packs in {jp_name}", flush=True)
        report(done / steps)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jp", help="the Japanese disc image (.iso) or its extracted folder")
    parser.add_argument("--game", default=str(GAME_DIR), help="the USA game files")
    parser.add_argument("--subtitles-only", action="store_true", help="only make the subtitle overlays again")
    args = parser.parse_args()
    try:
        game = Path(args.game)
        if args.subtitles_only:
            if not (game / FOLDER / FILES[MOVIES[0]]).is_file():
                return
            make_subtitles(game)
            return
        if not args.jp:
            parser.error("--jp is needed")
        disc = disc_files(args.jp)
        print("Checking the Japanese disc...", flush=True)
        check_layout(game, disc)
        free = shutil.disk_usage(game).free
        needed = sum(disc[name].size for name in FILES.values())
        if free < needed:
            raise SetupError(f"The Japanese voices need about {needed / 1e9:.1f} GB of free space on this drive.")
        copy_files(game, disc, lambda fraction: progress(95 * fraction))
        make_subtitles(game, lambda fraction: progress(95 + 5 * fraction))
        built = {"version": BUILDER_VERSION, "disc": str(Path(args.jp).resolve())}
        (game / FOLDER / "built.json").write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
        print("The Japanese voices are added.", flush=True)
    except SetupError as error:
        print(f"@error {error}", flush=True)
        sys.exit(1)
    except OSError as error:
        print(f"@error {error.strerror or error}: {error.filename or ''}".rstrip(": "), flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
