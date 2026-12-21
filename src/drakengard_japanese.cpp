// The Japanese voices (PS2X_VOICES=japanese, tools/japanese.py) come with the Japanese title screen.
//
// Both releases keep both logos in the title screen's pack (title.bin, entry 1053 of IMAGE.BIN in
// the USA release): picture 108 is DRAG-ON DRAGOON, as the Japanese release shows it, and picture 110
// is Drakengard. The USA title screen (func_002DEC28) draws the logo through func_002BF680 with
// picture 110 of the pack; with the Japanese voices it is given picture 108 instead.
#include "game_overrides.h"
#include "ps2_runtime.h"
#include "ps2_runtime_macros.h"
#include "ps2_recompiled_functions.h"

#include <cctype>
#include <cstdlib>
#include <iostream>
#include <string>

namespace drakengard_japanese
{
    // What was registered there before (the widescreen mode moves this kind of picture too).
    PS2Runtime::RecompiledFunction g_drawPicture = func_002BF680_0x2bf680;

    void hookTitleLogo(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        constexpr uint32_t kCaller = 0x002DEE30u; // after the logo's call in func_002DEC28
        constexpr uint32_t kUsaLogo = 110;
        constexpr uint32_t kJapaneseLogo = 108;
        if (GPR_U32(ctx, 31) == kCaller)
        {
            // There, s3 holds where the title screen keeps its pack, as when it read the picture.
            const uint32_t pack = READ32(GPR_U32(ctx, 19));
            const uint32_t table = pack + READ32(pack + 0x14);
            const uint32_t usa = READ32(table + kUsaLogo * 16);
            const uint32_t japanese = READ32(pack + 8) > kJapaneseLogo ? READ32(table + kJapaneseLogo * 16) : 0;
            // Only the picture it was going to draw, and only for one of the same size ("wZIM").
            if (GPR_U32(ctx, 4) == usa && japanese != 0 && READ32(japanese) == 0x4D495A77u &&
                READ32(japanese + 0x2C) == READ32(usa + 0x2C))
                SET_GPR_U32(ctx, 4, japanese);
        }
        g_drawPicture(rdram, ctx, runtime);
    }
}

void applyDrakengardJapanese(PS2Runtime &runtime)
{
    const char *value = std::getenv("PS2X_VOICES");
    std::string voices = value ? value : "";
    for (char &c : voices)
        c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    if (voices != "japanese")
        return;
    if (PS2Runtime::RecompiledFunction previous = runtime.lookupFunction(0x002BF680u))
        drakengard_japanese::g_drawPicture = previous;
    runtime.registerFunction(0x002BF680u, drakengard_japanese::hookTitleLogo);
    std::cerr << "[DrakengardPC] Japanese voices and title screen" << std::endl;
}
