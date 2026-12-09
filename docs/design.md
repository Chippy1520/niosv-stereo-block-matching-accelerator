# From the paper sketch to one disparity result

**For a module-by-module explanation, start with the [full paper-core schematic and code walkthrough](paper-core-to-rtl.md).** Its numbered blocks link to the implemented logic, including the two row stores and their RAM banks, the broadcast and the inside of one engine. The smaller drawing below is the overview.

The team’s sketch asks: **why fetch the same left window for every disparity?** Store recent rows from both images. Delay the left column by one register and broadcast it; shift right columns through taps so engine `d` sees the column `d` positions earlier on the same row. Compare all costs for that left coordinate.

![Paper design: paired row stores, left-column fan-out, right-column taps, disparity engines and a minimum selector](diagrams/paper-core.png)

[Editable diagram](diagrams/paper-core.excalidraw) · [Original feasibility report (PDF)](stereo_block_matching_feasibility_report.pdf). “Paper design” means the team's initial block plan, not a published circuit. Scharstein and Szeliski's *A Taxonomy and Evaluation of Dense Two-Frame Stereo Correspondence Algorithms* (2002), cited in the report, is background on stereo matching, not the source of this sketch.

| On paper | In this implementation |
|---|---|
| The sketch illustrates 32 engines for disparities 0–31. A smaller bank could search in passes and merge the winners. | One engine per disparity from 0 through `LANES−1`; the bank and comparator tree exist. Reducing `LANES` narrows the search. There is no replay scheduler or cross-pass best map. |
| A controller pairs the images, tracks coordinates, drains rows and returns winners to memory. | A central frame controller now does this. It loads one left word and then its right partner, scans a complete row, and buffers interior winners in issue order until memory accepts them. |
| Nios V launches the accelerator; both access frames in external SDRAM. Ethernet ingress and VGA display are optional. | The [hardware guide](../hardware/README.md) covers the Avalon connection and the generated Nios V/m example: CPU and accelerator share **64 KiB of on-chip RAM**. Its [CPU comparison](../software/shared_ram_smoke.c) exercises the system in simulation, not the DE2-115 SDRAM pins, timing or bandwidth. |

## Follow pixel (6, 2) from RAM to RAM

The example below describes **SAD1**, the legacy record-output controller. In the selectable [SAD2 burst controller](modules/stereo_sad_burst.md), the spare row loads concurrently with the scan; two packed output rows let writes proceed independently of both.

In the [CPU example](../software/shared_ram_smoke.c) (19×15, `K=3`, five lanes, 8-bit pixels), the first comparable window ends at **(6, 2)**. The report uses the window centre; RTL tags its bottom-right pixel. Every candidate has a complete window when `y ≥ K−1` and `x ≥ K+LANES−2` inside the image.

