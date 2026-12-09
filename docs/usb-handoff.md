# Legacy board handoff: USB-Blaster/JTAG (not USB DEVICE)

This guide is specific to the ABI-1 mailbox and its **32-bit** internal-record download. For the packed 8-bit, 100-pair native USB batch, use the [Cypress USB DEVICE demo](cypress-demo.md) and [batch contract](batch-protocol.md). The images and host programs are not interchangeable.

**Purpose:** verify a 640×480-per-eye, 11×11 SAD system on the Cyclone IV EP4CE115F29C7. The [board build](../hardware/de2_usb/README.md) defaults to the one-strip 64-disparity profile. The original three-strip 32-disparity profile remains selectable with `SAD_JTAG_LANES=32`. Historical build and performance figures below refer to that original profile. The lab board has a Cypress CY7C67200, and this handoff uses its USB-Blaster programming connection.

## What crosses the cable

`Windows GUI/CLI → Quartus System Console → onboard USB-Blaster/JTAG → Avalon master → mailbox + external SDRAM`. Windows sends the packed left and right planes to SDRAM, then publishes **slot, followed by sequence**. Nios V/m checks the request, reports ACK/BUSY, programs the accelerator, and commits DONE/completion or ERROR. The accelerator reads and writes image memory as an Avalon bus master. Windows downloads the result for the matching completed sequence. ABI 1 permits two slots, and the reference GUI serializes jobs. Changing image dimensions requires rebuilding hardware, firmware descriptor and host validation together. [ABI, offsets and recovery](../software/usb/README.md) · [Windows commands](../host/windows/README.md) · [board address map](../hardware/de2_usb/README.md).

## How the whole system fits together

```mermaid
flowchart LR
    Host["Windows CLI or GUI"] <-->|USB-Blaster / JTAG| JTAG["Avalon JTAG master"]
    JTAG <-->|request and completion| MB["ABI-1 mailbox in FPGA RAM"]
    MB <--> CPU["Nios V/m · boots from initialized FPGA RAM"]
    CPU <-->|control and status registers| SAD["Stereo SAD"]
    JTAG <-->|input planes and result plane| MEM["SDRAM controller and external SDRAM"]
    SAD <-->|input reads and result writes| MEM
```

