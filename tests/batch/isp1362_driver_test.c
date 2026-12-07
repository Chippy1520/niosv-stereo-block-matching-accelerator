/* Host-side test of production driver above its MMIO boundary, not a USB PHY.
 * Model a single-buffer endpoint and explicit host ACK, using ISP1362 rev.03
 * command codes. Dummy VID/PID in the test binary are never used on hardware. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "native_usb.h"

static unsigned command,word,attach,irq,setup,out_full,chip=0x3630,ctrl_len,ctrl_n;
static unsigned bulk_len,bulk_n,packets[8],packet_n,ep_cfg[16],address;
static uint32_t ticks;
static uint8_t req[8],out[64],ctrl[64],bulk[200];
static unsigned out_len;
void dc_write(unsigned off,unsigned v) {
    if(off==3){attach=v;return;}
    if(off==1){command=v;word=0;
        if(v==0x70)setup=0;
        if(v==0x72)out_full=0;
        if(v==0x63){assert(packet_n<8);packets[packet_n++]=bulk_len;}
        return;
    }
    assert(off==0);
    if(command>=0x20 && command<0x30)ep_cfg[command-0x20]=v;
    if(command==0xb6)address=v;
    if(command==1 || command==3){
        unsigned ctl=command==1;
        if(word==0){if(ctl){ctrl_len=v;ctrl_n=0;}else bulk_len=v;assert(v<=64);}
        else {
            unsigned n=ctl?ctrl_len:bulk_len, p=2*(word-1);
            for(unsigned j=0;j<2 && p+j<n;j++){
                if(ctl){assert(ctrl_n<sizeof ctrl);ctrl[ctrl_n++]=(uint8_t)(v>>(8*j));}
                else {assert(bulk_n<sizeof bulk);bulk[bulk_n++]=(uint8_t)(v>>(8*j));}
            }
        }
    }
    ++word;
}
uint32_t dc_read(unsigned off) {
    if(off==2){ticks+=25000;return ticks;}
    assert(off==0);
    unsigned i=word++;
    switch(command){
    case 0xb5:return chip;
    case 0xc0:if(!i){unsigned t=irq;irq=0;return t;}return 0;
    case 0xd0:case 0x50:return setup?0x24:0;
    case 0xd2:return out_full?0x20:0;
    case 0xd3:return 0; /* modeled host promptly consumes each submitted IN */
    case 0x10:case 0x12:{
        const uint8_t *p=command==0x10?req:out; unsigned n=command==0x10?8:out_len;
        if(!i)return n;
        i=2*(i-1);assert(i<n);return p[i]|(i+1<n?(unsigned)p[i+1]<<8:0);
    }
    default:assert(0);return 0;
    }
}
static void request(unsigned type,unsigned code,unsigned val,unsigned len){
    uint8_t b[]={type,code,(uint8_t)val,(uint8_t)(val>>8),0,0,(uint8_t)len,(uint8_t)(len>>8)};
    memcpy(req,b,8);setup=1;out_full=1;
}
/* An idle service must handle setup even before a batch client opens. Drive the
 * entire enumeration from the model, returning only on configured bulk OUT. */
int main(void){
    chip=0;assert(native_usb_init()==NUSB_CHIP && !attach);
    chip=0x3630;assert(native_usb_init()==0 && attach);
    for(unsigned i=0;i<16;i++)assert(ep_cfg[i]==(i<4?(i%2?0xc3:0x83):0));
    request(0,9,1,0);native_usb_wait_begin();assert(!setup && !ctrl_len);
    uint8_t tmp[180];for(unsigned i=0;i<sizeof tmp;i++)tmp[i]=(uint8_t)(i*7u);
    /* Poll EP0 while waiting for bulk readiness, including descriptor short replies. */
    request(0x80,6,0x100,8);assert(native_usb_write(tmp,1)==0 && ctrl_len==8 && ctrl[0]==18);
    request(0x80,6,0x100,64);assert(native_usb_write(tmp,1)==0 && ctrl_len==18 && ctrl[8]==0x34 && ctrl[9]==0x12 && ctrl[10]==0x78 && ctrl[11]==0x56);
    request(0x80,6,0x200,255);assert(native_usb_write(tmp,1)==0 && ctrl_len==32 && ctrl[20]==1 && ctrl[27]==0x82);
    request(0,5,37,0);assert(native_usb_write(tmp,1)==0 && address==(128+37) && !ctrl_len);
    packet_n=bulk_n=0;assert(native_usb_write(tmp,129)==0 && packet_n==3 && packets[0]==64 && packets[1]==64 && packets[2]==1 && !memcmp(bulk,tmp,129));
    out_len=61;out_full=1;memcpy(out,tmp,out_len);uint8_t back[61];
    assert(native_usb_read(back,24)==0 && !out_full);assert(native_usb_read(back+24,37)==0 && !memcmp(back,out,61));
    irq=1;assert(native_usb_write(tmp,1)==NUSB_RESET);
    puts("PASS ISP1362 production driver: chip gate, allocation, EP0 descriptors/address/config, odd bulk packets, partial consumption and bus reset (modeled MMIO)");
}
