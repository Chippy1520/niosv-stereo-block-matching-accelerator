# Verification and frame timing

For current scheduling and measurements, see the [single-core streaming comparison](streaming-comparison.md) and the [horizontal-strip sweep](strip-comparison.md). The [historical pipeline walkthrough](pipeline-performance.md) explains the arithmetic latency and the older controller’s write cadence.

**Check the streaming writer:** `python scripts/run_tests.py --suite accel` runs the [controller bench](../tests/rtl/tb_stereo_sad_accel.sv). It checks accepted writes in raster order and, with ready memory, requires consecutive interior pixels of the same row to land on consecutive edges. Long stalls test a different property: the presented word must stay stable, and a stalled final word must not allow early completion.

## Historical frame counts (`8d99bbc`)

The table and cycle breakdown below are from the serial **controller schedule**, not from unpipelined SAD arithmetic. They are not streaming-controller results.

The [frame bench](../tests/perf/tb_frame_counts.sv) starts the actual accelerator through its CSR port. **START is edge 0; the count ends on the rising edge that sets DONE.** Reset, CPU setup/polling, file I/O and simulator runtime are excluded. Each run checks every accepted write against an [independent pixel oracle](../scripts/frame_vectors.py) and verifies that border locations remain untouched.

All large runs use 8-bit grayscale, an 11×11 window and 32 disparities. Reads and writes are accepted **32-bit words**, not attempts. Time in parentheses is simulated at 50 MHz (20 ns per clock), not a DE2-115 measurement.

| Full stereo pair | Reads / frame | Checked writes / frame | No stalls: clocks (ms) | Delayed: clocks (ms) |
|---|---:|---:|---:|---:|
| Shifted texture, 640×480 | 153,600 | 281,530 | 4,550,371 (91.007) | 5,095,567 (101.911) |
| Independent noise, 641×481 | 154,882 | 282,600 | 4,569,028 (91.381) | 5,117,099 (102.342) |
| Aloe photos, 1282×1110 | 712,620 | 1,365,100 | 21,949,051 (438.981) | 24,500,756 (490.015) |

**Where VGA time goes.** The first valid bottom-right coordinate is `(41,10)`. Two eyes × 480 rows × 160 packed words gives 153,600 reads; 599 interior columns × 470 rows gives 281,530 writes. With no stalls, each valid output accounts for **15 clocks**: the controller waits for a winner and its write before issuing the next interior column. The first store is at edge 7,107; the last is two clocks before DONE. The delayed run adds exactly 545,196 clocks: 124,963 stalled reads + 113,033 stalled writes + 307,200 extra read-response waits. The 32 lanes evaluate 9,008,960 candidate windows for the VGA interior; that is a count of logical matches, not serial clock cycles.

**Memory profiles.** `0`: always ready, read response at acceptance +1. `1`: `waitrequest` is high when `edge % 7 < 2` or `edge % 11 == 4`, and a read responds at acceptance +3. Held commands count as stalls, never as additional transfers. [All counters (CSV)](frame-counts.csv) include first/last store and response counts. Matching the oracle establishes implementation correctness for this SAD rule, not stereo depth accuracy against ground truth.

### Reproduce the counts

To reproduce the archived tables, use a separate checkout of `8d99bbc`. From its root, use Python 3, NumPy and Verilator 5 with a C++ compiler and Make. `--sim questa` uses Questa instead. The small `--case mini` also runs with `--sim iverilog`.

```sh
python scripts/run_frame_counts.py --sim verilator
```

The default runs the shifted texture and odd-width noise under **both** profiles. For the photo case, download [aloeL.jpg](https://raw.githubusercontent.com/opencv/opencv/4.10.0/samples/data/aloeL.jpg) and [aloeR.jpg](https://raw.githubusercontent.com/opencv/opencv/4.10.0/samples/data/aloeR.jpg) from OpenCV 4.10.0, install Pillow, and run:

```sh
python scripts/run_frame_counts.py --sim verilator --photos aloeL.jpg aloeR.jpg
```

The [runner](../scripts/run_frame_counts.py) writes logs and per-profile JSON under `build/frame-counts/`; the photo run also saves the accepted output memory as `photos/observed.hex`. No scaling, cropping or geometric rectification is applied. The oracle sums raw absolute differences by rectangle, checks itself against direct window sums on tiny cases, and breaks ties toward lower disparity.

## Which checks cover which boundary?

These recorded outcomes describe the baseline checkout. Commands are provided so a different revision can be tested rather than assumed to pass.

| Boundary | Evidence | Reproduce |
|---|---|---|
| Standalone blocks → integrated RTL | **157 cases passed**. Includes empty interiors, odd packing, full-width rows, resets and backpressure. | `python scripts/run_tests.py --timeout 1800` (`--suite accel` for controller only) |
| Independent datapath replay | Three separately generated schedules check bubbles, one-eye loads and bank reuse. | [Replay instructions](../tests/independent_control/README.md) |
| Fault detection | Rejected 38 design faults, nine guard violations, five caller faults and four further control RTL mutants. | `python scripts/check_test_sensitivity.py` |
| Nios V/m → Avalon → shared RAM | Both firmware images reported success in Questa. One checked all 285 positions of a 19×15 frame; the other exercised busy rejection, invalid configuration and timeout/resume without restarting. | [Generate the subsystem and run the firmware](../hardware/README.md#run-the-cpu-comparison-in-questa) |
| Documentation | Each of 14 functional modules has a matching source snapshot and registered standalone bench. Links and diagrams are checked. | `python scripts/check_walkthrough.py` |

## Historical Quartus results (serial controller)

**Standalone accelerator:** Quartus Lite 22.1std, Cyclone IV E `EP4CE115F29C7`, 640×480, 11×11, 32 lanes, 20 ns constraint. Post-fit: **28,585 logic elements, 15,588 registers, 122,880 memory bits**. Worst internal-clock setup/hold slack: **+6.530 / +0.171 ns**. The previous fit used 28,631 logic elements and 15,620 registers. To reproduce, run `python scripts/check_row_buffer_synthesis.py --top accel`, then `quartus_fit row_memory` and `quartus_sta row_memory` in the generated project.

**Nios subsystem:** the generated 19×15 example uses **64 KiB of on-chip RAM**, not board SDRAM. All twelve generated accelerator RTL files matched the working sources. Analysis & Synthesis reported 8,962 logic elements and 529,472 memory bits **before fitting**. Neither result establishes external SDRAM timing, board frame rate or CPU speedup.