1. **Board top and Platform Designer.** The board wrapper takes the 50 MHz oscillator, drives the SDRAM clock with a phase-shifted PLL output, and holds the system in reset until the PLL locks. Platform Designer connects the JTAG master, CPU, on-chip RAM, accelerator and SDRAM controller through Avalon. [Board wrapper](../hardware/de2_usb/de2_usb.sv) · [Platform Designer system](../hardware/de2_usb/system.tcl).
2. **Frame control.** On boot, the firmware publishes the image geometry and slot layout. On each job it gives the accelerator the two input base addresses and the result base, starts it and waits for completion. The one-strip profile sends the full frame through one core. In the three-strip profile the cores work on disjoint bands, read their preceding 10 input rows, and arbitrate for the shared SDRAM port. [Firmware](../software/usb/service.c) · [Strip wrapper](modules/stereo_sad_strips.md).
3. **Pixel calculation.** Each core unpacks four 8-bit pixels per input word, buffers recent rows, and aligns the left column with one right-column tap per disparity candidate. Each lane sums 11 absolute differences vertically and accumulates 11 adjacent column sums horizontally. A comparator tree selects the lowest cost, breaking ties toward the smaller disparity. The frame controller retains results through Avalon write stalls. [Datapath walkthrough](modules/stereo_sad_datapath.md) · [Frame controller walkthrough](modules/stereo_sad_accel.md).
4. **Result.** Each valid SDRAM record contains a validity bit, a disparity in pixels and its SAD cost. After the final write and matching completion, the host decodes the disparity into a grayscale PNG. The 64-lane crop starts at `(73,10)` and preserves values 0–63. The 32-lane crop starts at `(41,10)` and preserves values 0–31. [Record ABI](../software/README.md#shared-memory-abi) · [Windows client](../host/windows/README.md).

The repository also builds a small CPU/accelerator example with shared on-chip RAM for simulation. The native USB batch target uses the same SAD datapath with packed byte writeback, a USB DEVICE controller and firmware that preloads a batch and schedules result transfers. Its Windows client can apply a calibration lookup table to the returned disparities for depth display. [Small shared-RAM system](../hardware/README.md#run-the-cpu-comparison-in-questa) · [Native USB target](../hardware/de2_native/README.md) · [Batch host](../host/windows/BATCH.md).

## 1. Build and qualify a programming image

**Evidence for the first bring-up prerelease.** The 22.1 board project generated and passed Analysis & Synthesis (100,406 estimated logic elements, 931,120 memory bits, one PLL). The local compiler issued warnings 12189/12192: simulation-only IP, with core `6AF7_D036` not supporting evaluation mode. An early fitter log also exposed a missing PLL-pin match; this source uses the name emitted by `derive_pll_clocks` and rejects an empty match. Neither an ordinary SOF nor all-corner board timing is certified by this prerelease. The Windows EXE passed its offline two-slot self-test through System Console, and its GUI opened and closed on Windows. The actual RV32 service passed instruction-emulated mailbox/error tests and the SDRAM controller passed independent pin-command simulations, including the 8/7-cycle read/write limits. These are separate checks, not a USB cable or SDRAM hardware test.

**Later full compile on Quartus Lite 22.1 build 915.** The design placed and routed at 93,801 logic elements and assembled an ordinary `de2_usb.sof`. All reported constrained setup and hold checks passed at the three timing corners. The narrowest margin was **+0.030 ns** from the SDRAM output-enable register to `DRAM_DQ[0]` at the slow 85 °C corner, using the preliminary external budgets in `board.sdc`. TimeQuest still listed the reserved JTAG data and mode pins `altera_reserved_tdi`, `altera_reserved_tms` and `altera_reserved_tdo` as unconstrained. Qualification requires verifying the specific board's SDRAM and PCB timing budget and accounting for those JTAG I/O paths. Physical stereo acceptance remains open. [Altera JTAG timing guidance](https://docs.altera.com/r/docs/683081/22.2/quartus-prime-timing-analyzer-cookbook/jtag-signals?contentId=HqsgrDMGTE4REitNdjYy5w).

1. Clone this repository, record `git rev-parse HEAD`, and use the **same revision** for hardware, firmware and host. Install Quartus Prime Lite **22.1std build 915** with Cyclone IV support, Platform Designer, Nios V tools, the USB-Blaster driver, Windows Git Bash, Python 3.10+ and an RV32I/ILP32-capable GCC. Use the Nios V synthesis entitlement appropriate to your installation. An installation that can generate HDL or run Questa may still lack permission to assemble a normal SOF.
2. From the repository root in Windows Git Bash, run `bash hardware/de2_usb/build.sh`. Set `QUARTUS_ROOTDIR` to the `quartus` directory for a nondefault install. The script looks for the bundled Ashling compiler alongside Quartus. Set `RVCC` to select a different bare-metal compiler. Each build directory retains its own `usb_system.sopcinfo`, `usb-service.elf`, reset RAM HEX and `firmware.sha256`. A completed build with an ordinary SOF also records `bitstream.sha256`. Keep the reports together with these files.
3. Inspect `build/usb-handoff/board-location.txt` and the build's map/fit/assembler/TimeQuest reports, not just the script exit status. Require the matching part, pin report, placed/routed design, an ordinary non-time-limited `.sof` for a stand-alone handoff, and no unresolved timing or constraint issues. Check system and forwarded SDRAM clocks, setup/hold at all corners, DQ input **and** output delays and any unconstrained paths. Confirm the populated SDRAM part and PCB delay budget against [board.sdc](../hardware/de2_usb/board.sdc). If no eligible SOF is produced, or SDRAM timing is unconstrained/failing, **stop; return reports rather than treating the image as qualified**. Do not commit generated vendor IP or license files.

## 2. Connect from Windows

With the DE2-115 powered and RUN/PROG in **RUN**, connect the board's **USB-Blaster programming** port to the PC. Verify the chain with `jtagconfig` and program the verified `.sof` into the **FPGA** through volatile JTAG. Release KEY[0]. The service boots from the firmware embedded in reset RAM. Program the same SOF again after a power cycle, including for the cold-boot repeat. Use only one client at a time.

For command-line programming, run this in PowerShell from the repository root **after reviewing the timing and assembler reports**. Adjust the Quartus path and cable name to match the machine. In the chain output, `020F70DD` can appear with a shared device label. Confirm the physical FPGA is the DE2-115's EP4CE115. `@1` selects the first device and applies when the board is the only device on the chain.

```powershell
$quartus = 'C:/intelFPGA_lite/22.1std/quartus/bin64'
& "$quartus/jtagconfig.exe"
$image = Get-Content -Raw build/usb-handoff/board-location.txt |
    ConvertFrom-StringData
if (-not $image.sof -or -not (Test-Path -LiteralPath $image.sof)) {
    throw 'The current build did not publish an ordinary SOF.'
}
& "$quartus/quartus_pgm.exe" -c 'USB-Blaster [USB-0]' -m jtag -o "p;$($image.sof)@1"
if ($LASTEXITCODE -ne 0) { throw 'FPGA programming failed.' }
```

The Windows desktop bundle can be opened as `StereoUSB.exe` (GUI) or run as `.\StereoUSB.exe list`, `.\StereoUSB.exe status` and `.\StereoUSB.exe --self-test`. It includes the Python runtime, **not** Quartus, its license or its driver. For the source interface, use PowerShell in the checkout:

```powershell
python -m pip install -r host/windows/requirements.txt
python host/windows/stereo.py list
python host/windows/stereo.py status
python host/windows/gui.py
```

If more than one master is found, pass `--master '<exact path printed by list>'` or select it in the GUI. Expect magic `0x53414431`, ABI 1, W=640, H=480, K=11, and the configured profile (64 lanes with N=1 or 32 lanes with N=3). Both use two slots of 1,843,200 bytes each. After a fresh boot, expect IDLE, no error and zero request/ack/completed. Stop for inconsistent status. Use `python host/windows/stereo.py --self-test` to exercise both profiles offline.

After acceptance passes, select two 640×480 8-bit grayscale images in the GUI or run `python host/windows/stereo.py run --left left.png --right right.png --output disparity.png` with the GUI closed. Choose a new output filename. Use a rectified stereo pair so corresponding points are on the same row.

## 3. Return a reproducible result

Close the GUI or leave it idle. In the same shell, run:

```powershell
python scripts/accept_usb_board.py --hardware --lanes 64 --out board-test-64 --timeout 240
```

This submits two different full VGA pairs, alternates slots, checks every valid output pixel, and checks sequences. The 64-lane test expects disparities 47 and 63 across a **567×470** crop. Use `--lanes 32` for disparities 7 and 19 across the **599×470** crop, including both strip seams. `receipt.json` contains hashes, statuses, transfer times, and end-to-end time. On failure, quarantine both slots, capture status, and establish a new coordinated boot epoch before reuse.

Return **receipt.json**, commit SHA, SOF and ELF SHA-256, board revision/SDRAM markings, cable/driver and Quartus versions, fit/assembler/TimeQuest summaries and a cold-boot repeat. Redact machine- or account-specific details before posting logs publicly. To characterize operation rather than just verify it, repeat runs with new output directories; report median/worst elapsed and up/down payload rates, not the USB nameplate rate. Record any reset or disconnect. The acceptance test does not prove sustained pipelined throughput.

## Refresh the Interiors 100 PDF locally

Extract the official `Interiors-100-FPGA.zip` under `build/interiors-100-v1/inputs/` so that folder contains `manifest.json` and `gray/`. Use Windows with Python 3.11+, Git for Windows, the Quartus and Nios V tools above, and the connected DE2-115 USB-Blaster. Close other JTAG clients before starting. [Stereo Interiors 100 release](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/releases/tag/interiors-100-v1)

From the accelerator repository root, install the Python dependencies once and run the workflow after each SAD change that affects output.

```powershell
python -m pip install Pillow numpy matplotlib
python scripts/interiors_jtag.py --rebuild
```

The script builds the 64-disparity image, checks the SOF hash and constrained timing summary, programs FPGA SRAM, and captures all 100 pairs in one System Console session. It compares the valid pixels against a CPU reference with disparities 0–63. A successful run saves the raw 640×480 maps, timing CSV, receipt, and side-by-side PDF in a timestamped folder under `build/interiors-100-v1/reports/` and then replaces `latest-64.pdf` in that directory.

Omit `--rebuild` to reuse the already built 64-disparity image. Use `--manifest` if the release was extracted elsewhere, or `--out` to select a different report directory.

## Performance interpretation

- [Tagged stage latency](strip-stage-latency.md): the first eligible issue takes 12 clocks to winner, one more to enqueue and 14/15 total to accepted write in the two simulated profiles, for all five sizes. [Routed per-stage setup/hold and exact endpoints](routed-timing.md) are standalone accelerator results; one route cannot establish Fmax at a different size or for the Nios board. [Full-frame cycles and warm-up](resolution-timing.md) use explicitly modeled memory.
- [Capacity by size](usb-capacity.md): two VGA slots take 3,686,400 external bytes. The three row stores also use 46,080 logical bytes **inside** the FPGA, not from SDRAM. No amount of buffering fixes an average USB or SDRAM service deficit. A single pair can be tested even when streaming in real time is impossible.
- The [board controller](../hardware/de2_usb/board_sdr.sv) is a closed-page single-word baseline. Even without refresh, arbitration, USB overhead or host pauses it accepts at most one read per 8 clocks or one write per 7 clocks. VGA needs 467,200 reads and 435,130 writes per returned pair including host transfers: **at least 6,783,510 clocks (135.67 ms at 50 MHz), at most 7.37 pairs/s**. This is a bound, not a benchmark. For 30/s at VGA, change the SDRAM access/controller **as well as** meeting 55.296 MB/s of useful USB payload, or reduce/compress the payload. For GUI testing no such change is required.
