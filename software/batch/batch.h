#ifndef SAD_BATCH_H
#define SAD_BATCH_H
#include <stdint.h>
enum { B_WIDTH=640, B_HEIGHT=480, B_PIXELS=B_WIDTH*B_HEIGHT,
       B_PAIR=2*B_PIXELS, B_MAX=100, B_SCRATCH=B_MAX*B_PAIR,
       B_BYTES=B_SCRATCH+8*B_PIXELS, B_CHUNK=512 };
enum batch_error { B_OK, B_HEADER, B_SESSION, B_ORDER, B_CRC, B_IO,
                   B_DEVICE, B_BUSY, B_CONFIG, B_TIMEOUT };
struct batch_io {
    /* Exact transfers; return zero or requested byte count; negative = lost link. */
    int (*read)(void *, unsigned);
    int (*write)(const void *, unsigned);
    uint8_t *ram; /* aligned, uncached B_BYTES; physical base is adapter private */
    uint32_t hz;
    uint32_t (*tick)(void);
    int (*start)(unsigned input_offset, unsigned output_offset); /* batch_error */
    uint32_t (*status)(void); /* ordered SAD control/status read */
};
struct batch {
    const struct batch_io *io;
    uint32_t session, count, loaded, sent, start_tick, poll_budget;
    unsigned running, awaiting_ack, failed;
    uint32_t done_tick;
    uint8_t buf[B_CHUNK];
};
/* Single owner. Initialize only after accelerator and stream are quiescent.
 * step consumes one whole command, returning B_OK or a latched batch_error. */
void batch_init(struct batch *, const struct batch_io *, uint32_t poll_budget);
int batch_step(struct batch *);
extern const struct batch_io batch_board;
int batch_board_check(void);
#endif
