#ifndef STEREO_SAD_H
#define STEREO_SAD_H

#include <stdint.h>
#include <io.h>  /* Nios V HAL: DIRECT offsets are bytes */

enum sad_offset { SAD_CONTROL_STATUS = 0, SAD_LEFT = 4, SAD_RIGHT = 8,
                  SAD_OUTPUT = 12, SAD_ID = 16, SAD_SCRATCH = 20 };
enum sad_result { SAD_OK, SAD_WRONG_DEVICE, SAD_IN_USE, SAD_BAD_ADDRESS,
                  SAD_TIMEOUT };
enum { SAD_START = 1u, SAD_BUSY = 1u, SAD_DONE = 2u, SAD_CONFIG_ERROR = 4u };

static inline void sad_fence(void)
{
    __asm__ volatile ("fence iorw, iorw" ::: "memory");
}

static inline int sad_aligned(uint32_t left, uint32_t right, uint32_t output)
{
    return ((left | right | output) & 3u) == 0;
}

/* One owner, prepared nonoverlapping buffers, accelerator-visible byte bases. */
static inline enum sad_result sad_start(uintptr_t csr, uint32_t left,
                                        uint32_t right, uint32_t output)
{
    if (!sad_aligned(left, right, output)) return SAD_BAD_ADDRESS;
    if (IORD_32DIRECT(csr, SAD_ID) != UINT32_C(0x53414431)) return SAD_WRONG_DEVICE;
    if (IORD_32DIRECT(csr, SAD_CONTROL_STATUS) & SAD_BUSY) return SAD_IN_USE;
    IOWR_32DIRECT(csr, SAD_LEFT, left);
    IOWR_32DIRECT(csr, SAD_RIGHT, right);
    IOWR_32DIRECT(csr, SAD_OUTPUT, output);
    sad_fence();  /* Publish buffers and bases before START. */
    IOWR_32DIRECT(csr, SAD_CONTROL_STATUS, SAD_START);
    sad_fence();  /* Order START before any subsequent status read. */
    return SAD_OK;
}

/* Only for this owner's submitted job. Timeout does not release the buffers. */
static inline enum sad_result sad_wait(uintptr_t csr, unsigned poll_budget)
{
    while (poll_budget--) {
        uint32_t status = IORD_32DIRECT(csr, SAD_CONTROL_STATUS);
        if (status & SAD_CONFIG_ERROR) return SAD_BAD_ADDRESS;
        if ((status & (SAD_BUSY | SAD_DONE)) == SAD_DONE) {
            sad_fence();  /* Observe completion before consuming output. */
            return SAD_OK;
        }
    }
    return SAD_TIMEOUT;
}

static inline enum sad_result sad_run(uintptr_t csr, uint32_t left, uint32_t right,
                                      uint32_t output, unsigned poll_budget)
{
    /* Preserve the original zero-budget contract: validate, but never launch. */
    if (!poll_budget) return sad_aligned(left, right, output) ? SAD_TIMEOUT : SAD_BAD_ADDRESS;
    enum sad_result rc = sad_start(csr, left, right, output);
    return rc == SAD_OK ? sad_wait(csr, poll_budget) : rc;
}
#endif
