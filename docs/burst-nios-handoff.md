# SAD2 handoff: SDRAM input library, SRAM result slots

**Integration brief:** Select `stereo_sad_burst` (one strip) explicitly for the new native board profile. Bind its read master to SDRAM and its write master to external SRAM. Port the Nios batch adapter to absolute device addresses and packed map bytes; keep SAB1 on the wire. Keep `stereo_sad_accel` (SAD1) selectable as a separate debug profile. Do not probe one ID and silently use the other ABI.

**Status boundary:** The SAD2 accelerator contract below is for `rtl/stereo_sad_burst.sv` and its `hardware/platform/stereo_sad_burst_hw.tcl` component, not a claim that either is installed in the [native system](../hardware/de2_native/system.tcl). [Upstream board baseline `35922ac`](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/blob/35922ac/hardware/de2_native/system.tcl) uses SAD1: ISP1362 uses three strips and 32 disparities; Cypress USB DEVICE uses one strip and **64**. Neither build exports SRAM. Their 64 KiB reset RAM is on chip, not the board SRAM. The split-memory target, driver changes, fit, pin timing, physical commits and cycle target require separate implementation and acceptance.

## Copy this prompt to the Nios and board integrator

> Integrate the supplied `stereo_sad_burst` (SAD2) in a **new, selectable** DE2-115 native USB DEVICE profile. Read this handoff, the existing board profile, and the generated memory maps before editing. Keep the working image reproducible. Preserve the active USB chip and lane count: use `LANES=64` for parity with the verified Cypress demo (first valid x=73), or explicitly label a separate 32-disparity profile (x=41); both use K=11 and first valid y=10. Do not change the matching RTL, circular buffers or byte layout to accommodate a board address.
>
> Wire `rd` to burst-capable SDRAM holding the 100 raw stereo pairs, and `wr` to a non-posted x16 SRAM controller with two packed result slots. Export and constrain the real pins; expose both memories to Nios. Update the generated-map checks, C driver, batch adapter and their tests: verify the SAD2 ID, use absolute addresses in each master's address space, send packed SRAM bytes without SAD1 cost-word extraction, and hold each slot until its matching host ACK. Keep SAB1/Windows backward-compatible; never substitute JTAG for the USB DEVICE acceptance run.
>
> First demonstrate the final response follows the final physical halfword write plus hold time, including under CPU contention. Then fit and time the new profile, verify a known-answer pair and a delayed-ACK three-pair run, and run the 100 preloaded pairs. Measure accepted START to SRAM commit, separately from USB delivery; report worst case against 450,000 clocks at 50 MHz. Return code changes, generated address map, fit/timing reports, byte checks and traces. If no matching board is available, stop at the strongest verified model result and explicitly identify the missing physical evidence.

## Device ABI: one START, one pair

**Accelerator evidence before board integration:** On `Stereo-Interiors-100` pair 000, Verilator 5.020 compared all 307,200 output bytes against a full-window software reference. With the explicit memory model in `tests/perf/tb_burst_frame.sv` (first read beat after 8 clocks, one write opportunity every 4 clocks, one response 3 clocks after each last beat), START to final response was **346,104 clocks (32 disparities)** and **346,112 (64 disparities)**. Both used 19,200 read bursts and 9,600 write bursts. These are model results, not external memory timing guarantees. Preserve the 64-disparity configuration for Cypress.

Use 32-bit MMIO. The slave sees word indices; Nios DIRECT macros take **byte offsets**. All three base values are absolute, word-aligned **byte addresses in the respective accelerator master's map**, not CPU pointers, word indices or offsets from SDRAM.

| Word | Byte | Write | Read |
|---:|---:|---|---|
| 0 | 0x00 | bit 0 = START | bit 0 BUSY, bit 1 DONE, bit 2 CONFIG_ERROR |
| 1 | 0x04 | left plane base | left base |
| 2 | 0x08 | right plane base | right base |
| 3 | 0x0c | packed output base | output base |
| 4 | 0x10 | — | `0x53414432` (SAD2); reject `0x53414431` |
| 5 | 0x14 | scratch | scratch (probe when idle) |
| 6 | 0x18 | 0: disable and clear table validity; 1: enable complete table | `0x44385531` (`D8U1`) |
| 7 | 0x1c | `[15:8]` disparity index, `[7:0]` depth code | bit 1: complete, bit 0: enabled |

The disparity encoding below is the reset default. See [8-bit depth mode](depth8.md) for the alternate pixel meaning; the output slot size, borders and packing do not change.

