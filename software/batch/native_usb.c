/* Philips ISP1362 product data rev 03, sections 13 and 16. Device PIO only. */
#include "native_usb.h"
#include <stdint.h>
#ifndef NATIVE_USB_VID
#define NATIVE_USB_VID 0
#endif
#ifndef NATIVE_USB_PID
#define NATIVE_USB_PID 0
#endif
_Static_assert(NATIVE_USB_VID >= 0 && NATIVE_USB_VID < 65536 && NATIVE_USB_PID >= 0 && NATIVE_USB_PID < 65536,"16-bit USB IDs required");
#define SECOND 50000000u
#define MPS 64u
#ifndef ISP1362_TEST_IO
#define DC ((volatile uint32_t *)(uintptr_t)0x12000)
static uint32_t dc_read(unsigned off) { return DC[off]; }
static void dc_write(unsigned off,unsigned value) { DC[off]=value; }
#else
/* Test seam at physical MMIO, below the production packet and control code. */
uint32_t dc_read(unsigned off);
void dc_write(unsigned off,unsigned value);
#endif
static void cmd(unsigned v) { dc_write(1,v); }
static void data(unsigned v) { dc_write(0,v); }
static unsigned get(void) { return dc_read(0); }
static unsigned reg(unsigned c) { cmd(c); return get(); }
static void set(unsigned c,unsigned v) { cmd(c); data(v); }
static uint32_t tick(void) { return dc_read(2); }
static unsigned configured,pos,end;
static uint8_t pending[MPS];
static const uint8_t device[]={18,1,0x10,1,0,0,0,MPS,NATIVE_USB_VID&255,NATIVE_USB_VID>>8,NATIVE_USB_PID&255,NATIVE_USB_PID>>8,0,1,0,0,0,1};
static const uint8_t config[]={9,2,32,0,1,1,0,0xc0,1, 9,4,0,0,2,0xff,0,0,0,
                              7,5,1,2,MPS,0,0, 7,5,0x82,2,MPS,0,0};
