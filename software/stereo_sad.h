#ifndef STEREO_SAD_H
#define STEREO_SAD_H

#include <stdint.h>
#include <io.h>  /* Nios V HAL: DIRECT offsets are bytes */

enum sad_offset { SAD_CONTROL_STATUS = 0, SAD_LEFT = 4, SAD_RIGHT = 8,
                  SAD_OUTPUT = 12, SAD_ID = 16, SAD_SCRATCH = 20 };
enum sad_result { SAD_OK, SAD_WRONG_DEVICE, SAD_IN_USE, SAD_BAD_ADDRESS,
                  SAD_TIMEOUT };

/* One software owner. Bus addresses as seen by the accelerator, not CPU pointers.
 * Caller supplies nonoverlapping ranges, performs cache maintenance and gives
 * the accelerator exclusive ownership of the buffers until completion. */
static inline enum sad_result sad_run(uintptr_t csr, uint32_t left, uint32_t right,
                                      uint32_t output, unsigned poll_budget)
{
    if ((left | right | output) & 3u) return SAD_BAD_ADDRESS;
    if (!poll_budget) return SAD_TIMEOUT;
    if (IORD_32DIRECT(csr, SAD_ID) != UINT32_C(0x53414431)) return SAD_WRONG_DEVICE;
    if (IORD_32DIRECT(csr, SAD_CONTROL_STATUS) & 1u) return SAD_IN_USE;
    IOWR_32DIRECT(csr, SAD_LEFT, left);
    IOWR_32DIRECT(csr, SAD_RIGHT, right);
    IOWR_32DIRECT(csr, SAD_OUTPUT, output);
    __asm__ volatile ("fence iorw, iorw" ::: "memory");
    IOWR_32DIRECT(csr, SAD_CONTROL_STATUS, 1u);
    __asm__ volatile ("fence iorw, iorw" ::: "memory");
    do {
        uint32_t status = IORD_32DIRECT(csr, SAD_CONTROL_STATUS);
        if (status & 4u) return SAD_BAD_ADDRESS;
        if ((status & 3u) == 2u) {
            __asm__ volatile ("fence iorw, iorw" ::: "memory");
            return SAD_OK;
        }
    } while (--poll_budget);
    return SAD_TIMEOUT;  /* Not an abort: the accelerator may still own memory. */
}
#endif
