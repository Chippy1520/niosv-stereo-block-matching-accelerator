# The paper core, block by block

Read the numbered drawing as a wiring diagram for the SystemVerilog. Follow a left column down the left branch and a right column down the right branch. They meet **inside each engine**, not at the fan-out: engine `d` receives the same left column as every other engine but a different right column. Only the costs meet at the minimum tree.

![Numbered paper-core blocks, from the controller and paired reader through two row stores, alignment, fan-out, engine bank, tag path, minimum tree and result write](diagrams/paper-core-blocks.png)

[Edit the block diagram](diagrams/paper-core-blocks.excalidraw) · [Original accelerator sketch](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/blob/a1339a0476622ded14e30255711932aeb84f9e36/Accelerator/Paper%20Design%20Plan.canvas) · [Original one-engine sketch](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/blob/a1339a0476622ded14e30255711932aeb84f9e36/Accelerator/Engine/SAD%20Engine%20Blocks.canvas)

## Where the blocks live in the code

In the editable diagrams, select a block and open its link to read the corresponding module guide. The indented names below are **instances**, not successive clock cycles. A line with `×` means multiple copies of the same RTL. The paired reader, fan-out, tag pipeline and record packer are real logic, **not** additional module files.

```text
stereo_sad_accel                            01, 02, 11: CSR, frame FSM, Avalon master
└─ datapath : stereo_sad_datapath           10: connects the two halves; packs result_o
   ├─ frontend : stereo_frontend            one scan request drives both stores
   │  ├─ left_rows  : packed_circular_row_buffer    03L
   │  │  └─ g_bank[b].bank : row_word_bank          × (K + SPARE_ROWS)
   │  ├─ right_rows : packed_circular_row_buffer    03R
   │  │  └─ g_bank[b].bank : row_word_bank          × (K + SPARE_ROWS)
   │  ├─ left_align  : left_column_delay            04
   │  └─ right_cache : right_column_shift           05
   └─ backend : sad_search_backend          06: broadcast wiring; 08: eligibility + tags
      ├─ g_lane[d].engine : sad_engine      07: × LANES
      │  ├─ u_column_sad : column_sad       07a: pixel differences → vertical cost
      │  └─ u_column_sum_buffer : column_sum_buffer  07b: column costs → window cost
      └─ minimum : comparator_tree          09: (cost, disparity) → one winner
```

### 01–02 · Who asks memory for the pixels?

