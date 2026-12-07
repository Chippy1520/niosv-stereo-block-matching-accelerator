#ifndef SAD_NATIVE_USB_H
#define SAD_NATIVE_USB_H
/* ISP1362 only. Single caller (no ISR). Zero means the whole operation
 * completed. On any negative result discard the session and call init again. */
int native_usb_init(void);
/* Only when no batch owns resources: service enumeration until the first OUT. */
void native_usb_wait_begin(void);
int native_usb_read(void *buf, unsigned len);
int native_usb_write(const void *buf, unsigned len);
enum { NUSB_TIMEOUT=-1, NUSB_RESET=-2, NUSB_CHIP=-3, NUSB_INVALID=-4,
       NUSB_ID_REQUIRED=-5 };
#endif
