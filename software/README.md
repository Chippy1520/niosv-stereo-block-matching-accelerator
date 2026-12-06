# Nios V software interface

[`shared_ram_smoke.c`](shared_ram_smoke.c) is a complete working example: prepare a frame, submit it once, wait in slices, and check every output word, including untouched borders. [Build and run it in Questa](../hardware/README.md#run-the-cpu-comparison-in-questa).

## Submit once, then wait

Include the generated BSP’s `system.h` for `SAD_BASE` and [`stereo_sad.h`](stereo_sad.h) for the driver. With prepared buffers:

```c
enum sad_result rc = sad_start(SAD_BASE, left_bus_addr, right_bus_addr, out_bus_addr);
if (rc != SAD_OK) return rc;       /* no job submitted by this call */
do {
    rc = sad_wait(SAD_BASE, 64);  /* up to 64 status reads; no writes */
} while (rc == SAD_TIMEOUT);      /* resume the same frame */
if (rc != SAD_OK) return rc;
/* Invalidate cached output here before reading it. */
```

* `sad_start` checks buffer alignment, device ID and busy, returning `SAD_BAD_ADDRESS`, `SAD_WRONG_DEVICE` or `SAD_IN_USE` on failure. `SAD_OK` means submitted. Keep one owner through completion: busy is not a lock, DONE is sticky and there is no job ID.
* `sad_wait` polls an already submitted job. Its budget counts status reads, not time: one polls once; zero returns `SAD_TIMEOUT` without MMIO. A stalled or unmapped access can hang or fault. On timeout, retain the buffers and **resume with `sad_wait`**. A stuck transfer needs coordinated system reset.
* `sad_run(csr, left, right, output, poll_budget)` combines start and wait. A positive-budget timeout leaves the job submitted. With zero budget it performs no MMIO and submits nothing: misalignment returns `SAD_BAD_ADDRESS`, otherwise `SAD_TIMEOUT`.

## Shared memory ABI

The CSR base is CPU-visible. The three buffer bases are **accelerator-visible 32-bit byte addresses**, not necessarily CPU pointers. The example can cast its static arrays only because both managers map the same uncached RAM at zero. Reserve disjoint word-aligned ranges outside code, stack and other data. The driver cannot check ownership, translation, capacity, overlap or end-address wrap; check ranges using wide arithmetic.

* Each input contains `4 * ceil(W/4) * H` bytes. Pack the lowest x in bits 7:0 and pad the final word of **each row**.
* Output takes `4 * W * H` bytes. Only `y >= K-1, x >= K+LANES-2` are written, at byte offset `4*(y*W+x)`. Clear output before launch if borders should read zero. Bit 31 marks a valid record. The low `8+ceil(log2(K*K))` bits hold SAD; the next `max(1,ceil(log2(LANES)))` bits hold disparity. Geometry is fixed at HDL generation.
* Use uncached CSRs. For cached shared RAM, isolate buffers on cache-line boundaries, clean both inputs and any dirty output lines (including precleared borders) before START. Do not access device-owned buffers until completion; invalidate output before CPU consumption. Use your BSP's cache operations. RISC-V fences order accesses; they **do not** write back or invalidate cache lines.

## CSR register map

Use full-word `IORD_32DIRECT` / `IOWR_32DIRECT` with **byte offsets**, not the word index on `sad.csr.address`.

| Byte offset | Read | Write |
|---:|---|---|
| `0x00` | Bit 0 busy, bit 1 sticky done, bit 2 configuration error | Bit 0 requests start when idle |
| `0x04`, `0x08`, `0x0c` | Configured left, right, output byte bases (also readable when busy) | Idle only; checked for alignment at START |
| `0x10` | ID `0x53414431` (`SAD1`) | Ignored |
| `0x14` | Scratch | Scratch, including when busy |

An aligned start clears old done/error. An idle misaligned start sets error without launching and can leave old done set: test error **before** done. Completion means `!busy && done`, not just idle. No interrupt, abort or done-acknowledge register.

**MMIO ordering:** the driver fences buffer stores and base writes before START, START before polling, and completion before buffer access. The first poll need not observe BUSY. This direct Avalon path needs no per-base readback; posted-write bridges must provide equivalent ordering and drain guarantees. For diagnostics, fence a write before reading the same endpoint back. Scratch or base readback does not establish completion.
