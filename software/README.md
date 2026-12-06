# Driving the stereo SAD accelerator from Nios V

For a complete example, read [`shared_ram_smoke.c`](shared_ram_smoke.c): fill the two images, call `sad_run`, then compare every word against a direct K×K search. [Build and run it with the CPU model](../hardware/README.md#run-the-cpu-comparison-in-questa).

Include `system.h` from the BSP generated for **your** system and [`stereo_sad.h`](stereo_sad.h). For an instance named `sad`, confirm `SAD_BASE` in `system.h`; do not guess the address. The following call assumes buffers have already been reserved and prepared:

```c
enum sad_result rc = sad_run(SAD_BASE, left_bus_addr, right_bus_addr,
                             output_bus_addr, poll_budget);
```

The CSR base is CPU-visible. The other three arguments are **accelerator-visible byte addresses**. Check the memory map for both managers; a heap or virtual address is not automatically a usable bus address. Reserve three disjoint, word-aligned ranges in shared RAM, outside application code, stack and BSP data. Check sizes and end addresses in wide arithmetic; no range may wrap the 32-bit address bus. Serialize callers.

* Each 8-bit input takes `4 * ceil(W/4) * H` bytes. Pack the lowest x in bits 7:0 and pad the last word of **each row**, not just the end of the frame.
* Allocate `4 * W * H` output bytes. Clear the output before launch if invalid borders should read zero. Only `y >= K-1, x >= K+LANES-2` are written, at byte offset `4*(y*W+x)`. Bit 31 marks a valid record. The low `8+ceil(log2(K*K))` bits hold SAD; the next `max(1,ceil(log2(LANES)))` bits hold disparity. Geometry is fixed at HDL generation, not set by software.
* Use an uncached MMIO mapping. Use uncached shared buffers or clean dirty inputs **and precleared output** before start, then invalidate output after completion before reading. Use BSP/platform-specific operations and cache-line-isolated buffers. CPU fences order accesses; they do not flush caches. No CPU writes to device-owned buffers. A timeout does **not** cancel an active job: keep ownership with the device until idle or coordinated system reset.

| Byte offset | Read | Write (32-bit only) |
|---:|---|---|
| 0x00 | bit 0 busy, bit 1 sticky done, bit 2 configuration error | bit 0 starts when idle |
| 0x04/08/0c | configured left/right/output base, including while busy | byte bases, idle only; alignment checked at start |
| 0x10 | ID `0x53414431` (`SAD1`) | ignored |
| 0x14 | scratch | scratch, also when busy |

Accepted start clears old done/error; misaligned start sets error without launching, so check error before interpreting done. There is no done acknowledge or interrupt. [`sad_run`](stereo_sad.h) checks identity, alignment and busy, starts one job and polls with a finite budget; choose that budget for the job size and memory latency. On an unmapped or hung CSR bus a CPU load itself can fault or stall: a poll budget cannot fix a bus fault.