| Stage | At (6, 2) |
|---|---|
| Load | Each row spans five words (20 bytes), lowest x in the low byte. `L(6,2)` is lane 2 of the word at `left_base + 44`. Padding is never scanned. |
| Pair | The left column holds rows 0–2, oldest byte low. Right taps correspond to x = 6, 5, 4, 3, 2. The example shifts by two: `L(6,2) = R(4,2) = 178`, so this pixel contributes zero to lane 2. |
| Sum | Each engine sums three absolute left/right differences vertically, then adds the previous two column costs. Taps feed engines before the common border so those costs are ready at x = 6. |
| Select | Direct 3×3 patch sums for disparities 0–4 are **784, 342, 0, 342, 684**. Disparity **2** wins. All lanes must be valid; ties favour the smaller disparity. |
| Write | Valid bit 31, disparity 2 above the 12 SAD bits, cost 0: **`0x80002000`**. Its address is **`output_base + 176`** (`4 × (2 × 19 + 6)` byte offset). Invalid cycles produce zero records, not border writes. See the [buffer layout](../software/README.md#shared-memory-abi). |

The controller loads three paired rows before the first scan. Each store has a spare bank, but this controller separates loading from scanning. The caller tracks the oldest bank and must never overwrite a live row, even on a bubble.

## Follow a stalled write and a row boundary

**Pipeline latency.** Count from the internal column read at edge `t`: RAM columns appear after `t`, aligned columns and tags after `t+1`; engines sample at `t+2`. Add `ceil(log2 K)` edges for vertical reduction, one for horizontal accumulation and `max(1, ceil(log2 LANES))` for minimum selection. Here the tagged winner appears **after `t+8`**, before write acceptance.

**Bus acceptance.** Suppose memory stalls the write for (6,2). Address, data and write stay stable; x=7 need not wait for that transfer. The scan may issue more eligible columns while it has credits. Each reserves one slot **at issue**, before its winner exists. Returning winners enter the buffer even during a stall. Only an accepted write removes the oldest word and returns its credit.

**Row boundary.** Drain through the last winner and its accepted write; clear horizontal history and tags on a **separate edge**. Rotate the oldest-bank index and load the next row, retaining overlapping rows. Frame clear instead discards in-flight work and suppresses reads and loads without erasing RAM; a new frame must reestablish bank ownership. For a frame with an interior, `done` follows final write acceptance and row cleanup. The [controller bench](../tests/rtl/tb_stereo_sad_accel.sv) checks stalls, duplicate writes, untouched borders and final-write completion.

**Why one bounded result buffer?** The serial controller at `8d99bbc` waited for every store before issuing the next eligible column. A queue that counts only *arrived* winners is unsafe: a long stall can fill it while more winners are still in flight. Reserving space for both groups bounds storage without adding stall logic to every arithmetic stage. A second queue or a whole-row store is unnecessary for correctness: winners already return in raster order. Buffering cannot make a stalled memory accept writes faster. See the [streaming comparison](streaming-comparison.md) for the measured effect.

## Optional parallel row strips

The [Platform Designer component](../hardware/README.md) uses the [strip wrapper](modules/stereo_sad_strips.md), which instantiates one `stereo_sad_accel` directly at the default `N=1`. `LANES` searches disparities for one pixel; `N` lets cores scan different output rows. The strips span the full width, so neither the disparity range nor the horizontal border changes.

A window is tagged by its bottom-right pixel. A strip whose first owned output row is global `g` must read from `g−(K−1)`: local input row zero is the top of the first window, and local row `K−1` produces global row `g`. Neighbours reread these `K−1` halo rows from both images but never own the same output row. Writes from different strips may interleave on the bus; each accepted record still lands at `output_base + 4*(global_y*IMG_W + x)`. Read the completed buffer by address, not by transfer order.

Replication can overlap scans, but the cores share one memory port. Halo reads add traffic; valid output writes do not decrease. The [strip comparison](strip-comparison.md) should be read for its tested geometry and memory timing, not as a universal choice of `N`.

## RTL reading map

Follow the active path from frame sequencing down to storage and arithmetic. The first link opens a short line guide with the matching RTL; the last opens its self-checking bench.

| Walkthrough | What it owns | Test |
|---|---|---|
| [stereo_sad_burst](modules/stereo_sad_burst.md) | SAD2: overlapping row prefetch, packed output rows and independent read/write bursts with commit response. | [Protocol and pixel scoreboard](../tests/rtl/tb_stereo_sad_burst.sv) |
| [stereo_sad_accel](modules/stereo_sad_accel.md) | Start/status, addresses, paired loads, bank rotation, scan and write acceptance. | [Controller](../tests/rtl/tb_stereo_sad_accel.sv) |
| [stereo_sad_datapath](modules/stereo_sad_datapath.md) | Connects the frontend to the search and packs the winning word; no bus control. | [Whole datapath](../tests/rtl/tb_stereo_sad_datapath.sv) |
| [stereo_frontend](modules/stereo_frontend.md) | Two row stores, one scan coordinate, aligned left/right columns and row-end tag. | [Frontend](../tests/rtl/tb_stereo_frontend.sv) |
| [packed_circular_row_buffer](modules/packed_circular_row_buffer.md) | Selects a byte lane and orders active banks oldest to newest. | [Packed store](../tests/rtl/tb_packed_circular_row_buffer.sv) |
| [row_word_bank](modules/row_word_bank.md) | One packed row RAM with independent write and synchronous read addresses. | [Word bank](../tests/rtl/tb_row_word_bank.sv) |
| [left_column_delay](modules/left_column_delay.md) | Matches one register of right-cache latency, not the disparity distance. | [Left alignment](../tests/rtl/tb_left_column_delay.sv) |
| [right_column_shift](modules/right_column_shift.md) | Shifts whole columns on valid input; masks unfilled taps and bubbles. | [Right taps](../tests/rtl/tb_right_column_shift.sv) |
| [sad_search_backend](modules/sad_search_backend.md) | Connects tap `d` to engine `d`; aligns coordinate tags and qualifies the full bank. | [Fixed search](../tests/rtl/tb_sad_search_backend.sv) |
| [sad_engine](modules/sad_engine.md) | One disparity's column calculator feeding its horizontal history. | [Single engine](../tests/rtl/tb_sad_engine.sv) |
| [column_sad](modules/column_sad.md) | Registers absolute pixel differences and reduces them to a vertical sum. | [Column cost](../tests/rtl/tb_column_sad.sv) |
| [column_sum_buffer](modules/column_sum_buffer.md) | Retains the previous `K−1` costs; emits a sum only for a complete window. | [Rolling sum](../tests/rtl/tb_column_sum_buffer.sv) |
| [comparator_tree](modules/comparator_tree.md) | Reduces valid `(cost, disparity)` pairs; does not compare coordinates. | [Minimum and ties](../tests/rtl/tb_comparator_tree.sv) |
| [circular_row_buffer](modules/circular_row_buffer.md) | **Serial reference**, not in the packed path: accepts raster pixels and bypasses the newest pixel into the column. | [Serial store](../tests/rtl/tb_circular_row_buffer.sv) |
| [row_ram_bank](modules/row_ram_bank.md) | Pixel-wide RAM for that serial reference. | [Pixel bank](../tests/rtl/tb_row_ram_bank.sv) |

[circular_row_buffer_synth](../rtl/circular_row_buffer_synth.sv) is a fixed-size synthesis wrapper around the serial reference, not another functional stage. See the [verification guide](verification.md) for suite-level evidence.
