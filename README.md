# Nios V stereo accelerator on DE2-115

**SAD2 output:** the [burst controller](docs/modules/stereo_sad_burst.md) can write raw disparity or a calibrated **8-bit depth image**. The [depth LUT and dataflow](docs/depth8.md) sit after the minimum comparator, before the byte packer. Use the [sad0.2 board integration](https://github.com/LGsekara1/HW_Accelerator/tree/sad0.2) for native USB depth capture. This standalone repo's existing SAD1 board builds are unchanged. [Nios register map and original integration handoff](docs/burst-nios-handoff.md).

**Depth8 test results:** [offline verification, 64-lane Quartus synthesis and the physical handoff](docs/depth8-verification.md).

**Workload:** preload up to 100 uncompressed 640×480 stereo pairs, compute full-resolution disparity on the FPGA, and return one byte per pixel to Windows. The accelerator searches 32 horizontal disparities with an 11×11 SAD window. Nios V owns the accelerator; the Windows host owns calibration and presentation.

**Batch data path:** `raw left/right → board SDRAM → three-strip SAD → 8-bit map + Nios timestamps → Windows depth LUT`. Preload ends before processing starts. While map *i* is being transferred, the accelerator may work on pair *i+1* using the other result slot. Nothing is recomputed on Windows to produce the displayed disparity. [Batch messages and ownership](docs/batch-protocol.md) · [Results, timing limits and hardware acceptance](docs/batch-results.md) · [Project status](docs/progress.md).

**Check the USB controller before building.** The lab board uses a **Cypress CY7C67200**. The [Cypress USB DEVICE demo](docs/cypress-demo.md) passed a full 100-pair Interiors run with all 64-disparity maps checked against the reference. The [ISP1362 profile](hardware/de2_native/README.md) remains available for that board revision. [Cypress CY7C67200 datasheet](https://datasheet.octopart.com/CY7C67200-48BAXI-Cypress-Semiconductor-datasheet-17271694.pdf)

**JTAG disparity search:** the [board build](hardware/de2_usb/README.md) defaults to one strip with 64 candidates (0–63 pixels) at 640×480. Set `SAD_JTAG_LANES=32` to build the three-strip profile used for the original Interiors 100 capture.

| If you want to… | Start here |
|---|---|
| Run the 100-pair Cypress USB DEVICE demo | [Build, wire and run the live capture](docs/cypress-demo.md) |
| Verify the board controller and build profile | [Native board targets](hardware/de2_native/README.md) |
| Prepare uncompressed pairs, configure the depth LUT and save maps/timestamps on Windows | [Native batch client and manifest](host/windows/BATCH.md) |
| Build and run the two-slot **JTAG** design | [Full system overview and DE2-115 runbook](docs/usb-handoff.md) |
| Refresh the 100-pair PDF after a SAD change | [Local 64-disparity capture workflow](docs/usb-handoff.md#refresh-the-interiors-100-pdf-locally) |
| Distinguish register latency, maximum clock and host frame rate | [Post-route stage timing](docs/routed-timing.md) · [SDRAM and USB budget](docs/usb-capacity.md) |
| Explain the paper core block by block, with the matching SystemVerilog open | [Numbered schematic, engine detail and code walkthrough](docs/paper-core-to-rtl.md) |
| Understand the paper design and follow one pixel from RAM back to RAM | [Design and RTL reading map](docs/design.md) |
| Wire the CPU, accelerator and shared memory in Platform Designer | [Avalon setup](hardware/README.md) |
| Start a frame, poll it and read the disparity image | [Nios V C API and register map](software/README.md) |
| Compare the historical serial issue schedule with credit-reserved streaming | [Streaming comparison](docs/streaming-comparison.md) · [Historical stage timings](docs/pipeline-performance.md) |
| Choose a strip count for one 32-bit memory port | [N=1–4 on real QVGA–1080p pairs](docs/resolution-timing.md#how-long-does-a-standard-frame-take) · [VGA scaling and bandwidth limits](docs/strip-comparison.md) · [Wrapper walkthrough](docs/modules/stereo_sad_strips.md) |
| Choose camera spacing or budget time from QVGA to 1080p | [Physical baseline experiment and measured resolution sweep](docs/resolution-timing.md) |
| See how many clocks a frame takes, or reproduce the checks | [Frame counts and verification](docs/verification.md) |

**Try it without an FPGA.** With Python 3 and native GCC, run `python tests/batch/integration.py --full` to test preloading, overlap and output integrity for 1, 5 and 100 pairs. This uses the real host and scheduler with modeled peripherals. To test the accelerator RTL separately, install Icarus Verilog (`iverilog` and `vvp`) and run:

```sh
python scripts/run_tests.py --suite accel
```

This is the short controller check. The controller can issue new columns while earlier winners await writeback; it reserves space before issue so a stalled Avalon write cannot lose a result. The [streaming comparison](docs/streaming-comparison.md) covers accelerator clocks, not CPU or board timings. The [Nios V/m firmware simulation](hardware/README.md#run-the-cpu-comparison-in-questa) tests a separate, smaller system using on-chip RAM.

[Original plans and next hardware milestone](docs/progress.md) · [GitHub verification runs](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/actions/workflows/rtl-tests.yml)
