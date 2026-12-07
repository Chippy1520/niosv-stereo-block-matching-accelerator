#include "batch.h"
#include "native_usb.h"

/* Entry from start.S. Coordinated board reset is the recovery path.
 * Do not reset firmware alone: a prior job may still own SDRAM. */
void usb_main(void) {
    struct batch s;
    if(batch_board_check()==B_OK && native_usb_init()>=0) {
        batch_init(&s,&batch_board,100000000u);
        do {
            if(!s.session || (s.sent==s.count && !s.awaiting_ack)) native_usb_wait_begin();
        } while(batch_step(&s)==B_OK);
    }
    for(;;) __asm__ volatile("nop");
}
