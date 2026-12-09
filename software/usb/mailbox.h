#ifndef SAD_USB_MAILBOX_H
#define SAD_USB_MAILBOX_H
#include <stdint.h>

/* All wire offsets and Avalon addresses are in BYTES. Full LE32 transfers. */
enum usb_offset {
    USB_MAGIC=0, USB_ABI=4, USB_W=8, USB_H=12, USB_K=16, USB_LANES=20,
    USB_N=24, USB_SLOT0=28, USB_STRIDE=32, USB_SLOTS=36, USB_REQUEST=40,
    USB_SLOT=44, USB_ACK=48, USB_STATE=52, USB_ERROR=56, USB_COMPLETED=60
};
#define USB_SIGNATURE UINT32_C(0x53414431)
enum usb_state { USB_IDLE=1, USB_BUSY, USB_DONE, USB_FAILED };
enum usb_error { USB_OK, USB_BAD_SLOT, USB_WRONG_DEVICE, USB_ALREADY_BUSY,
                 USB_CONFIG_ERROR, USB_TIMEOUT };
#ifndef USB_D
#define USB_D 32
#endif
#ifndef USB_CORES
#define USB_CORES 3
#endif
enum { USB_WIDTH=640, USB_HEIGHT=480, USB_WINDOW=11 };
#define USB_ALIGN64(x) (((x)+63u)&~63u)
#define USB_PLANE USB_ALIGN64(4u*((USB_WIDTH+3u)/4u)*USB_HEIGHT)
#define USB_ARENA (2u*USB_PLANE + USB_ALIGN64(4u*USB_WIDTH*USB_HEIGHT))

/* Firmware API: one owner, call boot only after a coordinated hardware reset.
 * poll handles at most one request, synchronously. Fatal errors latch locally. */
struct usb_service { uint32_t last; int halted; };
void usb_boot(struct usb_service *s);
void usb_poll(struct usb_service *s, uint32_t status_read_budget);
#endif
