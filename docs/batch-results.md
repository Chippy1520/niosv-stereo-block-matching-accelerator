# Results and interpretation: 100 preloaded VGA pairs

Benchmark question: **after all inputs are in SDRAM, how long until Windows has verified the last full-resolution disparity map?** Also report the preload-inclusive time. Do not call display/replay speed the accelerator's FPS.

## What changes in this batch

| Quantity | One pair | 100 pairs |
|---|---:|---:|
| Raw 640×480 GRAY8 left + right input library | 614,400 B | 61,440,000 B (58.59 MiB) |
| Full disparity output on the wire, border included | 307,200 B | 30,720,000 B (29.30 MiB) |
| Nios telemetry accompanying each map | 16 B | 1,600 B |

In addition to the image library, two 32-bit accelerator result slots total 2,457,600 B. The host does **not** receive those 32-bit words. It receives the actual disparity in pixels, not the SAD cost or a stretched color image. The 32-entry depth lookup is on Windows, so calibration does not require reprogramming the FPGA. `255` is invalid; `0` is a valid disparity code but cannot yield finite depth for aligned principal points. Use the focal length in pixels at the **rectified image resolution** and the baseline in the stated units.

## Timing: what we know before a board run

| Evidence | VGA result | How to interpret it |
|---|---:|---|
| N=3 SAD RTL, accepted START → DONE at a modeled 50 MHz | 450,014 clocks (9.00 ms), ready memory; 713,666 (14.27 ms), delayed memory | [Recorded full-image runs](resolution-counts.csv). Both workloads matched the reference. Neither simulates this SDRAM controller or the USB transport. |
| External memory service for SAD alone | 160,000 word reads and 281,530 valid-pixel word writes; **≥65.01 ms/pair** | `[8×reads + 7×writes] / 50 MHz` using the [board controller](../hardware/de2_usb/board_sdr.sv). Excludes refresh, Nios packing, arbitration and USB. Not a measurement. |
| Native ISP1362 top, Quartus Lite 22.1std Analysis & Synthesis | **99,439 logic elements**, 50,555 registers, 897,840 memory bits, 85 pins, one PLL | Final board RTL and generated three-strip subsystem mapped successfully. These are synthesis estimates, not post-fit area, validated pad timing, or an assembled bitstream. |
| Native full-speed USB payload-only floor at 12 Mbit/s | **≥40.96 s preload**, **≥20.48 s to return all maps** | USB transactions, headers/telemetry/ACKs, host work, packing and the first result add time. These limits do not apply to the USB-Blaster. |
| Physical DE2-115 100-pair run | **Not measured here** | No transfer rate, true board-latency distribution, sustained overlap, or 30 fps claim without a completed board receipt. |

**Executed verification:** the production Windows protocol and compiled C scheduler passed 1-, 5- and 100-pair runs with modeled SDRAM, accelerator and endpoint I/O (`python tests/batch/integration.py --full`). The 100-pair run verified every byte of 100 maps and exercised 99 next-frame completions during prior-map writes. The backend deliberately generates synthetic accelerator words, not stereo matches. Separately, an Icarus simulation exercised the ISP1362 bridge's reset, command/data selects, read/write strobes, bus release, Avalon wait and tick counter. The generated Platform Designer subsystem passed its 10-connection address/geometry check. Neither test exercises a USB cable or establishes a physical computation/transfer rate.

For planning, if the measured useful rate were 1.0 MB/s each way, raw preload traffic alone would take 61.44 s and output image traffic alone 30.72 s. Those are **not** the full wall times. With constant compute time C, pack/send/verify/ACK time T, disjoint slots and *ideal* overlap, the processing phase is `C + (N−1)×max(C,T) + T`; with no overlap it is `N×(C+T)`. The real Nios and SAD masters contend for SDRAM. If the host stalls, the next slot may fill and the pipeline must stop rather than lose a map. Measure rather than adding isolated simulated times or assuming ideal overlap.

## Board acceptance and interpretation

**Throughput verdict:** 30 full VGA byte maps/s would require **9.216 MB/s of output payload alone**. This controller's 12 Mbit/s signaling rate is only 1.5 MB/s before USB overhead: even the signaling-rate ceiling is under **4.89 full maps/s**. Preloading avoids re-uploading the eyes during RUN; overlap avoids some idle time. Neither can remove the output bytes. Use measured map-to-map delivery times, not 30 fps, as the benchmark for this mode.

**Firmware and controller checks:** the full driver and Nios service cross-linked for RV32I. The reset ELF load bytes were compared with the Quartus-format HEX (the default zero-ID build is link-only). A host-compiled register model exercised the production driver's chip-ID gate, descriptors, SET_ADDRESS, configuration, odd-sized bulk packets, partial reads and bus reset. These checks do not demonstrate successful Windows enumeration. See the [native board guide](../hardware/de2_native/README.md) for revision and timing gates.

**Regression:** `python scripts/run_tests.py` completed all 164 cases; `python scripts/check_test_sensitivity.py` detected the deliberate faults; walkthrough and link checks passed. For the independent physical acceptance step below, use a returned board map, not a regenerated reference file.

1. Record board/controller revision, clock, transport, bitstream/ELF/source revision, calibration and input set. First run 1 pair (fill/drain), then 3 distinct pairs (both slots and first reuse), then 100 ordered pairs. Use a fresh output directory and boot epoch. Never substitute the JTAG GUI or a software model for this test.
2. Record monotonic host times for BEGIN→last preload acknowledgement, RUN→last verified map, and total; distinguish final ACK/OK and saving files if included. Save per-frame Nios start / observed-DONE ticks and clock rate with frame ID. Report median and worst observed interval, verified count, payload rates and any errors. Do **not** sum the Nios intervals to obtain host wall time; they can overlap transfer and include polling delay. Host and device clocks are not synchronized.
3. Verify all IDs/CRCs and use distinct known shifts or an independent CPU reference. For a particular captured map, install NumPy and Pillow and run `python scripts/check_batch_map.py left.png right.png runs/trial01/000.disp.u8` (raw `.raw` input planes also accepted). This compares **every pixel**, including both strip seams and synthetic invalid borders. A good CRC alone cannot catch a swapped eye, stale output slot or wrong disparity bit field.
4. Delay ACK deliberately in a validation run. Result IDs and bytes must remain unchanged; the schedule must stall rather than overwrite an unacknowledged result. For a physical overlap claim, capture device START/DONE and USB send completion on the same timebase or use a logic trace; host read durations alone are not proof. Repeat from cold boot. Publish results only for stages actually exercised.

After a successful native capture, run `python scripts/report_batch.py runs/trial01` to calculate preload time, run-to-last-map time, end-to-end time and the Nios median/worst observed duration from the saved receipt. The report refuses incomplete captures; it does not certify board provenance or pixel accuracy.

The accelerator comparison is separate: benchmark Nios software SAD against FPGA SAD with identical inputs, window, search range and border rules, with USB excluded from **both** measurements. A host-level speedup claim instead requires the full upload-to-verified-map wall time against an equivalent Windows implementation.
