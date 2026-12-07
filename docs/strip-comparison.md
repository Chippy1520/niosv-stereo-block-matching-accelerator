# Horizontal strips: how many stereo cores share one memory port?

**Three cores finish a VGA stereo pair in 9.000 ms with ready memory and 14.273 ms with delayed memory.** Two cores finish only 0.030 ms later on ready memory, but 1.499 ms later with delays. These are simulated START-to-DONE times at 50 MHz, not measurements on a DE2-115 board. Each core searches all 32 disparities with the same 11×11 window; only its assigned rows change.

## From serial issue to three strips

| Controller on the same VGA input and port | Ready memory | Delayed memory | What changed |
|---|---:|---:|---|
| Historical serial issue | 91.007 ms | 101.911 ms | Wait for each pixel's accepted write before issuing the next eligible pixel. |
| Streaming, one core | 12.311 ms | 23.987 ms | Overlap eligible columns in the existing arithmetic pipeline. |
| Streaming, three cores | **9.000 ms** | **14.273 ms** | Overlap work on different row bands; still accept at most one memory command per clock. |

Most of the gain came from **streaming within one core** (7.39× ready, 4.25× delayed). Adding two more cores gave another **1.37× / 1.68×**, not 3×. For the serial and streaming baselines, see the [single-core experiment and raw counters](streaming-comparison.md).

**Pixel latency is not frame time.** On one streaming core with ready memory, the first eligible column issues at edge 7,093 and its winner appears at edge 7,105: **12 clocks, or 240 ns**. The first *accepted write* is at edge 7,107, **142.14 µs after START**, including row-buffer fill. Subsequent within-row writes are **20 ns apart** with ready memory, **20–80 ns apart** with delays. Those intervals describe one core, not the arrival order of interleaved strip writes.

## Whole-frame measurements

For other frame sizes and a physical camera-spacing comparison, see [camera baseline and QVGA–1080p timings](resolution-timing.md).

[Raw strip counters, including first/last writes and bus stalls](strip-counts.csv)

Verilator, 640×480 shifted texture, START to DONE at 50 MHz. Each run checked all **281,530** disparity/SAD words against the original full-image pixel oracle, verified that no border was written and checked how many times each packed input word was read. P0 accepts every command and replies on the next edge. P1 holds commands on `edge % 7 < 2 || edge % 11 == 4` and replies three edges after an accepted read; the schedule is global, not per core.

| Cores | Reads per pair | Ready clocks | Ready ms | Delayed clocks | Delayed ms |
|---:|---:|---:|---:|---:|---:|
| 1 | 153,600 | 615,531 | 12.311 | 1,199,335 | 23.987 |
| 2 | 156,800 | 451,503 | 9.030 | 788,600 | 15.772 |
| **3** | **160,000** | **450,014** | **9.000** | **713,666** | **14.273** |
| 4 | 163,200 | 450,991 | 9.020 | 721,384 | 14.428 |
| 5 | 166,400 | 452,822 | 9.056 | 732,229 | 14.645 |

![Five pairs of bars on a common millisecond axis. Both memory profiles reach their minimum at three cores.](diagrams/strip-frame-times.png)

[Edit the frame-time chart in Excalidraw](diagrams/strip-frame-times.excalidraw). Each bar is START to group DONE; the first accepted pixel is a different measurement.

N=3 gives **1.37× ready / 1.68× delayed** compared with the cycle-identical N=1 bypass (111.11 / 70.06 simulated pairs/s). But it **does not improve time to the first pixel**: ready, 142.14 → 212.32 µs; delayed, 339.90 → 740.22 µs. Several cores now compete to fill their first windows. N=2 to N=3 saves only 0.33% of ready frame time, versus 9.50% delayed. An odd 19×15 noise frame independently favored three among N=1…4 under both profiles.

### Why more cores stop helping

Splitting rows does not divide memory traffic by N. All candidates write the same number of results; each additional VGA seam rereads ten rows of **both** images (3,200 additional word reads). N=3 already accepts 441,530 transfers in 450,014 ready clocks: the port is occupied **98.1%** of the time. N≥6 cannot beat the N=3 ready time with this implementation: already at N=6, the unavoidable reads plus writes exceed 450,014, even before any idle clocks. That lower bound does **not** establish an optimum for a different memory interface, geometry, lane count, or timing profile.

For delayed memory, N=6, 7, 8 and 9 took **745,438, 758,682, 770,646 and 784,293 clocks**, respectively. Larger N cannot beat N=3 on that profile: only 50 of every 77 edges accept a command. From START through edge 713,666 there are at most 463,419 such slots; ten cores already require 463,930 transfers. Traffic increases with every active band until the number of bands reaches the number of valid rows. Thus the untested larger counts are ruled out by bandwidth, not by extrapolating a trend.

### Where the seams go

![Three input bands overlap by ten rows at each seam. Their output ranges tile rows 10 through 479 without overlap.](diagrams/strip-row-ownership.png)

[Edit the row-ownership diagram in Excalidraw](diagrams/strip-row-ownership.excalidraw). The yellow prefix supplies the first window of each band; at an internal seam it is reread from each eye.

