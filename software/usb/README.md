# USB-Blaster mailbox firmware (ABI 1)

[mailbox.h](mailbox.h) defines the LE32 wire offsets, states, errors and the firmware C API. [service.c](service.c) owns the SAD CSRs. `usb_boot(&service)` initializes one epoch; `usb_poll(&service, status_read_budget)` handles at most one request. Neither needs a heap, IRQ, HAL timer or frame buffer pointer. Production polls up to one million status reads per launch; this is a progress bound, not milliseconds. A permanently stalled Avalon read needs an external watchdog/reset.

## Build, test, load

From the repo root on Windows (PowerShell, Python 3.8+):

```powershell
python software/usb/build.py
python -m pip install unicorn==2.1.4 pyelftools==0.33
python software/usb/test_elf.py
```

Set `$env:RVCC` to the full path of an RV32-capable bare-metal GCC if not discovered. Tested with Espressif riscv32-esp-elf GCC 15.2, using only RV32I/ILP32, no vendor libraries. Optionally set `$env:BSP_INCLUDE` to the absolute directory containing board `system.h`; otherwise [standalone/system.h](standalone/system.h) supplies the three fixed addresses. The linker is deliberately standalone in either case. Load `software/usb/out/usb-service.elf`'s PT_LOAD segment into **CPU on-chip reset RAM** (or initialize that RAM in the FPGA image); reset PC = 0, stack top = 0x1000. Do not load the ELF into the mailbox. Requires at least 4 KiB contiguous RAM at zero, interrupts disabled on reset, uncached Nios V/m MMIO/shared RAM, a common global SDRAM address map, and exclusive CPU control of the accelerator. The bitstream, not this ELF, fixes compute geometry; CSR ID confirms type, not geometry. Test runs the actual ELF with a modeled MMIO device and no mapped SDRAM. It does not simulate JTAG, RTL computation, bus latency or a physical board.

## Host transaction

The board build compiles the driver against the generated `.sopcinfo`. The mailbox advertises the lane and strip counts for either JTAG profile. With the fixed 11×11 window, the first valid coordinate is `(11 + lanes - 2, 10)`. Disparity begins at bit 15, spans five bits at 32 lanes and six bits at 64 lanes. Standalone firmware builds without `--sopcinfo` use the legacy 32-lane, three-strip profile.

1. Coordinate startup/reset with the CPU and accelerator; do not write requests during boot. For a warm restart, hold reset and invalidate mailbox magic via JTAG before releasing reset, or otherwise establish a fresh boot epoch. Retained magic alone cannot prove reboot. Wait for `magic=0x53414431`; verify ABI 1, geometry, slots, layout, and IDLE for a new epoch. Firmware clears stale requests before publishing magic. Do not attach by resetting a live session; ABI 1 assumes one cooperating host.
2. Reserve `[0x08000000,0x08384000)` in SDRAM. Each slot occupies 1,843,200 bytes. For slot `i` use `left=slot0+i*stride`, `right=left+307200`, `out=left+614400`. Write grayscale bytes one packed row at a time, lowest x in bits 7:0, word padding at each row end. The host may stage the **other** slot while the current one runs. Finish all JTAG writes of inputs, then write `request_slot`, then **last** write `request_seq`. Use ordered, completed 32-bit transactions (do not simply enqueue writes on independent channels). Only these two mailbox words are host writable after boot. Never write CSRs directly.
3. Use a fresh sequence each request (increment modulo 2^32 skipping zero); never reuse the most recently accepted sequence. Zero does not re-arm it. The firmware snapshots slot on a new doorbell and publishes BUSY before matching `ack_seq`. ACK means accepted, **not finished**. Do not submit again before completion. Read `completed_seq` first, then state/error if it matches. Until another request, a committed reply cannot change. Poll with a host deadline; inspect state/error while waiting as fatal faults deliberately have no completion. Avoid interpreting stale errors as the new request's result: correlate ACK with seq. On host deadline, keep buffers quarantined; resume polling the original request or reset, do not resubmit.
4. Matching DONE means output can be read. Pixel word at `out+4*(y*640+x)` uses the [SAD result format](../README.md). For `y<10` or `x<11+lanes-2`, ignore the entire word and synthesize the invalid border locally. Those words may retain prior frame data. Finish reading a slot before reusing it.

## Error and reset contract

| error | meaning | ownership |
|---:|---|---|
|0|no fault|Only matching DONE releases valid output.|
|1|invalid slot|Matching ERROR completion; no launch, correct the slot and use a new sequence.|
|2|wrong device ID at boot|Fatal; check address map/bitstream.|
|3|accelerator already busy|Fatal; another owner or incomplete reset.|
|4|accelerator config error after start|Fatal; no valid output.|
|5|status-read budget exhausted|Fatal; DMA may still be writing.|

Fatal errors publish ERROR, retain the previous `completed_seq`, and ignore further requests even if the accelerator later reports DONE. Stop touching both slots. Reset **accelerator, CPU and transaction path** together, ensuring old writes are drained or cancelled; establish a new boot epoch before reusing SDRAM. Restarting only the CPU, writing IDLE, or changing the sequence is not recovery. The service derives addresses from private constants and bounds-checks the slot; this guards against descriptor injection, not a malicious JTAG master with unrestricted bus access.
