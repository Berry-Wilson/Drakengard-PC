#!/usr/bin/env python3
"""Make the game's French, German, Italian and Spanish text from the player's own PAL disc.

The European disc (SLES-52322) keeps every text file in five languages; the USA disc the port runs
has English only, in the same files at the same places, string for string. This reads the PAL disc's
IMAGE.BIN and writes, for each language, an overlay of the USA IMAGE.BIN: the archive entries that
hold text, rebuilt with that language's files. Movie subtitles work the same way, through overlays of
MOVIE0UC.BIN and MOVIE1UC.BIN. The game reads an overlay in place of the file (PS2X_LANGUAGE), so the
USA disc's files are never changed and nothing from either disc is shipped.

An overlay is small: a rebuilt entry keeps the USA disc's own compressed data, by reference, for
every 256 KB chunk the new text doesn't touch.

Usage:
  python tools/languages.py --pal DISC.iso         the PAL disc image (or its extracted folder)
                            [--game iso_extracted] the USA game files (overlays go in its languages/)
"""
import argparse
import json
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpk_unpacker import decompress_v3a, parse_fpk_header  # noqa: E402
from setup_game import GAME_DIR, SECTOR, SetupError, read_iso_files  # noqa: E402

PAL_ELF = "SLES_523.22"
# The PAL disc's languages, in the order it stores them.
LANGUAGES = ["eng", "fra", "ger", "ita", "spa"]
# Event packs name their text e0000_uk.kps, e0000_fr.kps ... where the USA disc has e0000.kps.
EVENT_SUFFIX = {"eng": "uk", "fra": "fr", "ger": "ge", "ita": "it", "spa": "sp"}
BUILT = ["fra", "ger", "ita", "spa"]
# HUD pictures with a word in them: USA d2d.bin texture -> the PAL d2d.bin texture for each language.
# The PAL game picks each from tables in SLES_523.22 (in brackets), in the order eng, fra, spa, ger, ita.
HUD_PICTURES = {
    0: {"eng": 0, "fra": 0, "spa": 22, "ger": 18, "ita": 41},     # CHAIN, COMBO, CATENA (0x4FB114)
    20: {"eng": 29, "fra": 27, "spa": 24, "ger": 20, "ita": 43},  # the boss marker (0x4FABA8)
    65: {"eng": 79, "fra": 79, "spa": 79, "ger": 21, "ita": 44},  # digits and the ordinal ending (0x4FB128)
}
# Other pictures with words in them: USA entry -> (PAL entry, {USA sub-file: PAL sub-file per language}).
PICTURES = {
    1000: (1000, {  # weapon select: level badges (0x503798, 0x5037E8), NEW (0x503860), IN USE (0x503878)
        285: {"eng": 292, "fra": 307, "spa": 294, "ger": 285, "ita": 309},
        286: {"eng": 293, "fra": 293, "spa": 295, "ger": 293, "ita": 310},
        288: {"eng": 317, "fra": 303, "spa": 296, "ger": 286, "ita": 311},
        289: {"eng": 318, "fra": 304, "spa": 297, "ger": 287, "ita": 312},
        290: {"eng": 319, "fra": 305, "spa": 298, "ger": 288, "ita": 313},
        291: {"eng": 320, "fra": 306, "spa": 299, "ger": 289, "ita": 314},
        301: {"eng": 330, "fra": 330, "spa": 300, "ger": 290, "ita": 315},
        305: {"eng": 334, "fra": 308, "spa": 301, "ger": 291, "ita": 316},
    }),
    1053: (1075, {  # title screen: the press-START line (0x504CE0)
        120: {"eng": 126, "fra": 30, "spa": 29, "ger": 26, "ita": 36},
    }),
}
# Movie subtitles: each movie is followed by nine subtitle packs (mv00.0eng ... on the USA disc, all
# English; mv00.1uk, mv00.2fre, mv00.3ger, mv00.4ita, mv00.5spa ... on the PAL disc). Their timings
# are the same on both discs; only the pictures of the lines differ.
MOVIES = [("MOVIE0UC.BIN", "MOVIE0EU.BIN"), ("MOVIE1UC.BIN", "MOVIE1EU.BIN")]
SUBTITLES = {"fra": "2fre", "ger": "3ger", "ita": "4ita", "spa": "5spa"}
# The chevron marker over bosses: the USA program draws it from a picture of its own (at
# 0x42C0C0); the PAL game from its menu pack, one per language (table at 0x4FA9C0). It is added
# to the USA menu pack as a new last picture, which src/drakengard_text.cpp uses instead.
CHEVRON = {"eng": 30, "fra": 26, "spa": 23, "ger": 19, "ita": 42}
# The popups over a fight (experience and kill counts): the USA program formats them in English; the PAL
# one with a word for the language from a table at 0x3BDB60 in SLES_523.22 (kills words, then exp
# words; eng, eng, fra, spa, ger, ita), through formats at 0x56F520, 0x56F528 and 0x55BCA0. These
# are read from the player's PAL program and added to the USA menu pack after the chevron, as a
# small file src/drakengard_text.cpp reads: WORDS_MAGIC, then the three formats, the kills word
# and the exp word, each ending in a zero byte.
POPUP_WORDS = 0x3BDB60
POPUP_FORMATS = [0x56F520, 0x56F528, 0x55BCA0]
POPUP_LANGUAGE = {"fra": 2, "spa": 3, "ger": 4, "ita": 5}
WORDS_MAGIC = b"PS2XWRDS"
# How an fpk entry stores the kind of a file it holds, for the files added to the menu pack.
ADDED_KINDS = {b"wZIM": 0x7A696D, WORDS_MAGIC[:4]: 0x747874}  # "zim", "txt"
OVERLAY_MAGIC = b"PS2XOVL1"
# Written to languages/built.json with the disc the overlays came from. Raise it when overlays made by
# an older languages.py are wrong, and the launcher makes them again (launcher/src/MainWindow.cpp,
# kLanguagesVersion). 2: the table holds each rebuilt entry's unpacked size (before, German, Italian
# and Spanish overran the buffer the game loads its menu pack into, and Caim wasn't drawn).
BUILDER_VERSION = 2
V3A_CHUNK = 0x40000


