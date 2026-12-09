#include "batch.h"

enum { BEGIN=1, PAIR, RUN, ACK, OK=0x81, MAP, ERROR=0xff };
#ifndef BATCH_LANES
#define BATCH_LANES 32u
#endif
_Static_assert(BATCH_LANES == 32 || BATCH_LANES == 64, "unsupported disparity profile");
#define MAGIC UINT32_C(0x31424153)
static void put(uint8_t *p, uint32_t x) {
    for (unsigned i=0;i<4;i++,x>>=8) p[i]=(uint8_t)x;
}
static uint32_t get(const uint8_t *p) {
    return p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
/* Reflected IEEE polynomial, nibble table to avoid an 8-iteration bit loop. */
static uint32_t crc(uint32_t c,const uint8_t *p,unsigned n) {
    static const uint32_t t[]={0,0x1db71064,0x3b6e20c8,0x26d930ac,0x76dc4190,0x6b6b51f4,0x4db26158,0x5005713c,0xedb88320,0xf00f9344,0xd6d6a3e8,0xcb61b38c,0x9b64c2b0,0x86d3d2d4,0xa00ae278,0xbdbdf21c};
    while(n--) { c^=*p++; c=t[c&15]^(c>>4); c=t[c&15]^(c>>4); }
    return c;
}
static int exact(int r,unsigned n) { return r==0 || r==(int)n; }
static int header(struct batch *s,unsigned kind,uint32_t sid,unsigned id,unsigned len,uint32_t *c) {
    uint8_t h[24]; put(h,MAGIC); put(h+4,1); put(h+8,kind); put(h+12,sid); put(h+16,id); put(h+20,len);
    *c=crc(~0u,h,sizeof h); return exact(s->io->write(h,sizeof h),sizeof h);
}
static int body(struct batch *s,uint32_t *c,const uint8_t *p,unsigned n) {
    *c=crc(*c,p,n); return exact(s->io->write(p,n),n);
}
static int trailer(struct batch *s,uint32_t c) {
    uint8_t t[4]; put(t,~c); return exact(s->io->write(t,4),4);
}
static int fail(struct batch *s,uint32_t sid,unsigned id,int e) {
    uint32_t c; uint8_t p[4]; put(p,e); s->failed=e;
    if(e!=B_IO && sid && header(s,ERROR,sid,id,4,&c) && body(s,&c,p,4)) (void)trailer(s,c);
    return e;
}
void batch_init(struct batch *s,const struct batch_io *io,uint32_t budget) {
    s->io=io; s->poll_budget=budget; s->session=s->loaded=s->count=s->sent=0;
    s->running=s->awaiting_ack=s->failed=s->start_tick=s->done_tick=0;
}
static unsigned scratch(unsigned id) { return B_SCRATCH+(id&1u)*4u*B_PIXELS; }
static int launch(struct batch *s,unsigned id) {
    if(!s->poll_budget) return B_TIMEOUT;
    s->start_tick=s->io->tick();
    int e=s->io->start(id*B_PAIR,scratch(id));
    if(!e) s->running=1;
    return e;
}
/* Sample once. Do not make the next job's compute measurement wait for the
 * prior host ACK if its DONE is already visible between USB chunk writes. */
static void record_done(struct batch *s) {
    s->done_tick=s->io->tick(); s->running=0;
}
static int wait_done(struct batch *s) {
    if(!s->running) return B_OK; /* already observed during previous map */
    for(uint32_t i=s->poll_budget;i;i--) {
        unsigned st=s->io->status();
        if(st&4) return B_CONFIG;
        if((st&3)==2) { record_done(s); return B_OK; }
    }
    return B_TIMEOUT;
}
static int map(struct batch *s) {
    unsigned id=s->sent; uint32_t c; uint8_t timing[16];
    int e=wait_done(s); if(e) return e;
    put(timing,s->start_tick); put(timing+4,s->done_tick); put(timing+8,s->io->hz); put(timing+12,id);
    /* The previous slot is released by ACK before this call. */
    if(id+1<s->count && (e=launch(s,id+1))) return e;
    if(!header(s,MAP,s->session,id,16+B_PIXELS,&c) || !body(s,&c,timing,16)) return B_IO;
    const volatile uint32_t *words=(const volatile uint32_t *)(const void *)(s->io->ram+scratch(id));
    unsigned n=0;
    for(unsigned y=0;y<B_HEIGHT;y++) for(unsigned x=0;x<B_WIDTH;x++) {
        uint8_t d=255;
        if(y>=10 && x>=10+BATCH_LANES-1) { uint32_t w=words[y*B_WIDTH+x]; if(w>>31) d=(w>>15)&(BATCH_LANES-1); }
        s->buf[n++]=d;
        if(n==sizeof s->buf) {
            if(!body(s,&c,s->buf,n)) return B_IO;
            if(s->running && (s->io->status()&7)==2) record_done(s);
            n=0;
        }
    }
    if(n && !body(s,&c,s->buf,n)) return B_IO;
    if(!trailer(s,c)) return B_IO;
    s->sent++; s->awaiting_ack=1; return B_OK;
}
int batch_step(struct batch *s) {
    uint8_t h[24],t[4]; uint32_t c;
    if(s->failed) return (int)s->failed;
    if(!exact(s->io->read(h,sizeof h),sizeof h)) return fail(s,0,0,B_IO);
    unsigned k=get(h+8), sid=get(h+12), id=get(h+16), n=get(h+20); int e=B_OK;
    if(get(h)!=MAGIC || get(h+4)!=1 || k<BEGIN || k>ACK || n!=(k==PAIR?B_PAIR:0u)) e=B_HEADER;
    else if(!sid || (k!=BEGIN && sid!=s->session)) e=B_SESSION;
    else if(k==BEGIN && (!id || id>B_MAX || sid==s->session ||
            (s->session && (s->sent!=s->count || s->awaiting_ack)))) e=B_ORDER;
    else if(k==PAIR && (id!=s->loaded || id>=s->count)) e=B_ORDER;
    else if(k==RUN && (id!=s->count || s->loaded!=id || s->sent)) e=B_ORDER;
    else if(k==ACK && (!s->awaiting_ack || id!=s->sent-1)) e=B_ORDER;
    if(e) return fail(s,sid,id,e);
    c=crc(~0u,h,sizeof h);
    for(unsigned off=0;off<n;off+=B_CHUNK) {
        uint8_t *p=s->io->ram+id*B_PAIR+off;
        if(!exact(s->io->read(p,B_CHUNK),B_CHUNK)) return fail(s,sid,id,B_IO);
        c=crc(c,p,B_CHUNK);
    }
    if(!exact(s->io->read(t,4),4)) return fail(s,sid,id,B_IO);
    if(get(t)!=~c) return fail(s,sid,id,B_CRC);
    if(k==BEGIN) {
        /* BEGIN is legal only at boot or after final ACK of another session. */
        s->session=sid; s->count=id; s->loaded=s->sent=s->awaiting_ack=0;
    } else if(k==PAIR) s->loaded++;
    else {
        if(k==RUN) e=launch(s,0); else s->awaiting_ack=0;
        if(!e && s->sent<s->count) {
            e=map(s); return e?fail(s,sid,s->sent,e):B_OK;
        }
        if(e) return fail(s,sid,id,e);
    }
    return header(s,OK,sid,id,0,&c) && trailer(s,c) ? B_OK : fail(s,sid,id,B_IO);
}
