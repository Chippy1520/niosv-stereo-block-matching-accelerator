/* CPU-side API regression for shared_ram.tcl (uncached, identity-mapped RAM). */
#include "system.h"
#include "stereo_sad.h"

static uint32_t left[15][5], right[15][5], output[15][19];
static uint32_t not_a_device[8];

int main(void)
{
    uintptr_t l = (uintptr_t)left, r = (uintptr_t)right, o = (uintptr_t)output;
    if (sad_run(SAD_BASE, l, r, o + 1, 0) != SAD_BAD_ADDRESS) return 1;
    if (sad_run(SAD_BASE, l, r, o, 0) != SAD_TIMEOUT) return 2;
    if (IORD_32DIRECT(SAD_BASE, SAD_CONTROL_STATUS) != 0) return 3;
    if (sad_start((uintptr_t)not_a_device, l, r, o) != SAD_WRONG_DEVICE) return 4;
    if (sad_start(SAD_BASE, l + 1, r, o) != SAD_BAD_ADDRESS) return 5;
    if (sad_run(SAD_BASE, l, r, o, 1000000) != SAD_OK) return 6;

    /* Force a rejected hardware START with old DONE still set. */
    IOWR_32DIRECT(SAD_BASE, SAD_RIGHT, r + 1);
    sad_fence();
    IOWR_32DIRECT(SAD_BASE, SAD_CONTROL_STATUS, SAD_START);
    sad_fence();
    if (sad_wait(SAD_BASE, 1) != SAD_BAD_ADDRESS) return 7;

    output[14][18] = 0;
    if (sad_run(SAD_BASE, l, r, o, 1) != SAD_TIMEOUT) return 8;
    if (sad_wait(SAD_BASE, 0) != SAD_TIMEOUT) return 9;
    if (sad_start(SAD_BASE, r, l, o) != SAD_IN_USE) return 10;
    if (IORD_32DIRECT(SAD_BASE, SAD_LEFT) != l ||
        IORD_32DIRECT(SAD_BASE, SAD_RIGHT) != r ||
        IORD_32DIRECT(SAD_BASE, SAD_OUTPUT) != o) return 13;
    if (sad_wait(SAD_BASE, 1000000) != SAD_OK) return 11;
    if (output[14][18] != UINT32_C(0x80000000)) return 12;
    return 0;
}
