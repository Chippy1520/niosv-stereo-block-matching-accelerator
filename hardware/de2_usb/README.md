# DE2-115 USB-Blaster board build

Run `bash hardware/de2_usb/build.sh` from Windows Git Bash with Quartus Lite 22.1std. This creates an ignored `build/usb-handoff/board-build-*` with its own ELF, HEX and Quartus reports. `build/usb-handoff/board-location.txt` identifies the current attempt. It records `sof=` only when the assembler succeeds, TimeQuest runs successfully and the ordinary `de2_usb.sof` is present. Review timing slack and constraints before programming. Open the generated `.qpf` to inspect a built revision. Platform Designer recopies the SAD RTL at generation time.

The default VGA profile uses 64 disparities and one strip. Run `SAD_JTAG_LANES=32 bash hardware/de2_usb/build.sh` for three strips and 32 disparities. The firmware build reads the lane and strip counts from the generated `.sopcinfo` and publishes them in the mailbox. The USB-Blaster path works on the Cypress CY7C67200 board through the FPGA programming connection.

| Byte address | Size | Accessible by |
|---|---:|---|
| `0` | 64 KiB | CPU instruction/data; reset RAM |
| `0x10000` | 32 B | CPU data; SAD CSR |
| `0x11000` | 64 B | CPU data; timer |
| `0x20000` | 4 KiB | CPU data and JTAG; same mailbox BRAM, interconnect arbitrates |
| `0x30000` | 64 KiB | CPU instruction/data; CPU debug agent |
| `0x08000000..0x0fffffff` | 128 MiB | CPU instruction/data, SAD and JTAG; one physical SDRAM |

The published build script requires an RV32-capable GCC and Quartus `niosv/bin/elf2hex`. It embeds the service in the generated reset-RAM HEX **before mapping** and saves `firmware.sha256`. A raw Platform Designer build without this step contains no application. The System Console Avalon master cannot access reset RAM or SAD CSRs. Install the Intel USB-Blaster driver, set RUN/PROG to RUN, check `jtagconfig`, then use Quartus Programmer for volatile JTAG programming only after reviewing the compile and timing reports. See the [board-holder checklist](../../docs/usb-handoff.md) for startup, tests and recovery. Use a reserved scratch area while the processor is idle; never poke another client's frame slots. Do not infer bandwidth from the clock rate.

**Physical interface.** Device EP4CE115F29C7. Pin locations from Terasic [DE2-115 User Manual](https://www.terasic.com.tw/attachment/archive/502/DE2_115_User_manual.pdf), clock, push-button and SDRAM (table 4-28) tables, cross-checked against [DE2-115 SDRAM QSF](https://github.com/rooty19/sdram_test/blob/master/sdram_test.qsf). KEY0_N is physical KEY[0]. Use the board's 3.3 V configuration for the selected pins. No Ethernet, VGA or other user I/O. The wrapper uses a Cyclone IV ALTPLL; phase is deliberately not the University Program PLL default. The SDR controller launches registered commands on the system edge, the SDRAM samples on the delayed clock (+7.5 ns requested), and CL3 reads return on the fourth system edge. KEY resets the PLL; KEY and loss of lock assert system reset; the generated reset controller handles release.

**Memory controller.** The 22.1 installation did not contain `altera_avalon_new_sdram_controller`. `board_sdr.sv` implements fixed 50 MHz SDR, two parallel x16 chips, four banks, 13 row and 10 column bits, BL1, CL3 and auto-precharge. It accepts only one word at a time, supports byte writes, and refreshes ahead of the 64 ms/8192-row limit. It is not a high-bandwidth burst controller. Do not change the clock without redesigning the cycle limits. Run the pin-level regression from the ignored work directory with `iverilog -g2012 -s tb_sdr -o sdr.vvp ../../../hardware/de2_usb/{tb_sdr,board_sdr}.sv && vvp sdr.vvp`. The test is functional, not an AC-model or board qualification.

**Timing acceptance.** `board.sdc` constrains both directions of DQ and the SDRAM command/address pins against the forwarded clock. Its external part and PCB budgets are assumptions; confirm the fitted SDRAM speed grade, min/max clock/data trace delays, hold time, clock skew and board voltage before signing off. Check all corners and ignored SDC commands in the generated reports, including JTAG/SLD IP constraints. Quartus tool/IP licensing applies (in particular Nios V synthesis/programming); generation and map alone do not establish programming-file entitlement. No hardware pass without an attached board.
