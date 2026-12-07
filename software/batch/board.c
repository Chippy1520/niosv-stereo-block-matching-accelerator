/* Fixed uncached DE2-115 Nios V/m board profile; offsets are bytes. */
#include "batch.h"
#include <system.h>
#include "native_usb.h"
#define REG(b,o) (*(volatile uint32_t *)(uintptr_t)((b)+(o)))
_Static_assert(SAD_BASE==0x10000 && SDRAM_BASE==0x08000000, "unexpected board map");
_Static_assert(B_BYTES<=0x08000000 && B_PAIR%B_CHUNK==0, "invalid batch layout");
#ifdef SDRAM_SPAN
_Static_assert(B_BYTES<=SDRAM_SPAN,"batch does not fit SDRAM");
#endif
#ifndef ALT_CPU_MTIME_OFFSET
#define ALT_CPU_MTIME_OFFSET 0x11000u
#endif
#ifdef ALT_CPU_CPU_FREQ
_Static_assert(ALT_CPU_CPU_FREQ==50000000u,"timer clock differs from board profile");
#endif
static void fence(void) { __asm__ volatile("fence iorw,iorw" ::: "memory"); }
static uint32_t tick(void) {
    /* Intel 22.1std intel_niosv.h: NIOSV_MTIME_ADDR = timer_sw_agent + 8. */
    fence(); return REG(ALT_CPU_MTIME_OFFSET,8);
}
static uint32_t status(void) { uint32_t st=REG(SAD_BASE,0); fence(); return st; }
int batch_board_check(void) {
    if(REG(SAD_BASE,16)!=0x53414431u) return B_DEVICE;
    return status()&1 ? B_BUSY : B_OK;
}
static int start(unsigned in,unsigned out) {
    int rc=batch_board_check(); if(rc) return rc;
    REG(SAD_BASE,4)=SDRAM_BASE+in; REG(SAD_BASE,8)=SDRAM_BASE+in+B_PIXELS;
    REG(SAD_BASE,12)=SDRAM_BASE+out; fence(); REG(SAD_BASE,0)=1; fence();
    return B_OK;
}
const struct batch_io batch_board={native_usb_read,native_usb_write,(uint8_t*)SDRAM_BASE,
                                   50000000u,tick,start,status};
