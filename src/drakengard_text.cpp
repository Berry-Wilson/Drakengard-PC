// Text in the European languages (PS2X_LANGUAGE, tools/languages.py).
//
// One byte per character: func_00260550 draws one character of dialogue text and returns where the
// next one starts. The USA game steps over two bytes after any byte of 0x80 or more, as for Japanese
// two-byte text, even though its font has a single-byte table for those codes (accented letters,
// button icons). So an accented letter swallowed the character after it. The European
// release (SLES-52322) changed this function to always step one byte, and so does this hook: the
// English text, the same in both releases, now steps the same way the European one does.
//
// Built-in English: the USA game draws some labels (the pause and status screens, the time left,
// the question before leaving a mission) from English strings in its program, through func_002A32A8. The European
// release draws them from the menu text file (entry 68 of the menu pack, d2d.bin), which the
// language overlay replaces. So when that file has the European layout, a label drawn from one of
// those English strings is drawn from the same line of the file instead.
//
// Pictures: the overlay swaps the menu pack's pictures with words in them; the one picture the USA
// program has built in (the chevron TARGET marker) is taken from the menu pack instead, and so are
// the words of the popups over a fight (the experience and kill counts).
//
// Layout: where the European release moved something to fit its longer words (numbers beside the
// status labels, the choices of the save dialogs), the same move is made while its text is loaded.
#include "game_overrides.h"
#include "ps2_runtime.h"
#include "ps2_runtime_macros.h"
#include "ps2_recompiled_functions.h"

#include <algorithm>
#include <cstring>
#include <iterator>
#include <string>

namespace drakengard_text
{
    void hookDrawCharacter(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const uint32_t text = GPR_U32(ctx, 6); // a2: the character
        func_00260550_0x260550(rdram, ctx, runtime);
        if ((READ8(text) & 0x80) != 0 && GPR_U32(ctx, 2) == text + 2)
            SET_GPR_U32(ctx, 2, text + 1);
    }

    // Where the European text breaks a line the USA label doesn't: Join makes the break a space;
    // the others keep it, with the label moved up by half (Centre) or all (Up) of the extra lines,
    // or not at all (Down), so it stays in its place on the screen.
    enum class Breaks : uint8_t
    {
        Join,
        Centre,
        Up,
        Down,
    };

    // Where the USA program keeps an English label, and the European menu text's string and line that
    // has it. The labels are told apart by address, so no text of the game's is kept here.
    // dx, dy and hide follow the European game's layout where its longer words needed one.
    struct BuiltIn
    {
        uint32_t address;
        uint16_t index;
        int8_t line; // -1: the whole string
        Breaks breaks = Breaks::Join;
        int16_t dx = 0;
        int16_t dy = 0;
        bool hide = false;
    };
    constexpr BuiltIn kBuiltIn[] = {
        {0x0056BC68u, 62, -1},
        {0x0056C2B0u, 53, -1},
        {0x0056C770u, 2, -1, Breaks::Join, 0, 0, true}, // the weapon panel: Europe shows the number alone
        {0x0056C758u, 70, -1},
        {0x0056C760u, 71, -1},
        {0x0056C768u, 72, -1},
        {0x0056C750u, 73, -1},
        {0x0056C2B8u, 36, -1, Breaks::Join, 34, -14},  // status header: the European label goes above the bar
        {0x0056C2C0u, 75, -1, Breaks::Join, -13, 0},
        {0x005613F8u, 64, -1},
        {0x0055F4B8u, 65, -1, Breaks::Centre},
        {0x0055F4C8u, 66, -1, Breaks::Centre},
        {0x0055F4D8u, 68, 0},
        {0x0056C2F0u, 68, 1},
        {0x0056C2F8u, 69, 0},
        {0x0055F4E8u, 69, 1},
        {0x0055F578u, 79, -1, Breaks::Down},
        {0x0055F3F0u, 93, -1},
        {0x0055F4A8u, 94, -1, Breaks::Centre},
        {0x005613E8u, 95, -1},
        {0x0055F500u, 220, -1, Breaks::Up},
        {0x0055F538u, 221, -1, Breaks::Up},
        {0x0055F5A8u, 222, -1, Breaks::Down},
        {0x0055F5C0u, 223, -1, Breaks::Down},
    };

