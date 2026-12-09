#include "native_usb.h"
#include <stdint.h>
#include "cypress_pcd.h"

/* CY7C67200 HPI and SIE2. The external Terasic PCD handles enumeration
 * and supplies the endpoint-2 ISR for the silicon's short-OUT erratum. */
enum {
    HPI_DATA, HPI_MAILBOX, HPI_ADDRESS, HPI_STATUS,
    MAILBOX_READY = 1, COMMAND_ACK = 0x0fed, COMMAND_RESET = 0xfa50,
    COMMAND_JUMP = 0xce00, COMMAND_INTERRUPT = 0xce01,
    COMMAND_CODE = 0x01bc, COMMAND_VECTOR = 0x01c2, COMMAND_R8 = 0x01d4,
    SIE1_MESSAGE = 0x0144, SIE2_MESSAGE = 0x0148,
    SIE_IN = 0x0002, SIE_OUT = 0x0004, SIE_RESET = 0x0100, SIE_CONFIG = 0x0400,
    SIE2_SEND = 0x60, SIE2_RECEIVE = 0x61,
    IN_FRAME = 0x1000, IN_BUFFER = 0x1100,
    OUT_FRAME = 0x2000, OUT_BUFFER = 0x2100,
    OUT_STATUS = 0x02a6, OUT_RESIDUE = 0x02a8,
    LENGTH_EXCEPTION = 0x0020, MPS = 64, SECOND = 50000000u
};
#define MMIO (*(volatile uint32_t *)(uintptr_t)0x11008)
#define HPI ((volatile uint32_t *)(uintptr_t)0x12000)

static uint8_t pending[MPS];
static unsigned pos, end, configured, rx_done, tx_done;

static uint32_t ticks(void) { return MMIO; }

static unsigned hpi_read(unsigned address) {
    HPI[HPI_ADDRESS] = address;
    return HPI[HPI_DATA];
}

static void hpi_write(unsigned address, unsigned value) {
    HPI[HPI_ADDRESS] = address;
    HPI[HPI_DATA] = value;
}

static void write_bytes(unsigned address, const uint8_t *p, unsigned n) {
    HPI[HPI_ADDRESS] = address;
    for (unsigned i = 0; i < n; i += 2) {
        HPI[HPI_DATA] = p[i] | (i+1 < n ? (unsigned)p[i+1] << 8 : 0);
    }
}

static void read_bytes(unsigned address, uint8_t *p, unsigned n) {
    HPI[HPI_ADDRESS] = address;
    for (unsigned i = 0; i < n; i += 2) {
        unsigned word = HPI[HPI_DATA];
        p[i] = (uint8_t)word;
        if (i+1 < n) p[i+1] = (uint8_t)(word >> 8);
    }
}

static int command(unsigned value) {
    (void)HPI[HPI_STATUS];
    HPI[HPI_MAILBOX] = value;
    uint32_t start = ticks();
    while (!(HPI[HPI_STATUS] & MAILBOX_READY)) {
        if (ticks()-start >= SECOND) return NUSB_TIMEOUT;
    }
    return HPI[HPI_MAILBOX] == COMMAND_ACK ? 0 : NUSB_CHIP;
}

static int transfer(unsigned vector, unsigned ep, unsigned frame, unsigned buffer, unsigned size) {
    HPI[HPI_ADDRESS] = frame;
    HPI[HPI_DATA] = 0;
    HPI[HPI_DATA] = buffer;
    HPI[HPI_DATA] = size;
    HPI[HPI_DATA] = 0;
    HPI[HPI_ADDRESS] = COMMAND_VECTOR;
    HPI[HPI_DATA] = vector;
    HPI[HPI_DATA] = 0;
    HPI[HPI_DATA] = ep;
    hpi_write(COMMAND_R8, frame);
    return command(COMMAND_INTERRUPT);
}

static int arm_out(void) {
    return transfer(SIE2_RECEIVE, 2, OUT_FRAME, OUT_BUFFER, MPS);
}

static int poll_usb(void) {
    unsigned message = hpi_read(SIE2_MESSAGE);
    if (!message) return 0;
    hpi_write(SIE2_MESSAGE, 0);
    int changed = 0;
    if (message & SIE_RESET) {
        configured = pos = end = rx_done = tx_done = 0;
        int rc = command(COMMAND_RESET);
        if (rc) return rc;
        changed = 1;
    }
    if (message & SIE_CONFIG) {
        changed |= configured;
        pos = end = rx_done = tx_done = 0;
        int rc = arm_out();
        if (rc) return rc;
        configured = 1;
    } else if (configured) {
        rx_done |= !!(message & SIE_OUT);
        tx_done |= !!(message & SIE_IN);
    }
    return changed ? NUSB_RESET : 0;
}

int native_usb_init(void) {
    configured = pos = end = rx_done = tx_done = 0;
    /* First HPI access stalls until the hardware reset recovery interval ends. */
    (void)HPI[HPI_MAILBOX];
    (void)HPI[HPI_STATUS];
    hpi_write(SIE1_MESSAGE, 0);
    hpi_write(SIE2_MESSAGE, 0);
    hpi_write(0xc090, 0xffff); /* clear stale Host 1/2 status */
    hpi_write(0xc0b0, 0xffff);
    write_bytes(CYPRESS_ORIGIN, cypress_pcd, sizeof cypress_pcd);
    uint8_t verify[sizeof cypress_pcd];
    read_bytes(CYPRESS_ORIGIN, verify, sizeof verify);
    for (unsigned i = 0; i < sizeof verify; ++i) {
        if (verify[i] != cypress_pcd[i]) return NUSB_CHIP;
    }
    hpi_write(COMMAND_CODE, CYPRESS_ORIGIN);
    return command(COMMAND_JUMP);
}

void native_usb_wait_begin(void) {
    for (;;) {
        (void)poll_usb();
        if (configured && (pos < end || rx_done)) return;
    }
}

static int wait_for(unsigned *done, uint32_t start) {
    while (!*done) {
        int rc = poll_usb();
        if (rc) return rc;
        if (ticks()-start >= 10*SECOND) return NUSB_TIMEOUT;
    }
    *done = 0;
    return 0;
}

int native_usb_read(void *buf, unsigned len) {
    uint8_t *p = buf;
    uint32_t start = ticks();
    if (!configured) return NUSB_RESET;
    while (len) {
        if (pos == end) {
            int rc = wait_for(&rx_done, start);
            if (rc) return rc;
            unsigned status = hpi_read(OUT_STATUS);
            unsigned residue = status & LENGTH_EXCEPTION ? hpi_read(OUT_RESIDUE) : 0;
            if (residue > MPS) return NUSB_INVALID;
            pos = 0;
            end = MPS-residue;
            read_bytes(OUT_BUFFER, pending, end);
            rc = arm_out();
            if (rc) return rc;
        }
        while (pos < end && len) {
            *p++ = pending[pos++];
            --len;
        }
    }
    return 0;
}

int native_usb_write(const void *buf, unsigned len) {
    const uint8_t *p = buf;
    uint32_t start = ticks();
    if (!configured) return NUSB_RESET;
    while (len) {
        unsigned size = len > MPS ? MPS : len;
        write_bytes(IN_BUFFER, p, size);
        int rc = transfer(SIE2_SEND, 1, IN_FRAME, IN_BUFFER, size);
        if (!rc) rc = wait_for(&tx_done, start);
        if (rc) return rc;
        p += size;
        len -= size;
    }
    return 0;
}
