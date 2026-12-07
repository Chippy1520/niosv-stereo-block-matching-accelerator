# Legacy board handoff: USB-Blaster/JTAG (not USB DEVICE)

This guide is specific to the ABI-1 mailbox and its **32-bit** internal-record download. For the packed 8-bit, 100-pair native USB batch, use the [batch contract](batch-protocol.md) and [results guide](batch-results.md). The images and host programs are not interchangeable.

**Purpose:** verify a 640×480-per-eye, 11×11 SAD, 32-disparity, three-strip system on the Cyclone IV EP4CE115F29C7. This is a source handoff for hardware bring-up, not a claim of board timing closure or 30 returned pairs/s. No camera, VGA monitor, Ethernet cable, serial COM port or native USB firmware is required.

## What crosses the cable

`Windows GUI/CLI → Quartus System Console → onboard USB-Blaster/JTAG → Avalon master → mailbox + external SDRAM`. Windows sends the packed left and right planes to SDRAM, then publishes **slot, followed by sequence**. Nios V/m checks the request, reports ACK/BUSY, programs the accelerator, and commits DONE/completion or ERROR. The accelerator is an Avalon bus master: it reads/writes image memory itself, with no CPU pixel copy. Windows downloads the result only for the matching completed sequence. Nios does **not** drive a separate USB DMA engine. The GUI reports request/ack/completion, state, errors, transfer progress and times. ABI 1 permits two slots; the reference GUI serializes jobs. Only the precompiled geometry works; changing image dimensions requires rebuilding hardware, firmware descriptor and host validation together. [ABI, offsets and recovery](../software/usb/README.md) · [Windows commands](../host/windows/README.md) · [board address map](../hardware/de2_usb/README.md).

## 1. Build and qualify a programming image

**Evidence for the first bring-up prerelease.** The 22.1 board project generated and passed Analysis & Synthesis (100,406 estimated logic elements, 931,120 memory bits, one PLL). The local compiler issued warnings 12189/12192: simulation-only IP, with core `6AF7_D036` not supporting evaluation mode. An early fitter log also exposed a missing PLL-pin match; this source uses the name emitted by `derive_pll_clocks` and rejects an empty match. Neither an ordinary SOF nor all-corner board timing is certified by this prerelease. The Windows EXE passed its offline two-slot self-test through System Console, and its GUI opened and closed on Windows. The actual RV32 service passed instruction-emulated mailbox/error tests and the SDRAM controller passed independent pin-command simulations, including the 8/7-cycle read/write limits. These are separate checks, not a USB cable or SDRAM hardware test.

1. Clone this repository, record `git rev-parse HEAD`, and use the **same revision** for hardware, firmware and host. Install Quartus Prime Lite **22.1std build 915** with Cyclone IV support, Platform Designer, Nios V tools, the USB-Blaster driver, Windows Git Bash, Python 3.10+ and an RV32I/ILP32-capable GCC. Use the Nios V synthesis entitlement appropriate to your installation. An installation that can generate HDL or run Questa may still lack permission to assemble a normal SOF.
2. From the repository root, Windows Git Bash: `bash hardware/de2_usb/build.sh`. For a nondefault install, set `QUARTUS_ROOTDIR` to the `quartus` directory and `RVCC` to the bare-metal compiler. The script creates a new build directory, generates `usb_system.sopcinfo`, builds the ELF, embeds it in the 64 KiB reset RAM, and records `firmware.sha256`. Archive the exact reports. **Do not use a standalone `row_memory` project or an old SOF.**
3. Inspect `build/usb-handoff/board-location.txt` and the build's map/fit/assembler/TimeQuest reports, not just the script exit status. Require the matching part, pin report, placed/routed design, an ordinary non-time-limited `.sof` for a stand-alone handoff, and no unresolved timing or constraint issues. Check system and forwarded SDRAM clocks, setup/hold at all corners, DQ input **and** output delays and any unconstrained paths. Confirm the populated SDRAM part and PCB delay budget against [board.sdc](../hardware/de2_usb/board.sdc). If no eligible SOF is produced, or SDRAM timing is unconstrained/failing, **stop; return reports rather than treating the image as qualified**. Do not commit generated vendor IP or license files.