    // One label is copied to the stack before it is drawn: func_0026DEE0 copies the time-left label
    // (0x0055F3F0) and draws the copy five times (outline and face) through func_0026F1D0. While
    // one of those calls runs, its copy counts as that label.
    constexpr uint32_t kCopiedLabel = 0x0055F3F0u;
    constexpr uint32_t kCopiedLabelDraws[] = {0x0026E2ACu, 0x0026E2C0u, 0x0026E2D4u, 0x0026E2E8u, 0x0026E318u};
    uint32_t copiedLabelBuffer = 0;

    constexpr uint32_t kMenuPack = 0x004F6798u; // the loaded d2d.bin (func_002C1070)
    constexpr uint32_t kMenuText = 68;          // its sub-file with the menu strings
    constexpr uint16_t kEuropeanOnly = 94;      // empty in the USA file, a label in Europe's

    std::string readString(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime, uint32_t address, size_t limit)
    {
        std::string text;
        for (uint8_t c; text.size() < limit && (c = READ8(address + text.size())) != 0;)
            text.push_back(static_cast<char>(c));
        return text;
    }

    // The raw bytes of string `index` of the loaded menu text (up to its 01 15 end code); false when
    // the menu pack isn't loaded or its text doesn't have the European layout.
    bool menuString(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime, uint16_t index, std::string &out)
    {
        const uint32_t pack = READ32(kMenuPack);
        if (pack == 0)
            return false;
        const uint32_t text = READ32(pack + READ32(pack + 20) + kMenuText * 16);
        if (text == 0 || READ32(text) != 0x5F53504Bu) // "KPS_"
            return false;
        const uint32_t count = READ32(text + 0x18);
        const uint32_t table = text + READ32(text + 0x14);
        const auto raw = [&](uint16_t i)
        {
            std::string bytes;
            const uint32_t start = text + READ32(table + 4u * i);
            for (uint32_t p = start; bytes.size() < 512; ++p)
            {
                const uint8_t c = READ8(p);
                if (c == 0 || (c == 0x01 && READ8(p + 1) == 0x15))
                    break;
                bytes.push_back(static_cast<char>(c));
            }
            return bytes;
        };
        if (index >= count || kEuropeanOnly >= count || raw(kEuropeanOnly).empty())
            return false;
        out = raw(index);
        return true;
    }

    // The translation of the string at `address` if it is one of the built-in labels, else nothing. `breaks` is
    // how the label is placed when the translation has more lines (`extraLines`) than the English.
    bool translate(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime, uint32_t address, std::string &out,
                   Breaks &breaks, int &extraLines, const BuiltIn *&found)
    {
        for (const BuiltIn &label : kBuiltIn)
        {
            if (address != label.address)
                continue;
            std::string bytes;
            if (!menuString(rdram, ctx, runtime, label.index, bytes) || (bytes.empty() && !label.hide))
                return false;
            out.clear();
            found = &label;
            breaks = label.breaks;
            extraLines = 0;
            int line = 0;
            for (size_t i = 0; i < bytes.size(); ++i)
            {
                if (bytes[i] == 0x01 && i + 1 < bytes.size())
                {
                    if (bytes[++i] == 0x14) // new line
                    {
                        ++line;
                        if (label.line >= 0 || out.empty())
                            continue;
                        if (label.breaks == Breaks::Join)
                        {
                            if (out.back() != ' ')
                                out.push_back(' ');
                        }
                        else
                        {
                            while (!out.empty() && out.back() == ' ')
                                out.pop_back();
                            out.push_back('\n');
                            ++extraLines;
                        }
                    }
                    continue;
                }
                if (label.line < 0 || label.line == line)
                    out.push_back(bytes[i]);
            }
            // Spaces around a line break or at the start (the European text indents some lines).
            std::string trimmed;
            for (size_t i = 0; i < out.size(); ++i)
                if (!(out[i] == ' ' && (trimmed.empty() || trimmed.back() == '\n')))
                    trimmed.push_back(out[i]);
            out = trimmed;
            return true;
        }
        return false;
    }