**01 — Controller.** Start in [`stereo_sad_accel`, CSR decode and FSM state](../rtl/stereo_sad_accel.sv#L25-L57). Nios V sets three aligned base addresses and starts one frame. `load_bank` selects the physical row to fill; `oldest_bank` identifies the first of the `K` rows to read. In `SCAN` the controller drives `issue_column`, `x`, `y` and `oldest_bank` into the [datapath instance](../rtl/stereo_sad_accel.sv#L77-L91). These are the paper controller's **control arrows**: the stores do not decide when a row is ready. [Controller walkthrough and bench](modules/stereo_sad_accel.md).

**02 — Paired frame reader.** Follow [`LEFT_REQ → LEFT_RESP → RIGHT_REQ → RIGHT_RESP`](../rtl/stereo_sad_accel.sv#L133-L151). An accepted request is *not* a returned pixel word. Only `avm_readdatavalid` in the appropriate response state raises `left_load` or `right_load`. The two words go to the same `(load_bank, word_index)` in **different** stores. The controller fills `K` paired rows before scanning the first one; after a scan it replaces one row, not the whole window.

### 03–06 · How does one RAM read become a different pair for each engine?

| Block | Input → output | Find it in the code |
|---|---|---|
| **03L / 03R — circular row stores** | A load writes four adjacent 8-bit pixels into one row. For a scan at `x`, the active banks read word `x >> 2`; the low two bits of `x` select one byte from each word. Starting at `oldest`, the store orders those bytes into one vertical column, oldest row in the low slice. | [`left_rows` and `right_rows`](../rtl/stereo_frontend.sv#L49-L72); [`g_bank`, byte select and `g_tap` rotation](../rtl/packed_circular_row_buffer.sv#L41-L69). Open the [packed-store guide](modules/packed_circular_row_buffer.md) and then [one physical row RAM](modules/row_word_bank.md). |
| **04 — left column delay** | One valid `L[x]` → one registered `L[x]`. This matches the right cache's sampling edge. It does **not** shift the left image by the disparity. A bubble holds the payload but drops valid. | [`left_align`](../rtl/stereo_frontend.sv#L74-L78); [register and valid](../rtl/left_column_delay.sv#L19-L27) · [guide](modules/left_column_delay.md). |
| **05 — right column shift register** | `R[x]` enters slot 0; previous columns advance one slot on a valid input. Thus `Q[0]=R[x]`, `Q[1]=R[x−1]`, etc. `occupied` masks taps that have not filled; `beat_valid` suppresses every tap on a bubble. This cache holds **pixels**, not costs. | [`right_cache`](../rtl/stereo_frontend.sv#L79-L83); [shift and tap-valid mask](../rtl/right_column_shift.sv#L22-L51) · [guide](modules/right_column_shift.md). |
| **06 — left-column fan-out** | Look at two adjacent connections in the generated engine port map. `.left_column_i(left_column_i)` is identical for every `d`; `.right_column_i(right_columns_i[d*COL_BITS +: COL_BITS])` selects a different slice. There is no `fanout.sv`, extra register or second read of the left window. | [The lane port map](../rtl/sad_search_backend.sv#L51-L64) · [frontend guide](modules/stereo_frontend.md) · [backend guide](modules/sad_search_backend.md). |

### 07 · Open one engine before looking at all 32

![A worked lane: three pixel differences, a vertical sum of 114, and a 3-by-3 cost of 342 that competes against four other lanes](diagrams/paper-core-lane.png)

[Edit the engine diagram](diagrams/paper-core-lane.excalidraw). The small numerical example uses the [actual firmware image generator](../software/shared_ram_smoke.c#L25-L32): `K=3`, five lanes, window ending at `(6,2)`. The paper's 32-lane bank repeats exactly the same circuit.

1. **Engine wrapper.** [`g_lane[d].engine`](../rtl/sad_search_backend.sv#L51-L64) starts on `valid_i && right_valid_i[d]`, even before **all** lanes can compete. Otherwise late taps would never build their first complete window in time. [`sad_engine`](../rtl/sad_engine.sv#L25-L40) connects two children with `column_sum` and `column_valid`; it neither selects a disparity nor reads image RAM. [Engine guide and bench](modules/sad_engine.md).
2. **07a — vertical sum, `column_sad`.** Within lane 1, x=6, the three row pairs are `(148,185)`, `(163,201)`, `(178,217)`. [`g_leaf` compares and subtracts the smaller unsigned pixel from the larger](../rtl/column_sad.sv#L37-L53). The registered [adder levels](../rtl/column_sad.sv#L54-L72) produce `(37+38)+(39+0)=114`. The zero is an unused **tree leaf**, not an out-of-bounds pixel. This is one column of the patch, not its final SAD. [Column calculator guide and bench](modules/column_sad.md).
3. **07b — horizontal sum, `column_sum_buffer`.** At x=6, this lane remembers costs `114` and `114` from x=4 and x=5. The new `114` completes the window: `sad_o = 228 + 114 = 342`. Read the [two different updates](../rtl/column_sum_buffer.sv#L55-L69): `sad_o` uses the old `history_sum` plus the new column; the next `history_sum` also **subtracts the oldest**. The ring stores `K−1` **costs**, not `K−1` pixels. `K=1` takes a [registered bypass](../rtl/column_sum_buffer.sv#L23-L35). [History guide and bench](modules/column_sum_buffer.md).

### 08–11 · Which costs may compete, and who writes the result?

| Block | What happens to the example at (6,2)? | Find it in the code |
|---|---|---|
| **08 — coordinate and valid path** | The frontend delays `(x,y,last)` alongside the RAM read and alignment. The backend delays `{eligible,x,y,last}` beside the arithmetic. At x=6, y=2 all five windows fit. `full_search = engine_tag.eligible && (&lane_valid)` prevents an early result from a partially warmed bank. Bubbles advance the tag pipeline; they do not insert costs into the history. | [Frontend tag registers](../rtl/stereo_frontend.sv#L85-L105); [backend tag delay and qualification](../rtl/sad_search_backend.sv#L66-L94). |
| **09 — minimum comparator tree** | The candidates for d=0,1,2,3,4 cost **784, 342, 0, 342, 684**. The tree returns `(0,2)` as `(cost,disparity)`. Each registered pair compares cost first and then disparity; an equal cost favours the lower disparity. Coordinates bypass this tree. | [`minimum` hookup](../rtl/sad_search_backend.sv#L81-L94); [`choose_right` and winner registers](../rtl/comparator_tree.sv#L43-L73) · [guide and bench](modules/comparator_tree.md). |
| **10 — disparity record** | Combinational packing sets bit 31, puts d=2 above the 12 SAD bits, and inserts cost 0: **`0x80002000`**. Coordinates are **not** packed into the word. An invalid beat produces zero on `result_o`, not a write of zero. | [`stereo_sad_datapath.result_o`](../rtl/stereo_sad_datapath.sv#L75-L84) · [datapath guide and bench](modules/stereo_sad_datapath.md). |
| **11 — output hold and writer** | `WAIT_WINNER` latches that word into `result_hold`. `WRITE_RESULT` holds the word and `pixel_output_addr` until `!avm_waitrequest`. In this 19-pixel-wide image the address is `output_base + 4*(2*19+6) = output_base + 176`. The controller tracks this address itself; it does not consume the backend's output tag. After the last write of a row it clears horizontal state and rotates banks for the next row. | [Master outputs](../rtl/stereo_sad_accel.sv#L59-L75); [acceptance, clear and bank rotation](../rtl/stereo_sad_accel.sv#L152-L183) · [memory ABI](../software/README.md#shared-memory-abi). |

## What not to look for in the RTL

- **FIFO, bursts and cross-pass best map:** these are options in the [planning hierarchy](design_hierarchy.pdf), not hidden modules. The current master handles one transfer at a time and holds one winner. `LANES=5` searches exactly d=0…4; it does not replay the frame to cover 32 disparities.
- **Separate `absdiff` or final SAD-adder modules:** the subtract/mux is inside `column_sad`; the final `H + new_column` adder is inside `column_sum_buffer`. The implemented order is **vertical first, then horizontal**. Do not mistake the two rings: one reuses *image rows*, the other reuses *column costs*.
- **Serial row RAM on this path:** [`circular_row_buffer`](modules/circular_row_buffer.md) and [`row_ram_bank`](modules/row_ram_bank.md) are a separately tested pixel-stream reference. The active reader uses `packed_circular_row_buffer` and `row_word_bank`.
- **Board SDRAM or on-chip performance CSRs:** the paper's target is external SDRAM. The [Nios V/m example](../hardware/README.md) uses shared on-chip RAM. Detailed performance counts come from the testbench, not from a `perf_counters` block in the accelerator.

## Try the same geometry

From the repository root with Python and Icarus Verilog, run the controller bench with the same window, frame size and lane count. It checks whole-frame output and bus behavior; the firmware pixel example above is reproducible from the linked C source, not a claim about the bench's input pattern.

```sh
python scripts/run_tests.py --suite accel --case 3:8:19:5 --height 15
```

For the short timing trace, return to [Follow pixel (6, 2) from RAM to RAM](design.md#follow-pixel-6-2-from-ram-to-ram). For source snapshots and each standalone test, use the [RTL reading map](design.md#rtl-reading-map).