An aligned START while idle clears DONE and CONFIG_ERROR and sets BUSY. A misaligned START sets CONFIG_ERROR without launching or necessarily clearing an earlier DONE; check error first. START and base writes while busy are ignored. Dimensions are elaboration parameters, not START arguments. Both input planes have the same four-byte-rounded row pitch as output; for non-word widths pad every input row rather than concatenating tight rows. For VGA each input is 307,200 grayscale bytes, left and right separate. SAD2 output byte `(x,y)` is at `output + y * pitch + x`, `pitch = 4 * ((W + 3) / 4)` using integer division. Byte lane 0 holds the lowest address, four disparities per word. For native K=11, LANES=32 the invalid border is `y < 10 || x < 41`; all invalid pixels and unused high lanes of a partial last word are explicitly `0xff`. Valid disparities are `0..31` (zero is valid). Shapes with no valid interior write all `0xff`. Reserve `H*pitch`, not the SAD1 `4*W*H` record space. Do **not** test bit 31 or shift a SAD2 word by 15.

### Nios adapter starting point (proposed C, not installed)

For a generated Nios V HAL BSP, use this in place of the SAD1 launch path. Single owner; caller validates complete spans, non-overlap, legal slot and pair ID against the generated map **before** calling. The current freestanding [board adapter](../software/batch/board.c) can substitute its `REG` accessors for HAL DIRECT macros. Use uncached mappings, or clean input and clean/invalidate output cache lines before transfer of ownership, then invalidate output before CPU consumption. A fence alone is not cache maintenance.

```c
#include <stdint.h>
#include <io.h>
#include "batch.h"  /* B_OK, B_CONFIG, B_DEVICE, B_BUSY, B_TIMEOUT */

static inline void sad2_order(void) {
    __asm__ volatile ("fence iorw,iorw" ::: "memory");
}
static int sad2_start(uintptr_t csr, uint32_t left_bus,
                      uint32_t right_bus, uint32_t out_bus) {
    if ((left_bus | right_bus | out_bus) & 3u) return B_CONFIG;
    if (IORD_32DIRECT(csr, 16) != UINT32_C(0x53414432)) return B_DEVICE;
    if (IORD_32DIRECT(csr, 0) & 1u) return B_BUSY;
    IOWR_32DIRECT(csr, 4, left_bus);
    IOWR_32DIRECT(csr, 8, right_bus);
    IOWR_32DIRECT(csr, 12, out_bus);
    sad2_order(); IOWR_32DIRECT(csr, 0, 1u); sad2_order();
    return B_OK;
}
static int sad2_wait(uintptr_t csr, uint32_t polls) {
    while (polls--) {
        uint32_t st = IORD_32DIRECT(csr, 0);
        if (st & 4u) return B_CONFIG;
        if ((st & 3u) == 2u) { sad2_order(); return B_OK; }
    }
    return B_TIMEOUT; /* no cancellation or release of memory */
}
```

## Memory reservation and ownership (proposed; no assigned SRAM aperture)

Preserve the native reset RAM at zero, CSR `0x10000`, timer `0x11000`, USB `0x12000`, debug `0x30000` and SDRAM `0x08000000` where feasible. Reserve a non-overlapping SRAM window in Platform Designer; derive its base and span from the generated `.sopcinfo` and BSP, **not a guessed board address**. Map CPU data to both memories. Keep address domains explicit even if numerically identical:

| Region | Device address and extent (VGA) | CPU use |
|---|---|---|
| 100 preloaded SDRAM pairs | `L = SDRAM_RD_BASE + id*614400`, `R = L+307200`; total 61,440,000 B | Receive PAIR into `sdram_cpu + id*614400`; commit to library only after CRC; immutable through batch |
| Two packed SRAM maps | `O = SRAM_WR_BASE + (id&1)*307200`; total 614,400 B | Read via `sram_cpu + (id&1)*307200`, only after device completion |

`SDRAM_RD_BASE` and `SRAM_WR_BASE` mean reserved region starts in `rd` and `wr` views; `sdram_cpu` and `sram_cpu` are CPU-visible byte pointers to the same respective storage. Check end-exclusive limits in wide arithmetic, alignment and overlap with code/stack/other users. Do not add SDRAM_BASE again in `start`. Keep program/reset vectors in on-chip RAM.

Port [batch.h](../software/batch/batch.h) / [batch.c](../software/batch/batch.c) and their test backends together: replace `ram` with separate CPU views and store device region bases separately; change the callback from `start(input_offset,output_offset)` to `start(left_bus,right_bus,out_bus)`. Replace `scratch(id)` and SAD1 word extraction in `map()` with packed SRAM byte reads. At VGA, send exactly 307,200 bytes directly in existing 512-byte chunks; for padded widths omit row padding from any separately negotiated wire profile. Retain status sampling between chunks. Do not change [stereo_sad.h](../software/stereo_sad.h)'s SAD1 ID check to accept both layouts.

Slot lifecycle: FREE → accelerator writing → committed/CPU readable → MAP sent/awaiting matching ACK → FREE. After job 0 completes, start job 1 in slot 1 while transmitting slot 0. Even if job 1 finishes, **do not start job 2 in slot 0 until ACK(0)**. Slow USB must stall reuse, never overwrite/drop. On disconnect, timeout, bad CRC or wrong ACK, stop; quiesce/reset accelerator, controllers and stream as one epoch before freeing slots or preloading anew. A CPU timeout is not proof of physical completion.