    // func_002A32A8(context, format, ...): formats into a buffer and draws it. The labels come
    // either as the format or as the argument of a "%s\n" format (func_0026F1D0 and its kin).
    void hookDrawText(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const uint32_t format = GPR_U32(ctx, 5);
        const std::string formatText = readString(rdram, ctx, runtime, format, 80);
        std::string replacement;
        Breaks breaks = Breaks::Join;
        int extraLines = 0;
        const BuiltIn *label = nullptr;
        int reg = 0;
        if (translate(rdram, ctx, runtime, format, replacement, breaks, extraLines, label))
        {
            reg = 5;
            std::string escaped; // the label is the format, so a % in it is printed as one
            for (char c : replacement)
                escaped += (c == '%') ? std::string("%%") : std::string(1, c);
            replacement = escaped;
        }
        else if ((formatText == "%s" || formatText == "%s\n") &&
                 translate(rdram, ctx, runtime, GPR_U32(ctx, 6) == copiedLabelBuffer && copiedLabelBuffer != 0 ? kCopiedLabel : GPR_U32(ctx, 6), replacement, breaks, extraLines, label))
        {
            reg = 6;
        }
        if (reg != 0 && label->hide)
            return;
        if (reg == 0)
        {
            func_002A32A8_0x2a32a8(rdram, ctx, runtime);
            return;
        }

        // The translated label goes on the game's own stack, above the frame of the call.
        const uint32_t sp = GPR_U32(ctx, 29);
        const uint32_t buffer = (sp - static_cast<uint32_t>(replacement.size()) - 1) & ~15u;
        for (size_t i = 0; i < replacement.size(); ++i)
            WRITE8(buffer + static_cast<uint32_t>(i), static_cast<uint8_t>(replacement[i]));
        WRITE8(buffer + static_cast<uint32_t>(replacement.size()), 0);
        SET_GPR_U32(ctx, reg, buffer);
        SET_GPR_U32(ctx, 29, buffer - 16);

        // The text context (a0) holds the position the callers set: y at +296 and +308, the size
        // (the line step) at +328. A label with more lines moves up to keep its place.
        // x at +292 and +304. A label with more lines moves up to keep its place.
        const uint32_t text = GPR_U32(ctx, 4);
        int dy = label->dy;
        if (extraLines > 0 && (breaks == Breaks::Centre || breaks == Breaks::Up))
        {
            const int step = static_cast<int>(READ32(text + 328));
            dy -= (breaks == Breaks::Up) ? extraLines * step : extraLines * step / 2;
        }
        const auto move = [&](int x, int y)
        {
            for (uint32_t field : {292u, 304u})
                WRITE32(text + field, READ32(text + field) + static_cast<uint32_t>(x));
            for (uint32_t field : {296u, 308u})
                WRITE32(text + field, READ32(text + field) + static_cast<uint32_t>(y));
        };
        move(label->dx, dy);
        func_002A32A8_0x2a32a8(rdram, ctx, runtime);
        move(-label->dx, -dy);
        SET_GPR_U32(ctx, 29, sp);
    }
}

namespace drakengard_text
{
    // func_0026F1D0(text, x, y, ...) draws a label through func_002A32A8 with a "%s\n" format.
    void hookDrawLabel(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const uint32_t ra = GPR_U32(ctx, 31);
        const bool copied = std::find(std::begin(kCopiedLabelDraws), std::end(kCopiedLabelDraws), ra) != std::end(kCopiedLabelDraws);
        if (copied)
            copiedLabelBuffer = GPR_U32(ctx, 4);
        func_0026F1D0_0x26f1d0(rdram, ctx, runtime);
        if (copied)
            copiedLabelBuffer = 0;
    }

    // func_00274444(value, x, y, ...) draws a number. Where the European game moved one to make
    // room for its words, it moves the same way (the call is told apart by its return address).
    void hookDrawNumber(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        int dx = 0;
        switch (GPR_U32(ctx, 31))
        {
        case 0x00271768u: // status header, the points to the next level
            dx = -21;
            break;
        case 0x002C0FCCu: // weapon panel, the kills to the next level
            dx = 33;
            break;
        }
        std::string probe;
        if (dx != 0 && menuString(rdram, ctx, runtime, kEuropeanOnly, probe))
            SET_GPR_U32(ctx, 5, GPR_U32(ctx, 5) + static_cast<uint32_t>(dx));
        func_00274444_0x274444(rdram, ctx, runtime);
    }

    // The chevron TARGET marker over bosses: the USA program passes a picture of its own (English)
    // to func_002A6448 from 0x1E4F60; the European game passes its menu pack's picture for the
    // language. tools/languages.py adds that picture to the menu pack as a new last sub-file, and
    // when it is there it is passed instead.
    void hookChevron(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        constexpr uint32_t kCaller = 0x001E4F68u;
        constexpr uint32_t kBuiltInPicture = 0x0042C0C0u;
        constexpr uint32_t kUsaPictures = 73; // the USA menu pack's count; the added one is next
        std::string probe;
        if (GPR_U32(ctx, 31) == kCaller && GPR_U32(ctx, 5) == kBuiltInPicture &&
            menuString(rdram, ctx, runtime, kEuropeanOnly, probe))
        {
            const uint32_t pack = READ32(kMenuPack);
            if (READ32(pack + 8) >= kUsaPictures + 1)
            {
                const uint32_t picture = READ32(pack + READ32(pack + 20) + kUsaPictures * 16);
                if (picture != 0 && READ32(picture) == 0x4D495A77u && READ32(picture + 0x2C) == READ32(kBuiltInPicture + 0x2C)) // "wZIM", same size
                    SET_GPR_U32(ctx, 5, picture);
            }
        }
        func_002A6448_0x2a6448(rdram, ctx, runtime);
    }