For N=3 the cores own global output rows **10–165, 166–322, 323–479**. They read **0–165, 156–322, 313–479** from each image, respectively. Every core starts its trailing window at local row 0; every valid global row belongs to exactly one core. No driver-side crop, input copy or output stitch is needed. The output image in RAM stays row-major, but writes from different bands can interleave on the wire. Wait for the group DONE before reading the whole result. See [wrapper and arbiter walkthrough](modules/stereo_sad_strips.md).

### How the cores share the port

![The host starts three cores. A round-robin arbiter selects one memory command and remembers which core owns a pending read response.](diagrams/strip-shared-port.png)

[Edit the shared-port diagram in Excalidraw](diagrams/strip-shared-port.excalidraw). A stalled write holds its address, data and grant. An earlier read can still return to its requester: the response goes to the saved reader, not to the core currently offering the write. The timeline illustrates the protocol; it is not a captured waveform.

## Does the result hold on other images?

| Independent input | Cores compared | Words checked per run | Ready: N=1 → N=3 | Delayed: N=1 → N=3 |
|---|---|---:|---:|---:|
| 19×15 noise, padded input rows, 3×3 window and 5 disparities | 1–4 | 169 | 706 → 451 clocks | 1,212 → 912 clocks |
| 1282×1110 OpenCV Aloe photographs, 11×11 window and 32 disparities | 1–4 | 1,365,100 | 57.061 → 42.208 ms | 111.858 → 65.785 ms |

Three was fastest **among the four measured counts** for both inputs and profiles. In all 30 runs, the bench checked **14,863,572 accepted output words** against SAD recomputed from the input pixels. The photograph test establishes agreement with that reference, not accuracy against ground-truth scene depth.

## Verification and simplification

In a separately generated 19×15 Nios V/m subsystem, both the reference-comparison firmware and API test passed in Questa at `N=1` and `N=3`; the multicore run checked the generated HDL parameter before simulation. That test uses on-chip RAM, not external SDRAM.

Seven external-port test geometries passed before and after simplification. The initial design loaded each child's three bases through a launch sequencer. The final version forwards the host's CSR writes directly and adds each band's constant byte offset to its memory addresses; a single group-busy flag blocks reprogramming until all children finish. No extra frame buffer, stitch pass or per-core memory port was added. Separate Questa runs exercised N=2, 3 and 4 with an unwritten left base at its reset value (zero). Four intentionally broken variants were rejected: wrong padded input stride, missing output offset, response delivered to the wrong core, and DONE on the first rather than last core.

## FPGA sizing: what has been verified?

The [previous standalone streaming core](streaming-comparison.md#verification-and-review) fitted in **28,656 logic elements**, with **+7.096 ns setup** and **+0.147 ns hold** slack on its internal 20 ns clock. The four-strip VGA configuration also completed all three Quartus 22.1std stages on `EP4CE115F29C7`. Synthesis estimated 120,684 logic elements; **after fitting**, it used **106,615 / 114,480 (93%)**, 62,438 registers and 492,864 memory bits. Worst internal setup and hold slack were **+5.250 ns** and **+0.118 ns**. These standalone fits do not certify three-core timing at another resolution, processor-system fit, board I/O or SDRAM throughput.

## Reproduce

- `python scripts/run_tests.py --suite strips` — four-state Icarus tests for correctness, CSR behavior, empty/uneven bands, long stalls and reset/restart.
- `python scripts/run_strip_sweep.py` — Verilator+NumPy: run VGA and odd-mini under both profiles at N=1…4. Add `--case vga --n 5 --out-dir build/strip-eval/extra` for the fifth candidate. The output CSV contains accepted transfers, delays and first/last output clocks. The original [single-core comparison](streaming-comparison.md) provides the pinned baseline.
- For Platform Designer use the existing component's `N` HDL parameter. The default `N=1` is a direct bypass; no driver or memory-map change is required. See [Nios V/m setup](../hardware/README.md).
- `python scripts/run_strip_sweep.py --case vga --n 6 7 8 9 --profile 1 --out-dir build/strip-eval/upper` checks the remaining delayed-memory candidates below the bandwidth cutoff.
- To repeat the photo run, use the [pinned OpenCV pair](verification.md#reproduce-the-counts) with `python scripts/run_strip_sweep.py --photos aloeL.jpg aloeR.jpg --n 1 2 3 4 --out-dir build/strip-eval/photos` (Pillow required).
- To fit one standalone configuration, create `build/strip-eval/rtl-ready` containing the output of `git hash-object rtl/stereo_sad_strips.sv`, then run `python scripts/fit_strip_sweep.py --n 3 --bin PATH_TO_QUARTUS_BIN`. The [fit runner](../scripts/fit_strip_sweep.py) records the input hashes, stage exit codes, and map/fit/TimeQuest reports separately. The device is `EP4CE115F29C7`; the constraint is an internal 20 ns clock, not an SDRAM I/O constraint.

These are accelerator measurements and standalone sizing tests, not measured DE2-115 SDRAM throughput or camera-to-display frame rates.