## 2. Connect from Windows

With the DE2-115 powered, RUN/PROG in **RUN**, connect the board's **USB-Blaster programming** port to the PC. Do not use the separate USB host/device ports. Verify the chain with `jtagconfig`; program the verified `.sof` into the **FPGA** through Quartus Programmer (volatile JTAG; do not flash configuration memory). Release KEY[0]. A freshly configured, firmware-initialized reset RAM gives a known boot epoch. No separate ELF download should be necessary with this build. Use only one client at a time.

The Windows desktop bundle can be opened as `StereoUSB.exe` (GUI) or run as `.\StereoUSB.exe list`, `.\StereoUSB.exe status` and `.\StereoUSB.exe --self-test`. It includes the Python runtime, **not** Quartus, its license or its driver. For the source interface, use PowerShell in the checkout:

```powershell
python -m pip install -r host/windows/requirements.txt
python host/windows/stereo.py list
python host/windows/stereo.py status
python host/windows/gui.py
```

If more than one master is found, pass `--master '<exact path printed by list>'` or select the path in the GUI. Expect magic `0x53414431`, ABI 1, W=640, H=480, K=11, 32 lanes, N=3, two slots, stride 1,843,200, IDLE/no error and zero request/ack/completed after a fresh boot. Stop for inconsistent status; do not clear the mailbox manually. For only an offline client self-test use `python host/windows/stereo.py --self-test` (mock, not hardware).

## 3. Return a reproducible result

Close the GUI or leave it idle. In the same shell, run:

```powershell
python scripts/accept_usb_board.py --hardware --out board-test-01 --timeout 240
```

This submits two different full VGA pairs, alternates slots, checks every valid output pixel including both strip seams, and checks sequences. The ROI is **599×470**, starting at `(41,10)`; outside it SDRAM words can be stale. The two expected disparities are 7 and 19. `receipt.json` contains hashes, statuses, measured transfer times, useful MB/s, and end-to-end time (not on-chip latency). A generated `inputs-only` or mock report is **not** a board pass. On failure do not retry a timed-out outstanding transaction automatically: quarantine both slots, capture status and establish a new coordinated boot epoch before reuse.

Return **receipt.json**, commit SHA, SOF and ELF SHA-256, board revision/SDRAM markings, cable/driver and Quartus versions, fit/assembler/TimeQuest summaries and a cold-boot repeat. Redact machine- or account-specific details before posting logs publicly. To characterize operation rather than just verify it, repeat runs with new output directories; report median/worst elapsed and up/down payload rates, not the USB nameplate rate. Record any reset or disconnect. The acceptance test does not prove sustained pipelined throughput.

## Performance interpretation

- [Tagged stage latency](strip-stage-latency.md): the first eligible issue takes 12 clocks to winner, one more to enqueue and 14/15 total to accepted write in the two simulated profiles, for all five sizes. [Routed per-stage setup/hold and exact endpoints](routed-timing.md) are standalone accelerator results; one route cannot establish Fmax at a different size or for the Nios board. [Full-frame cycles and warm-up](resolution-timing.md) use explicitly modeled memory.
- [Capacity by size](usb-capacity.md): two VGA slots take 3,686,400 external bytes. The three row stores also use 46,080 logical bytes **inside** the FPGA, not from SDRAM. No amount of buffering fixes an average USB or SDRAM service deficit. A single pair can be tested even when streaming in real time is impossible.
- The [board controller](../hardware/de2_usb/board_sdr.sv) is a closed-page single-word baseline. Even without refresh, arbitration, USB overhead or host pauses it accepts at most one read per 8 clocks or one write per 7 clocks. VGA needs 467,200 reads and 435,130 writes per returned pair including host transfers: **at least 6,783,510 clocks (135.67 ms at 50 MHz), at most 7.37 pairs/s**. This is a bound, not a benchmark. For 30/s at VGA, change the SDRAM access/controller **as well as** meeting 55.296 MB/s of useful USB payload, or reduce/compress the payload. For GUI testing no such change is required.