    // The popups over a fight (the kill count, the experience, and the experience times a bonus) are
    // formatted by func_00312A98 (sprintf) from English formats in the USA program. The European game formats them with a word
    // for the language; tools/languages.py adds its formats and words to the menu pack after the
    // chevron, in a small file: "PS2XWRDS", then " %d %s", "%d %s", "%dx%d %s", the kills word and
    // the exp word, each ending in a zero byte.
    void hookPopupText(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        constexpr uint32_t kUsaPictures = 73;
        const uint32_t ra = GPR_U32(ctx, 31);
        const uint32_t format = GPR_U32(ctx, 5);
        int which = -1; // 0 kills, 1 exp, 2 multiplied exp
        if (ra == 0x00166340u && format == 0x00557380u)
            which = 0;
        else if (ra == 0x00166340u && format == 0x0056A6E8u)
            which = 1;
        else if (ra == 0x00166358u && format == 0x00557390u)
            which = 2;
        std::string probe;
        if (which >= 0 && menuString(rdram, ctx, runtime, kEuropeanOnly, probe))
        {
            const uint32_t pack = READ32(kMenuPack);
            const uint32_t words = READ32(pack + 8) >= kUsaPictures + 2 ? READ32(pack + READ32(pack + 20) + (kUsaPictures + 1) * 16) : 0;
            if (words != 0 && readString(rdram, ctx, runtime, words, 8) == "PS2XWRDS")
            {
                uint32_t part[5];
                uint32_t p = words + 8;
                for (uint32_t &start : part)
                {
                    start = p;
                    p += static_cast<uint32_t>(readString(rdram, ctx, runtime, p, 64).size()) + 1;
                }
                SET_GPR_U32(ctx, 5, part[which]);
                if (which == 0)
                    SET_GPR_U32(ctx, 7, part[3]); // after the count in a2
                else if (which == 1)
                    SET_GPR_U32(ctx, 7, part[4]);
                else
                    SET_GPR_U32(ctx, 8, part[4]); // after the two numbers in a2 and a3
            }
        }
        func_00312A98_0x312a98(rdram, ctx, runtime);
    }

    // func_002EB168 draws the two choices of a memory card dialog from a table at 0x5622B0: five
    // dialogs of {first string, second string, x of the first}; the second always starts at x 328.
    // The European table starts the first choice at 196 instead of 228 in the three save dialogs
    // (Save / Continue game ...), which leaves room for its longer words; the rest is the same.
    void hookSaveChoices(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        constexpr uint32_t kTable = 0x005622B0u;
        constexpr uint32_t kUsaX = 228;
        constexpr uint32_t kEuropeanX = 196;
        std::string probe;
        if (!menuString(rdram, ctx, runtime, kEuropeanOnly, probe))
        {
            func_002EB168_0x2eb168(rdram, ctx, runtime);
            return;
        }
        bool moved[5] = {};
        for (uint32_t i = 0; i < 5; ++i)
        {
            const uint32_t x = kTable + i * 12 + 8;
            if (READ32(x) == kUsaX)
            {
                WRITE32(x, kEuropeanX);
                moved[i] = true;
            }
        }
        func_002EB168_0x2eb168(rdram, ctx, runtime);
        for (uint32_t i = 0; i < 5; ++i)
            if (moved[i])
                WRITE32(kTable + i * 12 + 8, kUsaX);
    }
}

void applyDrakengardText(PS2Runtime &runtime)
{
    runtime.registerFunction(0x00260550u, drakengard_text::hookDrawCharacter);
    runtime.registerFunction(0x002A32A8u, drakengard_text::hookDrawText);
    runtime.registerFunction(0x0026F1D0u, drakengard_text::hookDrawLabel);
    runtime.registerFunction(0x00274444u, drakengard_text::hookDrawNumber);
    runtime.registerFunction(0x002EB168u, drakengard_text::hookSaveChoices);
    runtime.registerFunction(0x002A6448u, drakengard_text::hookChevron);
    runtime.registerFunction(0x00312A98u, drakengard_text::hookPopupText);
}
