// Turns off the full-screen tint gradient the game draws over the top half of the screen (seen in
// the flying missions).
//
// func_002684C4 draws the tint as four rows of cells, fading from a warm colour at the top to
// nothing at row 252. It rounds each row's colour step toward zero, so the fade stops at alpha 2
// instead of 0 and leaves a visible step where the tint ends. Its only caller (0x19FB34, gated by
// bit 4 of the flags at gp-0x27E0) passes the tint descriptor in a0 and 1 in a1; with a1 = 0 the
// function returns without drawing, so this hook passes 0 to use that path.
#include "game_overrides.h"
#include "ps2_runtime.h"
#include "ps2_runtime_macros.h"
#include "ps2_recompiled_functions.h"

namespace drakengard_screen_tint
{
    void hookDrawTint(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        SET_GPR_S32(ctx, 5, 0); // a1 = 0: draw nothing
        func_002684C4_0x2684c4(rdram, ctx, runtime);
    }
}

void applyDrakengardScreenTint(PS2Runtime &runtime)
{
    runtime.registerFunction(0x002684C4u, drakengard_screen_tint::hookDrawTint);
}
