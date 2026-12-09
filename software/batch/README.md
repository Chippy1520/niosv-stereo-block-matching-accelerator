# Nios V/m batch firmware

[Wire contract](../../docs/batch-protocol.md) · [engine API](batch.h) · [board adapter](board.c) · [reset entry](start.S) · [service](native_service.c)

From the repository root, with Python and native GCC (`CC` override):

```
python software/batch/test_engine.py --full
```

This compiles the actual engine with the independent `tests/batch/backend.c` and checks all output bytes against `tests/batch/wire.py`. It models CSR completions during transmission; it does not simulate USB hardware or SAD arithmetic. The optional cross-build uses an RV32I/ILP32 GCC (`RVCC` override) and `software/usb/standalone/system.h` by default (`BSP_INCLUDE` override):

```
python software/batch/build.py --core
python software/batch/build.py
python software/batch/build.py --vid "$AUTHORIZED_VID" --pid "$AUTHORIZED_PID"
```

Outputs: `build/batch-fw/batch-core.o` (relocatable, expects USB and linker symbols) and `build/batch-fw/batch-service.elf` (reset RAM executable). The no-ID ELF is a link check only: the native driver refuses to enumerate without assigned IDs. Building the ELF does not embed it or program the board. Requires the native USB peripheral/profile, **not** the JTAG mailbox-only configuration. Reserve all reset RAM for this firmware: linker allows 64 KiB total and checks at least 8 KiB free for stack. BSS is cleared at entry. Initialized data is embedded in reset RAM.

For the 64-disparity CYPRESS target, the build selects [the HPI transport](cypress_usb.c) and embeds a locally supplied Terasic PCD image. Build and program it with the [Cypress demo guide](../../docs/cypress-demo.md).

## Integration contract

`batch_init(struct batch *s, const struct batch_io *io, uint32_t poll_budget)` requires one exclusive caller, live callbacks, aligned uncached RAM of at least `B_BYTES`, and a quiescent device/clean transport epoch. `int batch_step(struct batch *s)` blocks for one command and its complete reply; `B_OK` permits another call. Error codes in `batch.h` latch: further calls touch neither transport nor accelerator. No abort, resume, or guessed USB byte-stream resynchronization. A different nonzero session may BEGIN after final ACK; mid-batch replacement is an error. After failure reset the transport and accelerator together before restarting the firmware. Startup checks ID and busy before accepting writes. Native functions are defined by the separately owned `native_usb.h`: exact-length blocking read/write (zero or full byte count accepted), negatives fatal. Buffers passed to write may be reused when it returns; the backend must have consumed/copied them.

Library `[0x08000000,0x0ba98000)`: 100 sequential left/right pairs; the first `count` are populated and CRC-committed. Scratch A `[0x0ba98000,0x0bbc4000)`; B `[0x0bbc4000,0x0bcf0000)`. Do not share with mailbox or another SDRAM client. With one scratch, either block the next compute until send/ACK or retain a packed map and pay for another full-frame copy. Two word-result slots let compute proceed directly into the other slot while the CPU packs and transmits 512-byte chunks. No packed frame buffer or result queue. Delayed ACK prevents recycling. Shared SDRAM contention can reduce overlap; simulated scheduling is not a throughput measurement.

Timer: Intel 22.1std Nios V/m timer/software-interrupt agent `0x11000`, `mtime` low word at +8, board clock 50 MHz. Subtract ticks modulo 2^32, only for intervals shorter than one wrap. START is sampled before submission. Nios records its first DONE observation between 512-byte output chunks or while waiting for that frame. Blocking I/O or waiting for the previous ACK may postpone an observation, so these are not hardware cycle counts for SAD alone. Poll budget counts status reads, not timer ticks. CPU fences order uncached MMIO and SDRAM; they do not provide cache maintenance on a different CPU profile.
