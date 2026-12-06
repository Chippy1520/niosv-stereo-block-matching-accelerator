# Frame controller: what was verified

**Subject:** `rtl/stereo_sad_accel.sv` plus its packed datapath. The one-winner scheduler deliberately trades throughput for simplicity. It holds each eligible column until its packed result is accepted by memory. This is a functional baseline, not a measured frame-rate claim.

| Test boundary | Stimulus and pass criterion | Result |
|---|---|---|
| Full local regression | All default geometries and stress settings; only the per-process wall-clock limit was raised to 1,800 s. | `PASS: 157 simulation cases completed; suite=all.` The earlier 600 s run timed out; no test was dropped or shortened. |
| CSR → Avalon memory | Three successive input pairs per geometry: maximum-cost ties, locally shifted images, independent noise. The bench computes every disparity directly from raw pixels. It rejects wrong costs, tie choices, addresses, duplicate or missing writes, and changes to the border. | Icarus passed all five geometries below. Questa also passed the default bench geometry (17×7, K=3, 4 lanes). |
| Memory protocol and restart | Delay read responses, stall accepted commands including the last write, attempt to change bases/start while busy, reset with a read outstanding, reject each misaligned base and restart without a reset. | Passed in the same external-port test. The two empty-interior cases must finish with **no memory traffic**. |
| Existing datapath scoreboards | Independent replay and deliberately incorrect copies, not test-only behavior in production RTL. | Three independent replay configurations passed; 38 datapath mutants rejected. Separate control checks rejected five caller faults and four RTL mutants. |
| Nios V/m integration | Generate the 19×15, five-lane shared-RAM example for Cyclone IV E; map the entire generated subsystem with the CPU debug interface enabled. | Quartus Analysis & Synthesis: 8,954 logic elements and 529,472 memory bits **before fitting**. This is a different configuration from the standalone fit below. |
| CPU program → shared RAM → CPU comparison | Boot the linked RV32 program in Questa. The real Nios V/m model starts the accelerator via MMIO, polls it, then independently checks all 285 output words. The bench observes the CPU's final scratch write. | `PASS shared_ram: CPU calculated and checked every output word` at 5,318,110 ns simulated time. Shared **on-chip** RAM, not a board or SDRAM measurement. |

**Icarus geometry matrix:** `(K, width, height, lanes)`: `(1,1,1,1)`, `(3,19,15,5)`, `(5,5,9,3)`, `(5,17,2,3)`, `(11,47,12,32)`. Expected writes per frame were **1, 169, 0, 0 and 12**, respectively. The 32-lane test uses a short image to make a brute-force reference practical; it is not a 640×480 frame run.

## Fitted accelerator, without CPU or board I/O

Quartus Prime Lite 22.1std, `EP4CE115F29C7`; K=11, 640×480, 32 lanes, one spare row. Analysis & Synthesis inferred 24 row-bank RAM nodes. The **post-fit** report shows 28,631 logic elements (25%), 15,620 registers and 122,880 memory bits. The 20 ns clock constraint gave worst setup slack **+6.906 ns** and worst hold slack **+0.181 ns** across reported corners (zero negative slack on the reported clock). The 171 component pins had no board assignments and external I/O delays were not specified. Do not use this as a board Fmax or SDRAM timing result.

## Reproduce

```sh
python scripts/check_walkthrough.py
python scripts/run_tests.py --suite accel
python scripts/run_tests.py --timeout 1800
python scripts/check_test_sensitivity.py
python tests/independent_control/run_independent.py --self-check --out-dir build/independent
python scripts/check_row_buffer_synthesis.py --top accel
```

The synthesis script prints its isolated Quartus project directory. From that directory run `quartus_fit row_memory` then `quartus_sta row_memory`; check `output_files/row_memory.{fit,sta}.summary`. For the generated Nios system and CPU program see the [hardware instructions](../../hardware/README.md). No external SDRAM, physical images, JTAG board run, display or hardware frame rate is claimed.
