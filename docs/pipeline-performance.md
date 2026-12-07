# Historical pipeline timing: START to the last pixel

This page and its frame-budget figure describe **commit `8d99bbc`**. Its SAD arithmetic was already pipelined; its controller serialized eligible columns. For the controller that overlaps issue and writeback, use the [streaming comparison](streaming-comparison.md).

**The baseline accelerator fills its first 11 stereo rows once, but it waits for a winner for every output pixel.** On a 640×480 pair with always-ready memory, the first answer is in RAM after **142.14 µs**. The complete frame takes **91.01 ms**. To explain the difference, follow the same run at three scales: one frame, one row buffer, one pixel.

![VGA frame-time budget on a common millisecond axis. Waiting for the winner takes 73.20 ms in both runs; loading the two eyes grows from 6.14 to 14.79 ms with delayed memory.](diagrams/vga-frame-budget.png)

## 1. Where did the 91 ms go?

| What the controller is doing | Always ready | Delayed memory | What counts here |
|---|---:|---:|---|
| Waiting for the current pixel’s winner | 73.198 ms | 73.198 ms | From the edge after an eligible column is issued through capture of its winner. The arithmetic pipeline is working during this wait. |
| Loading left and right row buffers | 6.144 ms | 14.787 ms | All 480 paired rows, including requests, stalls and responses. The initial fill is **part of** this number. |
| Issuing eligible columns | 5.631 ms | 5.631 ms | One issue for each of the 281,530 output pixels. |
| Writing results | 5.631 ms | 7.891 ms | Cycles presenting a result on the bus, including stalled attempts. |
| Scanning the left border and advancing rows | 0.404 ms | 0.404 ms | 41 history-building columns on each scanned row, plus frame/row control. |
| **START → DONE** | **91.007 ms** | **101.911 ms** | Each clock belongs to exactly one row above. Display times are rounded. |

Slower memory adds **10.904 ms**, not slower arithmetic: **8.643 ms** more loading and **2.261 ms** more writing. The largest baseline cost is the controller’s **one-pixel-at-a-time schedule** (80.4% of frame clocks waiting for a winner). That does *not* mean 80.4% of clocks can be removed. See the [streaming comparison](streaming-comparison.md) for that controller experiment.

## 2. Why isn’t there an answer immediately?

The window needs 11 rows from **both** eyes. At VGA each eye contributes 160 packed 32-bit words per row: **320 reads per stereo row**, or **3,520 reads / 14,080 bytes** for the first 11 rows. No complete window exists on the first 10 rows. On the 11th row the 32nd disparity looks 31 columns back and the window needs 10 further columns of history. The first answer therefore belongs to **(x=41, y=10)**, indexed from zero.

| Startup milestone, rising edge since START | Always ready | Delayed memory |
|---|---:|---:|
| First input read accepted | 2 | 2 |
| First complete stereo row in the buffer | 641 | 1,539 |
| All 11 stereo rows in the buffer | 7,051 | 16,939 |
| Scan starts at column 0 | 7,052 | 16,940 |
| Column 41 issued: first complete search | 7,093 | 16,981 |
| First result accepted by output RAM | **7,107 (142.14 µs)** | **16,995 (339.90 µs)** |

**Elapsed time vs. actual loading:** the first 11 rows spend 7,040 / 16,928 clocks in the loader. The 11-clock difference to the buffer-ready edge is one frame clear and ten row advances. After startup, the circular buffer keeps ten previous rows; **each subsequent output row needs only one new stereo row**, not eleven. Across the frame one stereo row costs **640 clocks (12.8 µs)** always ready, or **1,537–1,543 clocks (30.74–30.86 µs)** delayed. The 41-column horizontal warm-up repeats at every output row; the 11-row fill does not.

## 3. Follow pixel (41, 10) through the pipeline

Set a new stopwatch to zero at the edge issuing column 41. These are observations of **the same coordinate**, not the first pulse seen anywhere in a busy stage. Both VGA memory profiles gave the same offsets for this pixel.