static void endpoints(void) {
    /* FIFO allocation commits at index 15. Include disabled endpoints. */
    for(unsigned i=0;i<16;i++) set(0x20+i,i<4?(i%2?0xc3:0x83):0);
    configured=pos=end=0;
}
static void send_packet(unsigned ep,const uint8_t *p,unsigned n) {
    set(ep,n);
    if(!n) data(0);
    for(unsigned i=0;i<n;i+=2) data(p[i] | (i+1<n?(unsigned)p[i+1]<<8:0));
    cmd(0x60+ep);
}
static int receive(unsigned ep,uint8_t *p,unsigned cap) {
    unsigned n=reg(0x10+ep);
    if(n>cap) return NUSB_INVALID;
    for(unsigned i=0;i<n;i+=2){ unsigned w=get(); p[i]=(uint8_t)w; if(i+1<n)p[i+1]=(uint8_t)(w>>8); }
    return (int)n;
}
static unsigned le16(const uint8_t *p) { return p[0]+256u*p[1]; }
static int control(void) {
    uint8_t b[8], reply[2]={0};
    unsigned st=reg(0x50);
    if(!(st&0x20)) return 0;
    if(!(st&4)){cmd(0x70);return 0;} /* OUT status after a control read */
    int n=receive(0,b,sizeof b);
    if(reg(0xd0)&8) return 0; /* SETUP overwritten: process newest next poll */
    cmd(0xf4); cmd(0x70);
    if(n!=8) goto stall;
    unsigned val=le16(b+2),idx=le16(b+4),len=le16(b+6),size=0;
    const uint8_t *p=reply;
    if(b[0]==0x80 && b[1]==6 && idx==0 && val==0x100){p=device;size=sizeof device;}
    else if(b[0]==0x80 && b[1]==6 && idx==0 && val==0x200){p=config;size=sizeof config;}
    else if(b[0]==0 && b[1]==5 && !idx && !len && val<=127) set(0xb6,0x80|val);
    else if(b[0]==0 && b[1]==9 && !idx && !len && val<=1){
        unsigned old=configured; endpoints(); configured=val; send_packet(1,0,0);
        return old?NUSB_RESET:0;
    }
    else if(b[0]==0x80 && b[1]==8 && !val && !idx && len==1){reply[0]=(uint8_t)configured;size=1;}
    else if(b[0]==0x80 && b[1]==0 && !val && !idx && len==2){reply[0]=1;size=2;}
    else if(b[0]==0x81 && configured && !val && !idx && ((b[1]==0 && len==2)||(b[1]==10 && len==1)))size=len;
    else if(b[0]==1 && configured && b[1]==11 && !val && !idx && !len){ /* alternate 0 */ }
    else if(b[0]==0x82 && b[1]==0 && !val && len==2 && (idx==0 || idx==0x80 || (configured && (idx==1 || idx==0x82)))){
        reply[0]=(uint8_t)(reg(0xd0+(idx==0?0:idx==0x80?1:idx==1?2:3))>>7)&1; size=2;
    } else if(b[0]==2 && configured && (b[1]==1 || b[1]==3) && !val && !len && (idx==1 || idx==0x82))cmd((b[1]==1?0x80:0x40)+(idx==1?2:3));
    else goto stall;
    send_packet(1,p,size<len?size:len); return 0;
stall: cmd(0x40); cmd(0x41); return 0;
}
static int poll_usb(void) {
    unsigned irq=reg(0xc0); (void)get(); /* two consecutive words, low first */
    if(irq&2)set(0xb0,0xaa37);
    if(irq&1){ endpoints(); return NUSB_RESET; }
    if(reg(0xd0)&0x20)return control();
    return 0;
}
int native_usb_init(void) {
    configured=pos=end=0;
    if(!NATIVE_USB_VID || !NATIVE_USB_PID)return NUSB_ID_REQUIRED;
    if(reg(0xb5)!=0x3630)return NUSB_CHIP;
    dc_write(3,0); /* Rev B external D+ pull-up, FPGA-local register */
    set(0xb8,0); uint32_t start=tick(); while(tick()-start<SECOND/20){}
    cmd(0xf6); start=tick(); while(tick()-start<SECOND/20){}
    set(0xba,0x7004); endpoints(); set(0xc2,7); data(0); set(0xb8,8);
    dc_write(3,1);
    return 0;
}
void native_usb_wait_begin(void) {
    /* A bench may sit powered for minutes before the operator starts Windows.
     * At a clean batch boundary it is safe to wait through enumeration/resets.
     * Once a command starts, exact I/O still has its deadline and fails closed. */
    for(;;) {
        (void)poll_usb();
        if(configured && (pos<end || (reg(0xd2)&0xa0)==0x20)) return;
    }
}
static int ready(unsigned ep,uint32_t start,int full) {
    for(;;){
        int rc=poll_usb(); if(rc<0 || !configured)return NUSB_RESET;
        if(tick()-start>=10*SECOND)return NUSB_TIMEOUT;
        unsigned st=reg(0xd0+ep);
        if(!(st&0x80) && !!(st&0x20)==full)return 0;
    }
}
int native_usb_read(void *buf,unsigned len) {
    uint8_t *p=buf; uint32_t start=tick();
    if(!configured || (!buf && len))return NUSB_INVALID;
    while(len){
        if(pos==end){
            int rc=ready(2,start,1); if(rc<0)return rc;
            rc=receive(2,pending,MPS); cmd(0x72); if(rc<0)return rc;
            end=(unsigned)rc; pos=0;
        }
        while(pos<end && len){*p++=pending[pos++];len--;}
    }
    return 0;
}
int native_usb_write(const void *buf,unsigned len) {
    const uint8_t *p=buf; uint32_t start=tick();
    if(!configured || (!buf && len))return NUSB_INVALID;
    if(!len)return 0;
    while(len){
        unsigned n=len>MPS?MPS:len; int rc=ready(3,start,0); if(rc<0)return rc;
        send_packet(3,p,n); p+=n; len-=n;
    }
    return ready(3,start,0); /* last IN packet acknowledged, not merely queued */
}
