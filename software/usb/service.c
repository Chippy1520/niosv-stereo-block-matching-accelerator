#include "mailbox.h"
#include <system.h>

_Static_assert(MAILBOX_BASE == 0x20000 && SAD_BASE == 0x10000 &&
               SDRAM_BASE == 0x08000000, "BSP disagrees with v1 board map");
#ifdef SDRAM_SPAN
_Static_assert(SDRAM_SPAN >= 2u*USB_ARENA, "two slots must fit");
#endif
#ifdef MAILBOX_SPAN
_Static_assert(MAILBOX_SPAN >= 64, "mailbox too small");
#endif
static inline void fence_io(void) { __asm__ volatile("fence iorw,iorw" ::: "memory"); }
#define REG(base, off) (*(volatile uint32_t *)(uintptr_t)((base)+(off)))
#define MB(off) REG(MAILBOX_BASE, off)
#define CSR(off) REG(SAD_BASE, off)
enum { CONTROL=0, LEFT=4, RIGHT=8, OUTPUT=12, ID=16 };
enum { START=1, BUSY=1, DONE=2, BAD=4 };

/* No commit when ownership is uncertain. Never trust writable mailbox words
 * as private state, geometry, or addresses, even after publication. */
static void fault(struct usb_service *s, enum usb_error why)
{
    s->halted = 1;
    MB(USB_ERROR) = why;
    fence_io();
    MB(USB_STATE) = USB_FAILED;
    fence_io();
}

void usb_boot(struct usb_service *s)
{
    MB(USB_MAGIC) = 0;
    fence_io();
    s->last = 0;
    s->halted = 0;
    MB(USB_ABI)=1; MB(USB_W)=USB_WIDTH; MB(USB_H)=USB_HEIGHT;
    MB(USB_K)=USB_WINDOW; MB(USB_LANES)=USB_D; MB(USB_N)=USB_CORES;
    MB(USB_SLOT0)=SDRAM_BASE; MB(USB_STRIDE)=USB_ARENA; MB(USB_SLOTS)=2;
    MB(USB_REQUEST)=0; MB(USB_SLOT)=0; MB(USB_ACK)=0; MB(USB_COMPLETED)=0;
    MB(USB_ERROR)=USB_OK; MB(USB_STATE)=USB_IDLE;
    if (CSR(ID) != USB_SIGNATURE) fault(s, USB_WRONG_DEVICE);
    else if (CSR(CONTROL) & BUSY) fault(s, USB_ALREADY_BUSY);
    fence_io();
    MB(USB_MAGIC)=USB_SIGNATURE;
    fence_io();
}

void usb_poll(struct usb_service *s, uint32_t budget)
{
    if (s->halted) return;
    uint32_t seq = MB(USB_REQUEST);
    if (!seq || seq == s->last) return;
    fence_io();
    uint32_t slot = MB(USB_SLOT);
    s->last = seq;
    MB(USB_ERROR)=USB_OK; MB(USB_STATE)=USB_BUSY;
    fence_io();
    MB(USB_ACK)=seq;
    fence_io();
    if (slot >= 2) {
        MB(USB_ERROR)=USB_BAD_SLOT;
        fence_io();
        MB(USB_STATE)=USB_FAILED;
    } else {
        if (CSR(CONTROL) & BUSY) { fault(s, USB_ALREADY_BUSY); return; }
        if (!budget) { fault(s, USB_TIMEOUT); return; }
        uint32_t base = SDRAM_BASE + slot*USB_ARENA;
        CSR(LEFT)=base; CSR(RIGHT)=base + USB_PLANE; CSR(OUTPUT)=base + 2u*USB_PLANE;
        fence_io();
        CSR(CONTROL)=START;
        fence_io();
        for (;;) {
            uint32_t status = CSR(CONTROL);
            if (status & BAD) { fault(s, USB_CONFIG_ERROR); return; }
            if ((status & (BUSY|DONE)) == DONE) break;
            if (--budget == 0) { fault(s, USB_TIMEOUT); return; }
        }
        fence_io();
        MB(USB_STATE)=USB_DONE;
    }
    fence_io();
    MB(USB_COMPLETED)=seq; /* Last write. Stable through idle polling. */
    fence_io();
}

void usb_main(void)
{
    struct usb_service s;
    usb_boot(&s);
    for (;;) usb_poll(&s, 1000000u);
}
