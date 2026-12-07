# Nios V stereo block-matching accelerator

For each patch in a rectified grayscale stereo pair, this SystemVerilog accelerator finds the horizontal shift with the lowest sum of absolute differences (SAD). It keeps the original paper design: reuse buffered rows, broadcast one left column to all disparity engines, and compare their costs. Nios V supplies three buffer addresses and starts the frame; the accelerator moves the pixels over Avalon-MM.

| If you want to… | Start here |
|---|---|
| Test the DE2-115 from Windows with the programming USB cable only | **[Board-holder handoff: build, cable, GUI, acceptance and return log](docs/usb-handoff.md)** |
| Distinguish register latency, maximum clock and host frame rate | [Post-route stage timing](docs/routed-timing.md) · [SDRAM and USB budget](docs/usb-capacity.md) |
| Explain the paper core block by block, with the matching SystemVerilog open | [Numbered schematic, engine detail and code walkthrough](docs/paper-core-to-rtl.md) |
| Understand the paper design and follow one pixel from RAM back to RAM | [Design and RTL reading map](docs/design.md) |
| Wire the CPU, accelerator and shared memory in Platform Designer | [Avalon setup](hardware/README.md) |
| Start a frame, poll it and read the disparity image | [Nios V C API and register map](software/README.md) |
| Compare the historical serial issue schedule with credit-reserved streaming | [Streaming comparison](docs/streaming-comparison.md) · [Historical stage timings](docs/pipeline-performance.md) |
| Choose a strip count for one 32-bit memory port | [N=1–4 on real QVGA–1080p pairs](docs/resolution-timing.md#how-long-does-a-standard-frame-take) · [VGA scaling and bandwidth limits](docs/strip-comparison.md) · [Wrapper walkthrough](docs/modules/stereo_sad_strips.md) |
| Choose camera spacing or budget time from QVGA to 1080p | [Physical baseline experiment and measured resolution sweep](docs/resolution-timing.md) |
| See how many clocks a frame takes, or reproduce the checks | [Frame counts and verification](docs/verification.md) |

**Try it without an FPGA.** With Python 3 and Icarus Verilog (`iverilog` and `vvp`) on PATH, run this from the repository root:

```sh
python scripts/run_tests.py --suite accel
```

This is the short controller check. The controller can issue new columns while earlier winners await writeback; it reserves space before issue so a stalled Avalon write cannot lose a result. The [streaming comparison](docs/streaming-comparison.md) covers accelerator clocks, not CPU or board timings. The [Nios V/m firmware simulation](hardware/README.md#run-the-cpu-comparison-in-questa) tests a separate, smaller system using on-chip RAM.

[Original plans and next hardware milestone](docs/progress.md) · [GitHub verification runs](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/actions/workflows/rtl-tests.yml)
