# DE2-115 native USB DEVICE target: ISP1362 only

Check the chip marking and board schematic **before programming**. This project targets the Rev B wiring for the Philips/NXP **ISP1362** and external D+ pull-up (R93). It is not the Cypress CY7C67200/HPI board: that controller uses different pins and different device firmware. The USB Type-B connector alone does not identify the board. The USB-Blaster connector is for programming, not batch data.

The lab board was identified as **Cypress CY7C67200** after the ISP1362 probe. Use the [JTAG board target](../de2_usb/README.md) for this board. Native USB on this revision needs a Cypress HPI target and matching firmware. [CY7C67200 datasheet](https://datasheet.octopart.com/CY7C67200-48BAXI-Cypress-Semiconductor-datasheet-17271694.pdf)

## Build and first capture

From the repository root in Windows Git Bash, use Quartus Lite 22.1std, Platform Designer, Intel `elf2hex`, Python and an RV32I/ILP32 GCC. `QUARTUS_ROOTDIR` and `RVCC` can override the installed paths. Assembling a programmable image requires the applicable Intel Nios V IP license. Each invocation prints its own new directory under `build/native/` and keeps its stage logs there.

```sh
bash hardware/de2_native/build.sh --generate   # IP generation and actual Avalon-map check
bash hardware/de2_native/build.sh --map        # analysis & synthesis; not a runnable image
# Set NATIVE_USB_VID and NATIVE_USB_PID to IDs you are authorized to use, e.g. hexadecimal strings.
bash hardware/de2_native/build.sh --compile    # embeds the reset ELF, checks HEX, maps, fits, analyzes timing, assembles
```

Inspect the reports before loading any SOF: correct part and pins, license status, resource fit, setup/hold and board I/O timing. The shared `board.sdc` constrains the clock/SDRAM path; the external asynchronous USB parallel bus needs separate I/O timing review against ISP1362 setup/hold, pulse width and turnaround. A passing `--map` is **not** a fit, timing sign-off or physical transfer. No prequalified native bitstream is distributed.

1. Load the matching SOF via the programming cable. Connect the PC to the board's USB **DEVICE** port and reset the entire design using KEY0. Check that the expected VID/PID enumerates. The driver reads the chip ID before asserting attach. In idle it services enumeration and waits for the first bulk OUT; no batch is lost if the operator takes time to start the client.
2. Bind WinUSB to the **native device only**, interface 0 (bulk OUT `0x01`, IN `0x82`, 64-byte packets). Never replace the USB-Blaster driver. Prepare the manifest and follow the [Windows capture guide](../../host/windows/BATCH.md). This firmware has no USB serial-number descriptor: use one device of this VID/PID at a time.
3. Start with **one** known pair; compare its saved map pixel for pixel. Use distinct pairs for IDs 0, 1 and 2 to test the first buffer reuse, then run the full batch. Archive the receipt and record board revision, calibration, clocks, firmware, and SOF. Follow the [acceptance and timing guide](../../docs/batch-results.md). On an active-session protocol error, disconnect, or timeout, reset the whole system and use a new output directory. There is no automatic mid-map recovery.

## What is in the target?

- `de2_native.qsf` / `de2_native.sv`: pin assignments, clocks, reset and external pull-up control. The FPGA selects the controller's device register bank; host mode and external DMA are unused.
- `system.tcl` / `check_map.py`: Nios V/m, 64 KiB reset RAM, timer, three-strip SAD, shared 128 MiB SDRAM and the device-command bridge at `0x12000`. `check_map.py` inspects the generated `.sopcinfo`, not Tcl literals.
- `isp1362_dc.sv` / `isp1362_dc_hw.tcl`: Avalon word access to the 16-bit parallel command/data interface, 50 MHz timeout counter, and attached/detached state. This is a PIO bridge, not a USB PHY.
- [Nios firmware](../../software/batch/README.md): USB Chapter 9 subset, one bulk endpoint in each direction, runtime preload count, hardware starts and result ownership. [Protocol](../../docs/batch-protocol.md) documents the application stream independently of USB packet boundaries.

Hardware references: Terasic *DE2-115 User Manual* (ISP1362 edition), *DE2-115 Rev B schematic*, and Philips *ISP1362 Single-chip USB OTG controller*, Rev. 03 (6 Jan 2004), especially §§13 and 16. Match the schematic to your own board rather than substituting pin names from the Cypress edition.
