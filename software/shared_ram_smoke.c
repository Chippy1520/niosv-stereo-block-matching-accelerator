/* For hardware/platform/shared_ram.tcl only: uncached shared on-chip RAM. */
#include "system.h"
#include "stereo_sad.h"

enum { W = 19, H = 15, K = 3, LANES = 5, STRIDE = (W + 3) & ~3 };
static uint8_t left[H][STRIDE] __attribute__((aligned(4)));
static uint8_t right[H][STRIDE] __attribute__((aligned(4)));
static uint32_t out[H][W];

static uint32_t expected(int x, int y)
{
    if (x < K + LANES - 2 || y < K - 1) return 0;  /* untouched border */
    unsigned best = UINT32_MAX, disparity = 0;
    for (int d = 0; d < LANES; ++d) {
        unsigned cost = 0;
        for (int j = 0; j < K; ++j) for (int i = 0; i < K; ++i) {
            int delta = left[y-j][x-i] - right[y-j][x-i-d];
            cost += delta < 0 ? -delta : delta;
        }
        if (cost < best) { best = cost; disparity = d; }
    }
    return UINT32_C(0x80000000) | (disparity << 12) | best;  /* K=3 */
}

int main(void)
{
    for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) {
        right[y][x] = (uint8_t)(37*x + 11*y + x*y);
        left[y][x] = x >= 2 ? right[y][x-2] : 0;
        out[y][x] = 0;
    }
    enum sad_result rc = sad_start(SAD_BASE, (uintptr_t)left, (uintptr_t)right,
                                   (uintptr_t)out);
    if (rc != SAD_OK) return rc;
    do {
        /* Other work here must not touch the three shared buffers. */
        rc = sad_wait(SAD_BASE, 64);
    } while (rc == SAD_TIMEOUT);
    if (rc != SAD_OK) return rc;
    for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x)
        if (out[y][x] != expected(x, y)) return 5;
    return 0;
}
