# SAD2 depth8 — verification and board handoff

**Tested source:** [`c031d52`](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/commit/c031d525b17fff3f277cb2895aa30bc860b2b30c). The board integration at [`f9cdc0e`](https://github.com/LGsekara1/HW_Accelerator/commit/f9cdc0eea8eaa986c5d9f4f262315ca8eb862bee) has the same `rtl/stereo_sad_burst.sv` Git blob (`761de2c951482234352b15fbaea538dbaed086a4`). Use the **[physical test report and Windows instructions](https://github.com/LGsekara1/HW_Accelerator/blob/sad0.2/SAD/niosv-stereo-block-matching-accelerator/docs/depth8-bench.md)** for the DE2-115. An accelerator synthesis is not a fitted, timed, licensed board image.

| Check | Result for the tested source |
|---|---|
| [RTL CI and downloadable artifacts](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/actions/runs/48615832854) | All three jobs passed (`simulate`, `full-frames`, `strips`); `sim/results.txt` ends with **169 simulation cases passed**. The independent control oracle passed all three cases. |
| Depth-specific RTL | `python scripts/run_depth8_rtl.py` passed for 1, 5, 32 and 64 lanes; respectively 9, 44, 715 and 171 packed words per frame in those benches. Tests cover raw → depth → raw, masked borders, table writes and output packing. |
| Windows client / firmware | Four depth-specific Python tests passed; simulated 32- and 64-lane exchanges, calibration, CRC/type failures and PGM readback. The [integration CI](https://github.com/LGsekara1/HW_Accelerator/actions/runs/48615861955) also passed the SAD2 driver/protocol tests and a legacy 100-map regression (every byte, CRC and ACK; 99 overlapping launches). These were **not** 100 physical depth captures. |
| Modeled full VGA raw regression | CI `full-frame-counts/burst-frame/result.json`: 640×480, K=11, 32 lanes, 346,104 modeled clocks from START to final commit. Not 64-lane board timing or a depth speedup. |
| Other integration checks | [Native batch model](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/actions/runs/48615832689) and [offline USB handoff](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/actions/runs/48615832738) passed. |

## Quartus Analysis & Synthesis: 64-lane accelerator only

Quartus Prime Lite 22.1std build 915, Cyclone IV E; top `stereo_sad_burst`, 640 columns, 8-bit pixels, K=11, 64 taps, one spare row. **Successful**, 1,201.05 s, 0 errors. Estimated **60,612 logic elements**, 31,533 registers, 133,120 memory bits, 24 M9K RAM nodes. The top-level RTL SHA-256 in the synthesis evidence is `a703fb0471bbb143697730981147b877c40cea6f740bb98a0347347401649e69` (local input bytes).

Three warnings were recorded: 12473 (one processor used), 10230 (32-to-9-bit assignment truncation at line 167), and 276027 (inferred dual-clock RAM, undefined simultaneous read/write behavior). These are not fitter or timing sign-off. Earlier shorter budgets timed out; their absence of a result is not a second pass. Reproduce from this repository:

```sh
python scripts/check_row_buffer_synthesis.py --top burst --width 640 --window 11 --taps 64 --timeout 1800 --quartus-map C:/intelFPGA_lite/22.1std/quartus/bin64/quartus_map.exe
```

The script writes an `evidence.json` and Quartus summary under `build/burst-synthesis/`. Neither historical SAD1 captures nor pre-depth SAD2 fit numbers qualify the current board image. Physical Cypress transfer, known-answer pixels, timing and ACK/slot behavior on the board must be recorded in the integration repo.
