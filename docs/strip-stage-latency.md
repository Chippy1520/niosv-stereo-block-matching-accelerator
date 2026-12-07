# Strip latency: one pixel from issue to accepted write

For **N=3, K=11, 32 disparity lanes**, the first eligible pixel of strip 0, global `(x,y)=(41,10)`, takes **12 clocks from column issue to winner**, then **one clock to enqueue**. Its shared-port write is accepted at **issue +14** in profile 0 and **issue +15** in profile 1 at all five sizes. These are edge differences, not inclusive stage counts. The compute latency is fixed for this configuration; the queue-to-accept delay is a measurement of this transfer, not a bound for later pixels.

## What happens to that pixel

One `clk`, 20 ns period (50 MHz simulated). Edge `t` samples the core's `issue_column` with the target coordinates. Handshakes are observed **at** the rising edge, registered data **after** that edge's nonblocking updates. This matters at both ends: the RAM read registers on the issue edge, and a registered queue entry cannot be accepted retrospectively on the edge that creates it.

| Edge relative to `t` | Observation for `(41,10)` |
|---:|---|
| 0 | Issue, pending RAM-read tag and column valid; first output slot reserved (not yet produced). |
| +1 | Left delay and right shift taps aligned; `(x,y)`, valid, left column and all 32 right columns checked. |
| +2 | Absolute differences registered; lane 0's eleven rows plus zero padding checked. |
| +3, +4, +5, +6 | Vertical add levels 1–4, one clock each; every active group sum in lane 0 checked. Level 4 is the column total, not an extra stage before it. |
| +7 | Horizontal window result. Every lane's full 11×11 cost checked against raw pixels, together with full-search enable and engine tag. |
| +8, +9, +10, +11, +12 | Comparator levels 1–5 (16, 8, 4, 2, 1 group winners). Every group's valid, disparity and cost checked. |
| +12 | Winner tag `(41,10)` and packed word `0x80039df1` visible **on the last comparator edge**. Packing adds no register. |
| +13 | First result produced into slot 0; slot contents, produced and retired pointers checked. |
| +14 / +15 | Shared `write && !waitrequest` at the exact target address (profile 0 / 1); strip-0 grant, data, child handshake and subsequent retirement checked. |

Clock continuity here means two different things. First, after the initial row load, strip 0 issued `x=0..41` at consecutive clocks on row 10; those early columns populate the disparity taps and horizontal history. Second, the eligible beat's arithmetic results were present at every listed edge without a bubble. Neither implies uninterrupted issue for the whole frame, or one shared write per clock per strip. The backend has tags parallel to arithmetic, not an `(x,y)` register inside every adder. To distinguish a neighboring valid beat from the target, the probe checks values calculated from address-dependent bytes, not just a run of asserted valid bits. No latency is attributed to a tag moving between strips: all three strips run, but this result stays in strip 0.

## Elapsed fill from START (not arithmetic depth)

Absolute rising-edge labels below use the [frame-count bench](../tests/perf/tb_strip_counts.sv) convention: accepted CSR START = 0. `scan` is the first strip-0 issue (`x=0`); `issue` is the first eligible issue. The last column is simulated elapsed time to accepted output, **not** host simulation runtime or board timing. Profile 0 has no external stalls and a next-edge read response. Profile 1 returns reads three edges later and asserts waitrequest when `edge % 7 < 2` or `edge % 11 == 4`.

| Size | Profile | START→scan | START→issue | START→winner | START→queue | START→accept | START→accept (µs) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 320×240 | 0 | 5281 | 5322 | 5334 | 5335 | 5336 | 106.72 |
| 320×240 | 1 | 18475 | 18516 | 18528 | 18529 | 18531 | 370.62 |
| 640×480 | 0 | 10561 | 10602 | 10614 | 10615 | 10616 | 212.32 |
| 640×480 | 1 | 36955 | 36996 | 37008 | 37009 | 37011 | 740.22 |
| 960×540 | 0 | 15841 | 15882 | 15894 | 15895 | 15896 | 317.92 |
| 960×540 | 1 | 55435 | 55476 | 55488 | 55489 | 55491 | 1109.82 |
| 1280×720 | 0 | 21121 | 21162 | 21174 | 21175 | 21176 | 423.52 |
| 1280×720 | 1 | 73915 | 73956 | 73968 | 73969 | 73971 | 1479.42 |
| 1920×1080 | 0 | 31681 | 31722 | 31734 | 31735 | 31736 | 634.72 |
| 1920×1080 | 1 | 110875 | 110916 | 110928 | 110929 | 110931 | 2218.62 |

The wait before scan is real work: the three controllers fetch their bands over the shared port; strip 0 must populate eleven complete left/right rows before scanning. The test supplies packed words on accepted reads and starts from reset, without initializing internal RAM or forcing FSM state. It stops at the target acceptance, not DONE. All ten accepted-edge labels independently match the N=3 `first_write` entries from the photographic full-frame runs in [resolution-counts.csv](resolution-counts.csv).

## Reproduce and interpret

With `iverilog` and `vvp` on PATH, run `python -B scripts/run_strip_latency.py` from the repository. The [runner](../scripts/run_strip_latency.py) compiles the [probe](../tests/perf/tb_strip_latency.sv) for each actual W/H, runs both bus profiles, and compares to the full-frame CSV. Scratch executables and logs go under `build/usb-handoff/latency/`. Verified with Icarus 13.0; RTL inspected at `1d53861` (no working-tree RTL diff). The runner's synthetic stereo pattern is independent of those photographs. RTL landmarks: [frontend](../rtl/stereo_frontend.sv), [column reduction](../rtl/column_sad.sv), [window](../rtl/column_sum_buffer.sv), [backend tags](../rtl/sad_search_backend.sv), [comparator](../rtl/comparator_tree.sv), [queue/controller](../rtl/stereo_sad_accel.sv), [shared port](../rtl/stereo_sad_strips.sv).

These are logical RTL boundaries crossed by one transaction over multiple clocks. A fitted static-timing path measures propagation between particular launch and capture endpoints within a timing constraint; it does not traverse these twelve clocks as a single combinational path. This probe measures neither critical-path delay nor Fmax, USB latency, sustained throughput or full-frame completion.