Keep [SAB1 framing](batch-protocol.md) and [Windows client](../host/windows/batch.py) unchanged: BEGIN/PAIR preload then RUN, one MAP with four telemetry words + unpadded disparity plane per ID, save/validate before ACK, final OK. Neither raw SRAM words nor depth belong on USB. A changed wire format requires explicit version negotiation. Device tick deltas are observed intervals, not commit-edge measurements.

## Board implementer's checklist

**Write response contract:** the Platform Designer shim exposes the two-bit Avalon `response` signal, but the core's completion input has no error-status encoding. On this dedicated, range-checked memory route only a **successful committed** burst may be reported to the core. Do not acknowledge DECERR/SLVERR as success. If the integrated system permits bus faults, the board adapter must latch/report the fault to Nios and require recovery rather than publishing a map.

1. Add a separate native build selection and component search path. Connect CSR to CPU data, `rd` to a burst-capable SDRAM slave, `wr` to SRAM, CPU data to SRAM for readback; preserve reset/clock, timer, existing SDRAM CPU access and USB conduit. Update [generated-map checker](../hardware/de2_native/check_map.py) per profile: assert actual instance kind, parameters, connections, base/span per master, CPU aliases and firmware ID/layout. Never weaken SAD1 checks to make SAD2 pass.
2. The existing [board_sdr](../hardware/de2_usb/board_sdr.sv) is closed-page BL1 with no burstcount port. Implement or qualify a burst service: accept 1–8 **words**, one outstanding burst, return exactly the accepted count in order with `readdatavalid`, allow response gaps and SDRAM refresh. Requests must stop at row and 4 KiB boundaries. A converter serializing single accesses may be functionally correct but is not evidence of the cycle target.
3. Export the external asynchronous SRAM conduit in native top; assign address, bidirectional x16 DQ, CE/OE/WE and upper/lower byte enables from the **matching board schematic**, with correct polarity, I/O standards, drive and timing. For aligned byte address A relative to SRAM, word lanes [15:0] use halfword address A/2, [31:16] use A/2+1. Apply the corresponding two byte enables on each half. Enforce setup, WE pulse, hold, read access, bus turnaround and tri-state on reads/reset. CPU byte reads must see the same lane order as device writes.
4. On `wr`, base and burstcount stay constant; latch/count data only on `write && !waitrequest`, advancing the internal word address per accepted beat. Hold stalled traffic stable. Emit **one `wr_writeresponsevalid` for the whole burst only after the last enabled halfword has physically completed** (including required hold), never once per word, on FIFO enqueue, or merely on final Avalon acceptance. Do not use an adapter that acknowledges posted writes early. Arbitrate SRAM with Nios/USB map reads and SDRAM with Nios traffic; bound starvation and qualify both under realistic stalls. Reset outstanding counts and response state coherently; no stale response may complete a new job.

## Acceptance gates (instructions, not results)

* Baseline from repo root: `python scripts/run_tests.py`; `python -m unittest discover -s host/windows -p test_batch.py -v`; `python -m unittest discover -s tests/batch -p test_wire.py -v`; `python tests/batch/integration.py --full`; `python software/batch/test_engine.py --full`. These existing tests alone cannot qualify SAD2 or physical memory. Run the same protocol fixtures against the ported adapter with **disjoint** CPU/device views and a delayed commit model.
* Simulate SAD2 against an independent pixel oracle. Prefill output with a non-255 sentinel; check every byte including border, row tails and invalid-only shapes. Exercise read gaps, stalled writes, short/8-word bursts, row ends, 4 KiB crossings, delayed final response, misaligned bases, back-to-back jobs and reset in flight. Assert no DONE before the final commit response. Test wrong ID rejection in both profiles.
* Regenerate the selected system and inspect `.sopcinfo`/BSP; run map, licensed full fit, setup/hold and external I/O timing review before programming (see [native build stages](../hardware/de2_native/README.md)). A generated map is not a routed design. First test CPU halfword/byte-lane walking patterns and guarded slot bounds. Then preload one known pair via USB; compare physical SRAM and host output byte-for-byte. Run three distinct IDs with ACK(0) deliberately withheld, then 100 pairs, repeated sessions and disconnect/reset. Confirm no post-RUN re-upload or stale slot reuse.
* **Performance target, not a result:** at 50 MHz measure from accepted cold START (no prefetched input or warmed accelerator state) through the final physical SRAM write commit: **≤450,000 clocks (9 ms)** per native VGA pair. Instrument START, external write strobes/hold completion, final write response and DONE in one timebase; report cycles and verify their order. Measure alone and during concurrent prior-MAP transmission with SDRAM refresh and CPU arbitration active. Report worst observed cycles, workload, board revision, bitstream, clock and traces. Keep USB preload, ACK latency, host end-to-end time and Nios polling measurements separate; none proves this bound.
