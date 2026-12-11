# SAD1 and SAD2: architecture and measured results

At 640×480, K=11, 32 disparities and one core, SAD1 writes 281,530 32-bit result records; SAD2 writes 76,800 packed words including borders. Input traffic is unchanged at 153,600 words. That is **3.67× fewer output writes**, not a measured frame or USB speedup. Both USB paths return one byte per image location.

## Architecture figures

| Level | SAD1 | SAD2 |
|---|---|---|
| One core | [PNG](figures/SAD1-1-core.png) · [editable](figures/SAD1-1-core.excalidraw) | [PNG](figures/SAD2-1-core.png) · [editable](figures/SAD2-1-core.excalidraw) |
| Multicore strips and shared ports | [PNG](figures/SAD1-2-multicore.png) · [editable](figures/SAD1-2-multicore.excalidraw) | [PNG](figures/SAD2-2-multicore.png) · [editable](figures/SAD2-2-multicore.excalidraw) |
| Cypress DE2-115 system | [PNG](figures/SAD1-3-soc.png) · [editable](figures/SAD1-3-soc.excalidraw) | [PNG](figures/SAD2-3-soc.png) · [editable](figures/SAD2-3-soc.excalidraw) |

The core views illustrate 32 disparity lanes. The depth8 Cypress board system instantiates **one core with 64 lanes**. The SAD2 multicore figure describes the simulation arrangement, not a routed multicore board design. [Standalone accelerator revision](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/tree/ac0971666446086943ad5949f050f44403cdc79f) · [Integrated board revision](https://github.com/LGsekara1/HW_Accelerator/tree/5dc58d6917a23f3b458645dda8015153a4330cac).

## Frame time: simulated, not measured on USB

At VGA with 32 lanes and an assumed 50 MHz clock, START→DONE time in milliseconds was:

| Modeled memory service | 1 core | 2 cores | 3 cores | 4 cores |
|---|---:|---:|---:|---:|
| Short | 6.344 | **3.607** | 3.622 | 3.698 |
| Delayed | 6.922 | **6.327** | 6.451 | 6.592 |

Two cores were fastest among one to four at all five tested resolutions, 320×240 through 1920×1080. The cores share one modeled burst-read service and one burst-write service; extra strips add halo traffic. Gathering private output strips, physical SDRAM, Nios and USB transport are not timed. The short/delayed profiles use first-read delays of 1/8 clocks and write opportunities every 1/4 clocks. The SAD1 archive used a different, shared word-port model: the historical **7.39× / 4.25×** VGA speedups compare **SAD1 streaming with SAD1 serial**, not SAD2 with SAD1.

[Five-resolution timing table](tables/Slide-timings.csv) · [70 SAD2 measurements and hashes](tables/SAD2-frames.csv) · [64 matched SAD1/SAD2 comparisons](tables/SAD1-vs-SAD2.csv) · [historical SAD1 speedups](tables/matched-speedups.csv) · [34 legacy-stimulus runs](tables/Legacy-stimulus.csv) · [20 tagged first-pixel traces](tables/First-pixel.csv) · [pipeline](tables/Pipeline-counters.csv) and [memory-service counters](tables/Memory-service.csv).

## Native depth8 fits: one core, 64 lanes

Both **local** Cyclone IV E EP4CE115F29C7 / Quartus Lite 22.1 checkpoints completed fitting and static timing analysis. The values below are fitted whole-board counts and worst constrained slack, **not** synthesis estimates or measurements from the physical board.

| Geometry | Fitted LEs / 114,480 | Dedicated regs / 114,480 | RAM bits / 3,981,312 | M9Ks / 432 | Setup | Hold |
|---|---:|---:|---:|---:|---:|---:|
| 640×480 | 64,137 (56.02%) | 35,469 | 661,312 | 93 | +0.274 ns | +0.174 ns |
| 1920×1080 | 64,174 (56.06%) | 35,499 | 927,552 | 119 | +0.043 ns | +0.180 ns |

[Fitted totals](post-fit/totals.csv) · [fitted resources by subsystem, counts and % of device](post-fit/subsystems.csv) · [timing by clock and corner](post-fit/slacks.csv) · [per-clock Fmax](post-fit/fmax.csv) · [source report SHA-256](post-fit/report-hashes.csv). Earlier **synthesis** LE estimates were 68,881 / 68,904: [synthesis hierarchy](tables/SAD2-subsystems-map.csv). Hierarchy rows may include children. Do not add combinational and register counts to derive LEs. External SRAM is not instantiated; only the SDRAM controller, not the external chip, consumes FPGA fabric. [Traffic and capacity](tables/Traffic-capacity.csv).

## Depth accuracy and physical acceptance are different tests

**RTL, rendered images:** 100 calibrated VGA pairs, 64 disparities, 0.10 m per depth code. All 30,720,000 output bytes matched the CPU reference. Against rendered geometry, depth MAE was 0.930 m and RMSE was 1.782 m over finite predicted depth and positive, in-range ground truth; coverage was 99.979% of that positive, in-range reference set. [Per-frame counts and hashes](tables/checked-100.csv) · [pooled errors and denominators](tables/SAD2-quality.csv) · [dataset and attribution](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/releases/tag/interiors-100-v1).

**Physical SAD2 VGA, operator-reported at `5dc58d6`:** programming succeeded. The bench reported +0.167 ns setup / +0.175 ns hold for **its** image, and the expected profile, 64-entry LUT and both input pairs were acknowledged. The host rejected the first returned message at the application CRC check. Neither map was saved or pixel-checked; raw VGA and 1080p were not run. The original USB trace and bitstream receipt have not been independently reviewed here. No physical depth accuracy, frame rate, root cause or matching bitstream hash is claimed. The [previous SAD1 Cypress pass](../cypress-demo.md) is a separate result.
