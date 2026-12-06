// Fast loading for Drakengard, on by default; PS2X_FAST_LOADING=0 turns it off.
//
// Disc reads here are already instant, yet a loading screen still lasts as long as on a PS2: the
// game sets a level up a little each frame (the mission load is about 250 frames, with only five
// disc reads in it), so the wait is counted in frames, not in disc time. While loading, the PC is
// mostly idle, so this runs those frames as fast as it can (EeScheduler fast frames). Guest time
// per frame does not change, so the game does exactly what it does at 60 Hz, sooner: every read
// lands on the same frame, and the frames after the load are identical to a normal run.
//
// The game marks its loads with a small indicator object at gp-0x2708 (0x56B7E8; gp is 0x56DEF0).
// func_001A34E0 starts it (flag at +0 = 1, frame counter at +4 = 0) where a load begins and
// func_001A34F0 clears the flag where it ends; func_001A33B0 draws "NOW LOADING.." once the counter
// passes a threshold, so short loads show nothing. The flag is on for the boot loads, the menu,
// briefing and mission loads. Both functions take the object in a0 and are hooked only for that
// object.
#include "game_overrides.h"
#include "ps2_runtime.h"
#include "ps2_runtime_macros.h"
#include "ps2_recompiled_functions.h"
#include "runtime/ee_scheduler.h"

#include <cstdlib>
#include <iostream>

namespace drakengard_fast_loading
{
    constexpr uint32_t kLoadingIndicator = 0x0056B7E8u;

    void hookLoadingStart(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const bool ours = GPR_U32(ctx, 4) == kLoadingIndicator;
        func_001A34E0_0x1a34e0(rdram, ctx, runtime);
        if (ours)
            runtime->eeScheduler().setFastFrames(true);
    }

    void hookLoadingEnd(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const bool ours = GPR_U32(ctx, 4) == kLoadingIndicator;
        func_001A34F0_0x1a34f0(rdram, ctx, runtime);
        if (ours)
            runtime->eeScheduler().setFastFrames(false);
    }
}

void applyDrakengardFastLoading(PS2Runtime &runtime)
{
    using namespace drakengard_fast_loading;
    const char *value = std::getenv("PS2X_FAST_LOADING");
    if (value && value[0] == '0')
        return;
    runtime.registerFunction(0x001A34E0u, hookLoadingStart);
    runtime.registerFunction(0x001A34F0u, hookLoadingEnd);
    std::cerr << "[DrakengardPC] fast loading (loading screens run as fast as the PC allows)" << std::endl;
}