# --- Archives -----------------------------------------------------------------------------------


class Archive:
    """A top-level fpk archive (IMAGE.BIN, MOVIE0UC.BIN ...): its entry table and raw entries."""

    def __init__(self, path, start=0):
        self.file = open(path, "rb")
        self.start = start
        self.file.seek(start)
        self.head = self.file.read(0x10000)
        self.info = parse_fpk_header(self.head)
        if not self.info:
            raise SetupError(f"{path} isn't one of the game's archives.")

    def entry_pos(self, index):
        e = self.info["entries"][index]
        return self.info["data_base"] + e["offset"], e["size"]

    def raw(self, index):
        pos, size = self.entry_pos(index)
        self.file.seek(self.start + pos)
        return self.file.read(size)


def unpack(buf):
    """(fpk header info, list of sub-file bytes, list of sub-file names) of an fpk in memory."""
    info = parse_fpk_header(buf)
    if not info:
        return None, [], []
    base = info["data_base"]
    files = [buf[base + e["offset"]:base + e["offset"] + e["size"]] for e in info["entries"]]
    names = []
    if info["entries"] and info["entries"][0]["ext"] == "lst":
        names = [line.strip() for line in files[0].decode("ascii", "replace").splitlines() if line.strip()]
    return info, files, names


def repack_fpk(buf, replacements):
    """The fpk with sub-files replaced and every sub-file laid out again in order, so it grows only
    by what the new files add. The game loads some archives into buffers with little room.
    Replacements numbered from the archive's count on are new files (see ADDED_KINDS), added at the end."""
    words = list(struct.unpack_from("<16I", buf, 0))
    count, align, table, base = words[2], words[3], words[4], words[10]
    entries = [list(struct.unpack_from("<4I", buf, table + i * 16)) for i in range(count)]
    added = sorted(i for i in replacements if i >= count)
    if added:
        if added != list(range(count, count + len(added))) or table + (count + len(added)) * 16 > base:
            raise SetupError("A new file doesn't fit the game's archive.")
        if any(replacements[i][:4] not in ADDED_KINDS for i in added):
            raise SetupError("This kind of file can't be added to the game's archive.")
        entries += [[0, 0, 0, ADDED_KINDS[replacements[i][:4]]] for i in added]
        count += len(added)
        words[2] = count
    out = bytearray(buf[:base])
    pos = 0
    for index in sorted(range(count), key=lambda i: (entries[i][1], i)):
        e = entries[index]
        data = replacements.get(index, buf[base + e[1]:base + e[1] + e[2]])
        pos = -(-pos // align) * align
        out += bytes(base + pos - len(out)) + data
        e[1], e[2] = pos, len(data)
        pos += len(data)
    out += bytes(-len(out) % align)
    words[11] = len(out) - base
    struct.pack_into("<16I", out, 0, *words)
    for i, e in enumerate(entries):
        struct.pack_into("<4I", out, table + i * 16, *e)
    return bytes(out)


def replace_in_fpk(buf, replacements):
    """Returns (new fpk bytes, changed byte ranges) with sub-files replaced: in their own slot when
    they fit, else appended after the data. Every other byte stays where it was."""
    out = bytearray(buf)
    words = list(struct.unpack_from("<16I", buf, 0))
    count, align, table, base = words[2], words[3], words[4], words[10]
    entries = [list(struct.unpack_from("<4I", buf, table + i * 16)) for i in range(count)]
    starts = sorted(e[1] for e in entries)
    end = data_end = words[11]
    changed = [(0, 64), (table, table + count * 16)]
    for index, data in sorted(replacements.items()):
        e = entries[index]
        later = [s for s in starts if s > e[1]]
        room = (later[0] if later else data_end) - e[1]
        if len(data) <= room:
            offset = e[1]
            out[base + offset:base + offset + room] = data + bytes(room - len(data))
        else:
            offset = -(-end // align) * align
            new_end = offset + len(data)
            out[base + end:] = bytes(new_end - end)
            out[base + offset:base + new_end] = data
            end = new_end
        changed.append((base + offset, base + offset + max(len(data), e[2])))
        e[1], e[2] = offset, len(data)
    words[11] = end
    struct.pack_into("<16I", out, 0, *words)
    for i, e in enumerate(entries):
        struct.pack_into("<4I", out, table + i * 16, *e)
    return bytes(out), changed


def lzo_length(out, value, bits, base):
    """Appends an LZO1X instruction's length: `value` in a field of `bits` bits, or, past what the field
    holds, a zero field followed by zero bytes (255 each) and the rest. `base` is the instruction's
    other bits."""
    if value <= (1 << bits) - 1:
        out.append(base | value)
        return
    out.append(base)
    value -= (1 << bits) - 1
    while value > 255:
        out.append(0)
        value -= 255
    out.append(value)


def lzo_compress(data):
    """A compressed LZO1X stream of `data` (greedy matching; any LZO1X decoder reads it). Used where
    the game unpacks an entry in place: that needs the packed data well under the unpacked size."""
    n = len(data)
    out = bytearray()
    last = {}       # 3-byte sequence -> where it last started
    pos = start = 0  # start: the first literal not written yet
    matched = False  # whether the last instruction was a match (so 1-3 literals can ride in it)
    max_len = 264

    def literals(end):
        """Writes data[start:end] before the next match or the end."""
        count = end - start
        if count == 0:
            return
        if not matched and not out:
            if count <= 238:
                out.append(count + 17)
            else:
                lzo_length(out, count - 3, 4, 0)
        elif matched and count <= 3:
            out[match_state] |= count
        else:
            lzo_length(out, count - 3, 4, 0)
        out.extend(data[start:end])

    match_state = 0
    while pos + 3 <= n:
        key = data[pos:pos + 3]
        candidate = last.get(key)
        last[key] = pos
        length = 0
        if candidate is not None and 0 < pos - candidate <= 0xBFFF:
            limit = min(max_len, n - pos)
            length = 3
            while length < limit and data[candidate + length] == data[pos + length]:
                length += 1
        dist = pos - candidate if length else 0
        if length < 3 or (dist > 0x4000 and length < 4):
            pos += 1
            continue
        literals(pos)
        if dist <= 0x800 and length <= 8:
            d = dist - 1
            out.append(((length - 1) << 5) | ((d & 7) << 2))
            match_state = len(out) - 1
            out.append(d >> 3)
        elif dist <= 0x4000:
            d = dist - 1
            lzo_length(out, length - 2, 5, 32)
            match_state = len(out)
            out.append((d & 63) << 2)
            out.append(d >> 6)
        else:
            d = dist - 0x4000
            lzo_length(out, length - 2, 3, 16 | ((d & 0x4000) >> 11))
            match_state = len(out)
            out.append((d & 63) << 2)
            out.append((d >> 6) & 0xFF)
        matched = True
        for p in range(pos + 1, min(pos + length, n - 2)):
            last[data[p:p + 3]] = p
        pos += length
        start = pos
    literals(n)
    out.extend(b"\x11\x00\x00")
    return bytes(out)


def v3a_chunks(raw):
    """[(position in raw, chunk length with its 12-byte header, uncompressed length)] of a V3a stream."""
    count = struct.unpack_from("<I", raw, 24)[0]
    chunks, pos = [], 32
    for _ in range(count):
        size, plain = struct.unpack_from("<2I", raw, pos + 4)
        chunks.append((pos, 12 + size, plain))
        pos += 12 + size
    return chunks


def recompress(raw, plain, changed):
    """The pieces of a V3a stream for `plain`, a changed copy of what `raw` holds: ("base", position
    in raw, length) for every chunk whose bytes didn't change, and ("data", bytes) for the rest."""
    old = v3a_chunks(raw)
    total = (len(plain) + V3A_CHUNK - 1) // V3A_CHUNK
    pieces, body = [], 0
    for i in range(total):
        lo, hi = i * V3A_CHUNK, min(len(plain), (i + 1) * V3A_CHUNK)
        last = i == total - 1
        same = (i < len(old) and old[i][2] == hi - lo and (last == (i == len(old) - 1))
                and not any(a < hi and b > lo for a, b in changed))
        if same:
            pieces.append(("base", old[i][0], old[i][1]))
            body += old[i][1]
        else:
            # Compressed, not stored: the game unpacks an entry in place, from packed data moved to
            # the end of a buffer of the unpacked size plus 2 KB. Stored data is bigger than that.
            packed = lzo_compress(plain[lo:hi])
            chunk = (b"lz0l" if last else b"lz0c") + struct.pack("<2I", len(packed), hi - lo) + packed
            pieces.append(("data", chunk))
            body += len(chunk)
    head = bytearray(raw[:32])
    # The checksums are kept as they were: the game doesn't check them.
    struct.pack_into("<I", head, 8, len(plain))
    struct.pack_into("<I", head, 12, 32 + body)
    struct.pack_into("<I", head, 24, total)
    return [("data", bytes(head))] + pieces


def rebuild_entry(raw, replacements, nested=None):
    """Pieces of a top-level entry with sub-files replaced, or with new bytes if `replacements` is
    bytes. `nested` maps a sub-file index to the replacements inside that sub-file, itself an fpk."""
    if isinstance(replacements, bytes):
        return [("data", replacements)]
    compressed = raw[:4] == b"\x00V3a"
    plain = decompress_v3a(raw) if compressed else raw
    replacements = dict(replacements)
    if nested:
        _, files, _ = unpack(plain)
        for index, inner in nested.items():
            replacements[index] = repack_fpk(files[index], inner)
        # Small archives with a rebuilt archive inside: laid out again, so they keep their size.
        new = repack_fpk(plain, replacements)
        changed = [(0, len(new))]
    else:
        new, changed = replace_in_fpk(plain, replacements)
    if not compressed:
        return [("data", new)]
    return recompress(raw, new, changed)


# --- Overlays -----------------------------------------------------------------------------------


def write_overlay(path, usa, entries):
    """Writes the overlay of the USA archive `usa` (an Archive) in which each top-level entry in
    `entries` (index -> pieces) is replaced; new entries go after the end of the file."""
    base_size = os.fstat(usa.file.fileno()).st_size
    align = usa.info["align"]
    table = bytearray(usa.head[:usa.info["table_off"] + usa.info["count"] * 16])
    extents = []   # (virtual offset, length, 0 = USA file / 1 = overlay data, source offset)
    blob = bytearray()
    end = base_size
    for index, pieces in sorted(entries.items()):
        start = -(-end // align) * align
        pos = start
        for piece in pieces:
            if piece[0] == "base":
                _, src, length = piece
                extents.append((pos, length, 0, usa.entry_pos(index)[0] + src))
            else:
                data = piece[1]
                length = len(data)
                extents.append((pos, length, 1, len(blob)))
                blob += data
            pos += length
        size = pos - start
        struct.pack_into("<2I", table, usa.info["table_off"] + index * 16 + 4, start - usa.info["data_base"], size)
        # For a compressed entry the table's last word is its unpacked size (for the others, its
        # kind or 0). The game sizes the buffer it loads the entry into from it, so it must be the
        # new entry's.
        if pieces[0][0] == "data":
            head = pieces[0][1][:12]
        else:
            usa.file.seek(usa.start + usa.entry_pos(index)[0] + pieces[0][1])
            head = usa.file.read(12)
        if head[:4] == b"\x00V3a":
            struct.pack_into("<I", table, usa.info["table_off"] + index * 16 + 12, struct.unpack_from("<I", head, 8)[0])
        end = pos
    words = list(struct.unpack_from("<16I", table, 0))
    words[11] = end - usa.info["data_base"]
    struct.pack_into("<16I", table, 0, *words)
    virtual_size = -(-end // SECTOR) * SECTOR
    # The new table, then the USA file up to its end; zeros between and after the new entries.
    extents.append((0, len(table), 1, len(blob)))
    blob += table
    extents.append((len(table), base_size - len(table), 0, len(table)))
    extents.sort()
    filled, pos = [], 0
    for extent in extents:
        if extent[0] > pos:
            filled.append((pos, extent[0] - pos, 2, 0))
        filled.append(extent)
        pos = extent[0] + extent[1]
    if pos < virtual_size:
        filled.append((pos, virtual_size - pos, 2, 0))
    header = OVERLAY_MAGIC + struct.pack("<QQI", base_size, virtual_size, len(filled))
    data_start = len(header) + len(filled) * 32
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    with open(partial, "wb") as f:
        f.write(header)
        for offset, length, kind, src in filled:
            f.write(struct.pack("<QQQII", offset, length, src + data_start if kind == 1 else src, kind, 0))
        f.write(blob)
    os.replace(partial, path)
    return len(header) + len(filled) * 32 + len(blob)


# --- What changes -------------------------------------------------------------------------------


def pal_files(pal):
    """{file name: (path, byte offset)} of the PAL disc's archives, in an .iso or an extracted folder."""
    pal = Path(pal)
    names = ["IMAGE.BIN", PAL_ELF] + [name for _, name in MOVIES]
    if pal.is_dir():
        if not (pal / PAL_ELF).is_file() or not all((pal / name).is_file() for name in names):
            raise SetupError("This folder isn't the extracted European Drakengard disc (SLES-52322).")
        return {name: (pal / name, 0) for name in names}
    files = {name: first for name, first, _ in read_iso_files(pal)}
    if PAL_ELF not in files or not all(name in files for name in names):
        raise SetupError("This disc isn't the European Drakengard (SLES-52322).")
    return {name: (pal, files[name] * SECTOR) for name in names}


def plan_subtitles(usa, pal):
    """{language: {USA entry index: PAL entry index}} for the subtitle packs of a movie archive."""
    def names(archive):
        return [line.strip() for line in archive.raw(0).decode("ascii", "replace").splitlines() if line.strip()]

    pal_index = {}
    for index, name in enumerate(names(pal)):
        pal_index.setdefault(name, index)
    result = {lang: {} for lang in BUILT}
    for index, name in enumerate(names(usa)):
        stem, _, suffix = name.rpartition(".")
        if suffix != "0eng":
            continue
        for lang in BUILT:
            found = pal_index.get(f"{stem}.{SUBTITLES[lang]}")
            if found is not None:
                result[lang][index] = found
    return result


def program_bytes(path, start):
    """The PAL program's loaded image as {address: bytes} per segment, for reading its data."""
    with open(path, "rb") as f:
        f.seek(start)
        head = f.read(64)
        if head[:4] != b"\x7fELF":
            raise SetupError(f"{PAL_ELF} on the European disc isn't a PS2 program.")
        phoff, = struct.unpack_from("<I", head, 28)
        phentsize, phnum = struct.unpack_from("<2H", head, 42)
        segments = []
        for i in range(phnum):
            f.seek(start + phoff + i * phentsize)
            kind, offset, vaddr, _, filesz = struct.unpack("<5I", f.read(20))
            if kind == 1:  # PT_LOAD
                f.seek(start + offset)
                segments.append((vaddr, f.read(filesz)))
    return segments


def popup_words(segments, lang):
    """The file of popup formats and words for `lang` (see POPUP_WORDS) from the PAL program."""
    def word(address):
        for vaddr, data in segments:
            if vaddr <= address < vaddr + len(data) - 4:
                return struct.unpack_from("<I", data, address - vaddr)[0]
        raise SetupError(f"The European program has nothing at {address:#x}.")

    def text(address):
        for vaddr, data in segments:
            if vaddr <= address < vaddr + len(data):
                end = data.index(b"\0", address - vaddr)
                return data[address - vaddr:end]
        raise SetupError(f"The European program has nothing at {address:#x}.")

    k = POPUP_LANGUAGE[lang]
    parts = [text(a) for a in POPUP_FORMATS] + [text(word(POPUP_WORDS + 4 * k)), text(word(POPUP_WORDS + 4 * (6 + k)))]
    if parts[:3] != [b" %d %s", b"%d %s", b"%dx%d %s"]:
        raise SetupError("The European program's popup text isn't where it should be.")
    return WORDS_MAGIC + b"".join(part + b"\0" for part in parts)


def plan(usa, pal, program, progress=lambda percent: None):
    """{language: {USA entry index: (replacements, nested)}} for every entry that holds text.
    Reports its progress as 0-35 through progress()."""
    result = {lang: {} for lang in BUILT}

    def files_of(archive, index):
        raw = archive.raw(index)
        return unpack(decompress_v3a(raw) if raw[:4] == b"\x00V3a" else raw)

    # Mission briefings and dialogue: event packs, where each X.kps becomes X_<suffix>.kps.
    count = usa.info["count"]
    for index in range(count):
        if index % 64 == 0:
            progress(35 * index // count)
        if usa.info["entries"][index]["size"] == 0:
            continue
        pos, _ = usa.entry_pos(index)
        usa.file.seek(usa.start + pos)
        if usa.file.read(4) not in (b"\x00V3a", b"fpk\x00"):
            continue
        info, files, names = files_of(usa, index)
        texts = [i for i, n in enumerate(names) if n.endswith(".kps") and "/event/" in n]
        if not texts:
            continue
        _, pal_files, pal_names = files_of(pal, index)
        for lang in BUILT:
            swap = {}
            for i in texts:
                want = names[i][:-4] + "_" + EVENT_SUFFIX[lang] + ".kps"
                if want not in pal_names:
                    raise SetupError(f"The PAL disc has no {want}.")
                swap[i] = pal_files[pal_names.index(want)]
            result[lang][index] = (swap, None)

    # Menus and mission text (d2d.bin, inside entry 23): the PAL disc's langres_<lang>.bin. The HUD's
    # pictures with words in them come from the PAL d2d.bin (entry 1028), which holds every language's
    # copy; the PAL game picks one through tables (at 0x4FABA8, 0x4FB114 and 0x4FB128 in SLES_523.22).
    # The chevron marker is added as a new last picture (see CHEVRON).
    _, pal_d2d, _ = files_of(pal, 1028)
    chevron_slot = parse_fpk_header(files_of(usa, 23)[1][2])["count"]
    for k, lang in enumerate(LANGUAGES):
        if lang not in BUILT:
            continue
        _, res, _ = files_of(pal, 1030 + k)
        swap = {66 + i: res[i] for i in range(7)}
        for usa_sub, copies in HUD_PICTURES.items():
            swap[usa_sub] = pal_d2d[copies[lang]]
        loaded = dict(swap)  # the copy in entry 23 is the one the game loads
        loaded[chevron_slot] = pal_d2d[CHEVRON[lang]]
        loaded[chevron_slot + 1] = popup_words(program, lang)
        result[lang][23] = ({}, {2: loaded})
        result[lang][1011] = (swap, None)

    # Weapon stories (armsel), chapter text (missel), title screen: five copies of each text file,
    # in the order LANGUAGES has, except the title screen's, which puts English last.
    in_order = [0, 1, 2, 3, 4]
    groups = [(1000, 1000, list(range(328, 340)), 357, [(608, 685)], in_order),
              (1007, 1024, list(range(204, 209)), 209, [], in_order),
              (1053, 1075, [129], 135, [], [4, 0, 1, 2, 3])]
    for usa_index, pal_index, texts, first, singles, order in groups:
        _, pal_files, _ = files_of(pal, pal_index)
        for k, lang in enumerate(LANGUAGES):
            if lang not in BUILT:
                continue
            copy = order[k]
            swap = {t: pal_files[first + 5 * j + copy] for j, t in enumerate(texts)}
            for usa_sub, pal_first in singles:
                swap[usa_sub] = pal_files[pal_first + copy]
            if usa_index in PICTURES:
                source, pictures = PICTURES[usa_index]
                assert source == pal_index
                for usa_sub, copies in pictures.items():
                    swap[usa_sub] = pal_files[copies[lang]]
            result[lang][usa_index] = (swap, None)

    # Memory card messages (two sets) and the chapter titles and prologue: loose files, one per
    # language, chosen through a table in the PAL game (eng, eng, fra, spa, ger, ita). A seventh
    # copy in each set (a German variant, a version without chapter names) is never used.
    loose = {1055: [1078, 1079, 1080, 1082, 1083],
             1056: [1085, 1086, 1087, 1089, 1090],
             1083: [1118, 1119, 1120, 1121, 1122]}
    for usa_index, copies in loose.items():
        for k, lang in enumerate(LANGUAGES):
            if lang in BUILT:
                result[lang][usa_index] = (pal.raw(copies[k]), None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pal", required=True, help="the European disc image (.iso) or its extracted folder")
    parser.add_argument("--game", default=str(GAME_DIR), help="the USA game files")
    args = parser.parse_args()
    try:
        game = Path(args.game)
        usa = Archive(game / "IMAGE.BIN")
        pal_disc = pal_files(args.pal)
        pal = Archive(*pal_disc["IMAGE.BIN"])
        print("Reading the text on both discs...", flush=True)
        program = program_bytes(*pal_disc[PAL_ELF])
        work = plan(usa, pal, program, lambda percent: print(f"@progress {percent}", flush=True))
        movies = []
        for usa_name, pal_name in MOVIES:
            usa_movies, pal_movies = Archive(game / usa_name), Archive(*pal_disc[pal_name])
            movies.append((usa_name, usa_movies, pal_movies, plan_subtitles(usa_movies, pal_movies)))
        print("@progress 40", flush=True)
        for done, lang in enumerate(BUILT, 1):
            entries = {index: rebuild_entry(usa.raw(index), swap, nested) for index, (swap, nested) in work[lang].items()}
            size = write_overlay(game / "languages" / lang / "IMAGE.BIN.ovl", usa, entries)
            subtitles = 0
            for usa_name, usa_movies, pal_movies, swaps in movies:
                packs = {index: [("data", pal_movies.raw(source))] for index, source in swaps[lang].items()}
                write_overlay(game / "languages" / lang / (usa_name + ".ovl"), usa_movies, packs)
                subtitles += len(packs)
            print(f"{lang}: {len(entries)} entries, {size / 1e6:.1f} MB, {subtitles} subtitle packs", flush=True)
            print(f"@progress {40 + 60 * done // len(BUILT)}", flush=True)
        built = {"version": BUILDER_VERSION, "disc": str(Path(args.pal).resolve())}
        (game / "languages" / "built.json").write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
        # With the Japanese voices added, their movies get these languages' subtitles too.
        from japanese import make_subtitles  # noqa: E402 (japanese.py imports this file)
        if (game / "japanese" / "MOVIE0JP.BIN").is_file():
            make_subtitles(game)
    except SetupError as error:
        print(f"@error {error}", flush=True)
        sys.exit(1)
    except OSError as error:
        print(f"@error {error.strerror or error}: {error.filename or ''}".rstrip(": "), flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
