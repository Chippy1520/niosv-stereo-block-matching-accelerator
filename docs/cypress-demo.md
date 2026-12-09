# Interiors 100 over the Cypress USB DEVICE port

The DE2-115 Cypress CY7C67200 lab profile preloads 100 rectified 640×480 grayscale stereo pairs into SDRAM, then computes SAD on the FPGA with an 11×11 window and disparities 0–63. Windows receives each completed 640×480 disparity plane over the USB DEVICE cable while the FPGA can work on the next pair. The PC spends time uploading before the first map appears. The Cypress link is full-speed USB (12 Mbit/s signaling). This is a live batch display with measured throughput, with no video-rate guarantee.

## Run the Windows demo

1. Power the board in RUN mode. Connect USB-Blaster for the one-time FPGA configuration. Connect the square USB DEVICE port to the PC with a separate data cable. Use the existing WinUSB binding for `USB\VID_09FB&PID_0DE2`. Windows may label this device “Altera USB-Blaster II (JTAG interface)” because of the matching INF. The exact instance reports `Terasic_Technologies_Inc.`. Leave the actual USB-Blaster driver in place.
2. In the accelerator checkout, place the official release's `manifest.json` and `gray/` under `build/interiors-100-v1/inputs/`. Install the host dependencies and run the launcher with the Cypress SOF. [Interiors-100 FPGA dataset](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/releases/tag/interiors-100-v1)

```powershell
python -m pip install -r host/windows/requirements.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\cypress_demo.ps1 -Sof 'build/native/cypress-timing-seed2/output_files/de2_native.sof'
```

The launcher programs the SOF into volatile FPGA memory, waits for USB DEVICE and runs the USB batch client. Open the printed `live.html` in a browser while the client is running. The page refreshes the most recent disparity preview as maps arrive. The output directory holds one `.disp.u8` and `.disp.png` per pair, host-derived calibrated depth, `telemetry.csv`, and `complete.json` after the final acknowledgment. The raw map uses byte 255 for invalid pixels and disparities 0–63. Its valid crop starts at `(73, 10)`. The PNG uses display contrast scaling.

Use `-Limit 1` for a short first-pair smoke test. To compare every byte against an earlier CPU-checked capture, pass `-Reference 'path/to/maps'` pointing to its directory containing `000.disp.u8` through `099.disp.u8`. Each default launch selects a timestamped output directory. Following a timeout or disconnect, rerun the launcher to reload the entire design with a fresh USB and accelerator session.

For a second run while the Cypress SAD image is still loaded and the previous run ended successfully, use the client directly with a new output directory. This command uses only USB DEVICE.

```powershell
python host/windows/batch.py build/interiors-100-v1/inputs/manifest.json build/interiors-100-v1/usb-device-repeat --cypress
```

## Verified run

On 2026-12-09 the fitter seed 2 image completed all 100 pairs from the official release through USB DEVICE. Every returned byte matched the CPU-checked reference, including all 26,649,000 valid pixels. Upload took 204.4 s. The first map arrived 1.28 s after RUN. All maps and the final acknowledgment arrived in 123.9 s, or 0.81 maps/s during the result phase. Median device-observed SAD time was 69.2 ms per pair.

Quartus Lite 22.1 used 62,520 of 114,480 logic elements. Worst constrained setup and hold slack were +0.228 ns and +0.115 ns. External HPI pin timing is outside those constrained results.

## Build the Cypress SOF

Use Quartus Prime Lite 22.1std with Cyclone IV E and Nios V support, Git Bash, Python and the RISC-V compiler bundled with RiscFree or selected by `RVCC`. Extract `DE2_115_demonstrations/DE2_115_USB_DEVICE/HW/software/usb_device/cy7c67200_device/pcd_asm.h` from the Terasic Cypress System CD v3.0.6. The build checks the vendor header hash and embeds the unchanged PCD payload locally. Its USB descriptors and the existing WinUSB binding are for this lab demo. The payload, SOF and dataset stay outside Git. [Terasic Cypress System CD](https://download.terasic.com/downloads/cd-rom/de2-115/CD-ROM_Cypress_USB/)

```bash
export NATIVE_USB_CONTROLLER=cypress
export CYPRESS_PCD='C:/path/to/pcd_asm.h'
bash hardware/de2_native/build.sh --compile
```

Use the printed build directory's `output_files/de2_native.sof` in the launcher. The Cypress profile uses fitter seed 2. The build checks the generated Avalon map and the Nios V reset-RAM image and keeps the Quartus map, fit, timing and assembly reports. Check those reports before using a new build. The HPI bridge drives a registered 80 ns read or write strobe, with chip select timing and bus turnaround established by its 50 MHz sequencer. The external pin-to-pin HPI delays require a board timing audit for deployment. [CY7C67200 data sheet](https://www.mouser.com/datasheet/2/196/CYPR_S_A0003074799_1-3003871.pdf)

The application layer uses SAB1 framing, per-message CRC-32, a final ACK and two result slots. The FPGA programs the Cypress through HPI at `0x12000`; the Windows client selects bulk OUT `0x02` and bulk IN `0x81` on interface 0. See [batch protocol](batch-protocol.md) and [board targets](../hardware/de2_native/README.md).
