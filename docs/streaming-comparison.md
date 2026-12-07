# One output pixel per clock: serial vs. streaming issue

**What changed:** the [controller](../rtl/stereo_sad_accel.sv) no longer waits for one pixel's winner and its memory write before issuing the next eligible column. The row memories, SAD lanes, minimum tree, result format and software interface are unchanged. The [baseline at `8d99bbc`](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/tree/8d99bbc) is non-pipelined **across eligible pixels**. Its arithmetic was already pipelined. This comparison isolates the controller schedule, not the effect of removing arithmetic registers or using fewer lanes.

## Measured: frame time versus output cadence

**On VGA, every one of 281,060 adjacent within-row writes was one clock apart with ready memory.** The serial schedule needed 15 clocks between the same writes. The first output still landed at edge 7,107 (142.14 µs). After filling the pipeline, pixel `(41,10)` wrote at 7,107 and `(42,10)` at 7,108; previously the second write was at 7,122. The gain is in throughput, not first-result latency.

| Stereo pair | Memory | Serial clocks | Streaming clocks | Streaming ms at 50 MHz | Frame speedup |
|---|---|---:|---:|---:|---:|
| 640×480 shifted texture | Ready | 4,550,371 | 615,531 | 12.311 | 7.39× |
| 640×480 shifted texture | Delayed | 5,095,567 | 1,199,335 | 23.987 | 4.25× |
| 641×481 independent noise | Ready | 4,569,028 | 619,222 | 12.384 | 7.38× |
| 641×481 independent noise | Delayed | 5,117,099 | 1,206,297 | 24.126 | 4.24× |
| 1282×1110 Aloe photographs | Ready | 21,949,051 | 2,853,051 | 57.061 | 7.69× |
| 1282×1110 Aloe photographs | Delayed | 24,500,756 | 5,592,894 | 111.858 | 4.38× |

**Why not a 15× faster frame?** The accelerator still shares one memory port for both images and the output. On ready-memory VGA, paired input loads alone occupy 307,200 of 615,531 clocks; each output row also has a left border to scan and a pipeline to drain. At 50 MHz the modeled VGA rate is **81.23 stereo pairs/s** when ready and **41.69 pairs/s** with delays. Delayed-memory VGA writes were 1–4 clocks apart (mean 1.539), not one per clock unconditionally. [Raw bus and stage measurements](streaming-counts.csv) · [archived serial measurements](pipeline-counts.csv).

## What counts as a result?

Only a rising edge with `avm_write && !avm_waitrequest` counts. For every result in the interior of a row after its first accepted write, the next address and expected disparity/SAD word must appear **on the next clock** under always-ready memory. Row transitions do not belong to that test; they **do** count toward frame time. At 640×480 the first result belongs to `(41,10)`, not `(0,0)`.

## Why stalled memory does not lose winners

The [control walkthrough](modules/stereo_sad_accel.md) follows three events: reserve a result slot when issuing an eligible column, fill it when the winner arrives, and release it only when the bus accepts the write. All three can occur on the same clock for different pixels. Only 16 result slots are needed for the default 11×11, 32-lane geometry. If the bus stops, the head data and address hold, reserved winners can finish, and issue pauses before the ring overflows. No `waitrequest` is routed through all 32 arithmetic lanes. At row end, the controller drains the last **accepted write** before clearing history or loading new input.

## Verification and review

- The full Icarus regression passed all **157 cases**; the fault-sensitivity suite and all five focused accelerator configurations also passed.
- The six full-frame runs checked **3,858,460 accepted words** against independent raw-pixel SAD results. The streaming and baseline input and expected buffers were byte-identical. The new runner also walks each accepted-write trace in raster order; matching only a cycle total would not detect a duplicated or reordered pixel.
- Icarus and Questa independently reproduced the same 19×15 A/B result: **2,266 → 706** clocks ready and **2,787 → 1,212** delayed, with all 169 output words checked per run. Under ready memory the first write was unchanged at edge 80; successive within-row writes changed from 11 clocks apart to one.
- The [controller bench](../tests/rtl/tb_stereo_sad_accel.sv) holds writes through long stalls, checks the last write before DONE, resets with pending work, and restarts with different data and base addresses. Four targeted bad-controller variants (no credit limit, release on offer, serial issue, early row drain) were detected. Both generated Nios V/m firmware checks passed in Questa on shared on-chip RAM.
- **Design review:** keeping the existing free-running arithmetic plus one reserved result ring avoids broadcasting a stall enable to every SAD register, and is smaller than buffering a full result row. Correctness depends on reserving **before** issue and waiting for retirement of the final reservation, not merely an empty queue on the current edge.

**Hardware cost, after fitting:** both standalone controllers were mapped, fitted and timed with Quartus Prime Lite 22.1std for Cyclone IV E `EP4CE115F29C7`, 640×480, 11×11, 32 lanes, with the same 20 ns clock constraint.

| Post-fit metric | Serial | Streaming |
|---|---:|---:|
| Logic elements | 28,585 | 28,656 |
| Registers | 15,588 | 15,612 |
| Memory bits | 122,880 | 123,216 |
| Worst internal-clock setup slack | +6.530 ns | +7.096 ns |
| Worst internal-clock hold slack | +0.171 ns | +0.147 ns |

The streaming design meets the modeled internal 50 MHz constraint. Neither fit measures DE2-115 SDRAM or board-level throughput. To repeat, use `python scripts/check_row_buffer_synthesis.py --top accel` in each checkout, then `quartus_fit row_memory` and `quartus_sta row_memory` in the generated project.

## Reproduce

Use Python 3.10+, NumPy and Verilator 5 with Make and a C++ compiler. From the repository root:

```sh
python scripts/run_frame_counts.py --sim verilator --out-dir build/stream-compare
python scripts/report_pipeline.py build/stream-compare/vga-shift/verilator.json build/stream-compare/odd-noise/verilator.json --baseline docs/pipeline-counts.csv --csv build/stream-compare/stream.csv
```

For the photographs, use the [two unmodified Aloe files](verification.md#reproduce-the-counts), install Pillow, and pass `--photos aloeL.jpg aloeR.jpg` to the frame runner. Add `build/stream-compare/photos/verilator.json` as the third input to the reporter to regenerate all six rows. To rebuild the old design without changing this checkout, run `git worktree add --detach ../sad-serial 8d99bbc`, then run the frame command from that worktree. Both versions use the same deterministic inputs, signed pixel-difference oracle, address layout and memory profiles. Profile 0 is always ready with a next-edge read response; profile 1 blocks requests on `edge % 7 < 2 || edge % 11 == 4`, with read responses three edges after acceptance. START is edge zero; elapsed clocks end at DONE. At 50 MHz, divide clocks by 50,000 for milliseconds. This is accelerator-only RTL simulation, not camera-to-display or board timing.