| Clocks after issue | What is now available |
|---:|---|
| **+0** | The row memories return the left and right vertical columns after this edge. |
| **+1** | Left column aligned with all 32 right-image disparity taps. |
| **+2** | Absolute pixel differences registered. |
| **+6** | Vertical sums ready: the 11 differences per column have been added. |
| **+7** | All 32 complete 11×11 window costs ready. |
| **+12** | Minimum-cost disparity and its cost ready. |
| **+13** | Controller captures the winner and presents its output write. |
| **+14** | Output RAM accepts this first write. Later writes can stall. |

**Latency is not throughput.** It takes **12 clocks** to find this winner and **14** to store it. But the controller issues the *next* eligible column on the following edge. Inside the same row, measured over **281,060** consecutive VGA write pairs, results land every **15 clocks** always ready; with delayed memory the range is **15–18**, mean **15.402**. Row transitions are excluded from those intervals. Counting *all* frame clocks instead gives **16.16 / 18.10 clocks per written pixel**. The 32 lanes compare 32 candidate disparities for **one** pixel, not 32 output pixels.

## Does the result hold on larger and odd-width frames?

Each cell lists **always ready / delayed**. Load time covers all input rows; first write includes the initial fill, horizontal warm-up, computation and first store. Do not add these overlapping columns together.

| Complete input pair | Checked pixels per run | First write (µs) | All input loading (ms) | Whole frame (ms) |
|---|---:|---:|---:|---:|
| 640×480 shifted texture | 281,530 | 142.14 / 339.90 | 6.14 / 14.79 | 91.01 / 101.91 |
| 641×481 independent noise | 282,600 | 143.02 / 342.64 | 6.20 / 14.89 | 91.38 / 102.34 |
| 1282×1110 Aloe photographs | 1,365,100 | 283.82 / 681.44 | 28.50 / 68.60 | 438.98 / 490.02 |

Widening VGA from 640 to 641 needs a **161st packed word per eye per row**. The three padding bytes aren't image columns. In all six runs the issue-to-winner latency was 12 clocks. That is expected for this fixed 11×11, 32-disparity search: there is no early exit for a good match.

## Reproduce or audit the measurements

- [Exact counters for all six runs (CSV)](pipeline-counts.csv). `first_*` and `kth_row_ready` are edge labels; `*_cycles` are durations. `interval_sum / interval_count` is the within-row mean. Missing landmarks/extrema use −1; empty additive counts are zero (first-K fields require a complete group).
- [Passive stage probe](../tests/perf/stage_probe.svh): controller/bus activity is charged on edges 1 through DONE, inclusive; START is edge 0. Pipeline registers are observed **after** the edge has settled; a write is accepted **on** a rising edge. The probe never drives the design.
- [Independent timing model](../tests/perf/timing_oracle.py) predicts from dimensions, register depths and the memory rules, not from the RTL trace. The independent [pixel oracle](../scripts/frame_vectors.py) checks the SAD result and the [frame bench](../tests/perf/tb_frame_counts.sv) checks every write and untouched border. The six runs checked **3,858,460** output words in total.
- The two [memory profiles and photo sources](verification.md#reproduce-the-counts) are deterministic test cases, not measured SDRAM or best/worst-case guarantees. Verilator 5.020, 8-bit grayscale, simulated 50 MHz (20 ns/clock). No CPU preparation, image file loading, cache maintenance, polling, or display time is included. No board or depth-accuracy claim.

To reproduce these historical numbers, use a separate checkout of `8d99bbc`. From that checkout’s root, with Python 3.10+, NumPy, Pillow, Verilator 5 and a C++ toolchain:

```sh
python scripts/run_frame_counts.py --sim verilator
python scripts/run_frame_counts.py --sim verilator --photos aloeL.jpg aloeR.jpg
python scripts/report_pipeline.py build/frame-counts/vga-shift/verilator.json build/frame-counts/odd-noise/verilator.json build/frame-counts/photos/verilator.json --csv build/frame-counts/pipeline.csv
```

The last command checks the timing model before exporting **measured** records. For a quick check without the photographs, use `--sim iverilog --case mini` and pass `build/frame-counts/mini/iverilog.json` to the same report script. See the [design walkthrough](design.md) for the corresponding RTL blocks.
