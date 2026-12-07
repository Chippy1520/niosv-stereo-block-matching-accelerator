# Standalone three-strip routed timing

[Global results and queue status](routed-timing-global.csv) · [Stage measurements with full launch and capture names](routed-timing-paths.csv). Blank numeric fields mean **not measured**, not a timing failure. The global CSV names the source project directory for each reported result.

## VGA result

The 640×480 standalone design meets the 20 ns internal clock constraint. At slow 1200 mV / 85 °C, the limiting path launches from strip 1's `state.FRAME_CLEAR` and ends at lane 3's `g_leaf[8].g_pixel.difference_reg[7]`. This is a control-to-difference-register path, not simply the absolute-subtraction delay. TimeQuest reports **72.53 MHz** Fmax; the limiting setup slack is **+6.212 ns**, the effective period is **13.788 ns**, and the data delay alone is **13.712 ns**. The worst hold path, at fast 1200 mV / 0 °C, is strip 2 lane 6's window-history `wr_ptr[2]` to itself (+0.180 ns).

| Capture group | Slow 85 °C setup slack (ns) | Effective setup period (ns) | Worst hold, all corners (ns) |
|---|---:|---:|---:|
| Front end / row memory | +7.187 | 12.813 | +0.181 |
| Absolute differences | +6.212 | 13.788 | +0.433 |
| Vertical addition tree | +8.416 | 11.584 | +0.188 |
| Window sum | +8.227 | 11.773 | +0.180 |
| Comparator tree | +9.837 | 10.163 | +0.191 |
| Writeback / control / arbiter | +8.047 | 11.953 | +0.181 |

## What was timed

Quartus Prime Lite 22.1std.0 Build 915, `EP4CE115F29C7`, standalone `stereo_sad_strips`, N=3, K=11, LANES=32, default 8-bit pixels. Generated QSF/QPF files specify one compiler processor and otherwise retain the standalone fit defaults (including default seed). Width **and** height are elaboration parameters. The SDC creates `clk` at 20.000 ns and derives clock uncertainty. No external input/output delay budget: this measures internal clocked paths, not SDRAM, USB, board pin timing, or achieved frame rate.

Each capture group is queried separately against the routed netlist, taking the lowest-slack `clk`→`clk` path over **all strips and lanes**, not filtering a short global top-N list. Groups use fitted keeper names: all frontend descendants (including row RAM), `difference_reg` or `sum_reg` descendants of `column_sad`, the whole `column_sum_buffer` or `comparator_tree`, and all keepers outside `stereo_sad_datapath` for writeback/control/arbiter. Global includes ungrouped datapath metadata too. The stage CSV gives both endpoints for setup and hold at slow 85 °C, slow 0 °C, and fast 0 °C. Capture group names do not imply that the launching register belongs to that stage. Effective period is 20 ns minus setup slack for these single-cycle paths; hold is not subtracted. Fmax comes from the slow 85 °C clock Fmax report, not reciprocal data delay.

## Reproduce or resume

From the repository root, with Windows Python, `psutil` and Quartus installed:

```sh
python -B scripts/size_timing.py 640x480 320x240 960x540 1280x720 1920x1080
python -B scripts/size_timing_report.py
```

Run the reporting command with `--watch` in another terminal for live CSVs. To regenerate stage paths only, run `python -B scripts/size_timing.py --paths-only 640x480`. Do not start two build drivers for the same size. `QUARTUS_BIN` can override the default `C:/intelFPGA_lite/22.1std/quartus/bin64`.

Evidence lives in `build/usb-handoff/timing/<size>-<digest>/`: `inputs.json` (tool build and per-input SHA-256), snapshotted RTL/QSF/QPF/SDC, `jobs.log` (command, timestamp, child PID), tool logs, `.ok` receipts, `output_files/row_memory.{fit,sta}.{rpt,summary}`, and `paths.tsv`. A receipt containing a directory rather than a PID identifies an imported run. VGA reused the successfully fitted and analyzed `build/strip-eval/fit/04877dbd-aplpk46d/n3` project after comparing all input files (line endings normalized), and regenerated the per-stage report from its copied route. N=4's completed VGA report is not an N=3 result.

The build driver runs one size at a time. If an external Quartus map/fit/STA job is live, a second tool is admitted only with available physical RAM of at least 4 GiB for map, 6 GiB for fit, or 3 GiB for STA. Two live tools block further launches. A prepared project directory is not a launched job; `jobs.log` records actual launches.
