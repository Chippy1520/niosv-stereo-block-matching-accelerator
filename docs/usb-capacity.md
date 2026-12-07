# Historical capacity calculation: USB-Blaster/JTAG and 32-bit results

The figures below refer to the two-slot ABI-1 design only. For preloaded 480p inputs, one-byte disparity outputs and sequential native USB reads overlapped with compute, use [batch results and interpretation](batch-results.md).

**Capacity: yes for two slots at all five sizes. Throughput: not established.** Even 320×240 requires 13.824 MB/s of useful round-trip payload. At 1280×720 and above, the combined traffic cannot fit on a single ideal 32-bit, 50 MHz command port at 30 pairs/s, even with an infinitely fast cable. MB/s below means decimal millions of bytes/s; MiB means 2²⁰ bytes. A frame here is a complete stereo pair plus its result.

## Which USB path?

Windows is the USB **host**. It drives the **onboard USB-Blaster** through the programming connector; System Console uses JTAG to reach an FPGA JTAG-to-Avalon memory-mapped master. That master sees the mailbox and SDRAM, **not the accelerator control registers**. Only Nios writes those registers. The board is not a USB camera or a mass-storage device. The separate USB host/device connectors are unused. There is no VGA display or Ethernet transport.

- [Terasic DE2-115 specifications](https://www.terasic.com.tw/cgi-bin/page/archive.pl?Language=English&CategoryNo=139&No=502&PartNo=2) list **32M × 32-bit SDRAM = 134,217,728 bytes = 128 MiB**, onboard USB-Blaster, and separate USB Type A/B. The full-/low-speed statement under Type A/B is **not** an onboard Blaster specification. [Terasic manual v2.3](https://www.terasic.com.tw/attachment/archive/502/DE2_115_User_manual.pdf), SHA-256 `6353566bf9bc64119551d6c9a1836c02bad2f197415015286d33469a5c388b38`, describes two 64 MB SDRAM devices; its revision history records replacement of ISP1362 with Cypress CY7C67200. Neither native controller is the programming cable.
- Intel Quartus Prime Lite 22.1std, `ip/altera/sopc_builder_ip/altera_jtag_avalon_master/altera_jtag_avalon_master_hw.tcl`, lines 6–19: official component metadata identifies an Avalon master using a JTAG host connection. That identifies the bridge, not its board payload rate. No revision-specific physical link ceiling or measured payload rate for this onboard cable was verified. Do not substitute a standalone cable's TCK, USB-Blaster II speed, or USB 2.0 high-speed signaling figure. Even a verified physical bit rate divided by eight would not be sustained payload: USB transactions, JTAG scans, command headers, driver latency and Avalon waits take time.

## SDRAM footprint is not link traffic

For width W and height H, set `S = round_up(W,4)` bytes/row, `E = S*H` bytes/eye and `D = 4*W*H` bytes/result. With a 64-byte-aligned arena, place left at 0, right at `A(E)` and result at `2*A(E)`, where A rounds a whole plane up to 64 bytes. Slot bytes `L = 2*A(E)+A(D)`; double buffering takes `2*L`. Send `U=2*E` bytes, return **all** `D` bytes including invalid border locations. Row padding is sent; inter-plane/end alignment gaps are not. The kernel does not write valid results to the borders; mask them on the host. No border initialization pass is budgeted.

| Per-eye size | Upload B/pair | Download B/pair | Total B/pair (= slot here) | Two slots B | 30/s upload + download = total MB/s |
|---|---:|---:|---:|---:|---:|
| 320×240 | 153,600 | 307,200 | 460,800 | 921,600 | 4.608 + 9.216 = 13.824 |
| 640×480 | 614,400 | 1,228,800 | 1,843,200 | 3,686,400 | 18.432 + 36.864 = 55.296 |
| 960×540 | 1,036,800 | 2,073,600 | 3,110,400 | 6,220,800 | 31.104 + 62.208 = 93.312 |
| 1280×720 | 1,843,200 | 3,686,400 | 5,529,600 | 11,059,200 | 55.296 + 110.592 = 165.888 |
| 1920×1080 | 4,147,200 | 8,294,400 | 12,441,600 | 24,883,200 | 124.416 + 248.832 = 373.248 |

Reserve address space for firmware, stack, heap and other users separately. Capacity does not prove that an entire arena is mapped by the loaded FPGA design.

## Minimum sustainable SDRAM service

[Exact pinned simulation records](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/blob/1d538619eef51a92634d0573aca5620af621923e/docs/resolution-counts.csv) and [local CSV](resolution-counts.csv): N=3, K=11, 32 disparities. Accelerator accepted word reads R include two strip overlaps, and writes V cover valid pixels only. Count each read **once**, not again on its response. Independently: `R=2*(S/4)*(H+20)`, `V=(W-41)*(H-10)`. Bridge writes U/4 words and reads D/4 words. Thus at 30/s minimum combined service is `30*(R+V+(U+D)/4)` **32-bit transfers/s**. This is useful word traffic, not SDRAM pin-level command count. Refresh, row changes, read/write turnarounds, arbitration, control and any extra copying are not free.

| Size | R / V per pair | Accelerator only MB/s | Combined Mtransfers/s | Combined MB/s | FPGA row banks B |
|---|---:|---:|---:|---:|---:|
| 320×240 | 41,600 / 64,170 | 12.692 | 6.6291 | 26.516 | 23,040 |
| 640×480 | 160,000 / 281,530 | 52.984 | 27.0699 | 108.280 | 46,080 |
| 960×540 | 268,800 / 487,070 | 90.704 | 46.0041 | 184.016 | 69,120 |
| 1280×720 | 473,600 / 879,690 | 162.395 | 82.0707 | 328.283 | 92,160 |
| 1920×1080 | 1,056,000 / 2,010,530 | 367.984 | 185.3079 | 741.232 | 138,240 |

The last column is logical storage **inside the FPGA**, not part of 128 MiB: three strip instances × two eyes × (11 active rows + one spare) × S. See [frontend](../rtl/stereo_frontend.sv) and [packed row banks](../rtl/packed_circular_row_buffer.sv). This is neither total FPGA RAM usage nor fitted block count; RAM granularity and other logic/storage matter. Even qHD needs 46.0 of an ideal 50 million accepted word transfers/s before losses. The three cores and bridge contend for the same downstream memory service; separate buffers prevent address collisions, not bandwidth contention.

## Sequential, ping-pong and jitter budgets

Measure `u` (upload) and `d` (download) separately in **payload bytes/s**. Shared-link service time `Tusb=U/u+D/d` (not the maximum of the two). Let `C` be START-to-DONE seconds; the calculator substitutes exact N=3 cycles / 50,000,000, profile 1 delayed by default. Sequential rate = `1/(Tusb+C)`. With two slots, compute in one while downloading the previous result then uploading the next pair in the other. The ideal steady-state ceiling is `1/max(Tusb,C)`, **not** an achievable guarantee. If shared-port service is `M` accepted words/s, also cap fps by `M/(R+V+(U+D)/4)`. Host processing, status polling, transfer gaps, and first/last frame latency further reduce rates. For 30/s each shared resource must fit within 33.33 ms on average, with margin for recovery.

**Scenario, not a measurement:** at 1.0 MB/s up and 0.5 MB/s down, 320×240 takes 153.6 ms up + 614.4 ms down + 3.572 ms compute: 1.296 sequential or at most 1.302 pipelined pairs/s. At 640×480 the same scenario gives 0.324 or at most 0.326. Conversely, at 720p the ready compute-only time is 27.322 ms, but the shared-port floor already rules out end-to-end 30/s on the modeled port. Neither a faster isolated compute test nor more ping-pong slots changes that floor.

For a bounded service pause J seconds at F incoming pairs/s, provision **ceil(F*J) extra free slots** beyond the two working slots, conservatively reserving L bytes each. Place the queue upstream of the stalled resource: if Windows cannot upload, unuploaded frames must wait in PC RAM, not board SDRAM. To continue compute during an upload pause requires preloaded inputs and space for retained outputs. At 30/s a 100 ms pause needs three spare slots: at VGA 5,529,600 extra bytes (9,216,000 bytes including both working slots). At 1080p it needs 37,324,800 extra. This covers a bounded pause only if normal service later drains the backlog; when average service is below arrival rate, backlog grows without bound. No finite RAM sustains that stream: throttle, drop frames or change the workload/transport.

**Skeptic's acceptance test:** benchmark the actual Windows/Quartus/cable/bitstream with full-size verified buffer writes and reads; time completion, not enqueue. Repeat both sequentially and while the accelerator is active. Log separate payload rates, START/DONE times, long-run returned pairs/s, queue high-water mark and worst service gaps. Include control and host packing in end-to-end timing. Until then use this path for functional bring-up, not a 30 fps product claim.

```sh
python scripts/usb_budget.py --up 1 --down 0.5 --fps 30 --stall-ms 100
python -m unittest discover -s tests/host -p test_usb_budget.py -v
```
