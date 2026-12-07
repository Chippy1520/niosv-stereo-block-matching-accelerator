# USB-system functional fixtures

`tb_board_sdr.sv` decodes actual pin commands against a small SDR SDRAM model (initialization, refresh, address extremes, byte masking and CL3). It does not check a physical PCB. From the root:

```
iverilog -g2012 -s tb_board_sdr -o build/sdr.vvp hardware/de2_usb/board_sdr.sv tests/usb_system/tb_board_sdr.sv
vvp build/sdr.vvp
```

`tb_usb_fixture.sv` boots the actual RV32 service ELF on the Intel Nios V/m simulation model and instantiates the same VGA three-strip RTL. A dual-port RAM substitutes for each host-visible region, so this fixture exercises the CPU, bus, mailbox, DMA and returned result, **not** the cable or the physical SDRAM. It rejects a bad slot, uses a nonzero slot for a known-shift pair and checks every result and untouched border. Questa FPGA Starter Edition must be licensed for simulation. Obtain Intel IP locally; do not redistribute generated vendor sources.

Windows Git Bash (start at the repo root, with RV32 GCC available; create a new empty working directory):

```bash
repo=$(pwd -W); q=C:/intelFPGA_lite/22.1std/quartus; export QUARTUS_ROOTDIR="$q"
export PATH="$q/sopc_builder/bin:$q/../niosv/bin:$q/../questa_fse/win64:$PATH"
python software/usb/build.py
mkdir -p build/usb-handoff; work=$(mktemp -d build/usb-handoff/fixture-XXXXXX); cd "$work"
qsys-script "--search-path=$repo/hardware/platform,\$" --script="$repo/tests/usb_system/fixture.tcl"
qsys-generate usb_fixture.qsys --synthesis=VERILOG "--search-path=$repo/hardware/platform,\$"
python "$repo/tests/usb_system/questa.py" usb_fixture/synthesis "$repo/software/usb/out/usb-service.elf" --out run
```

Success requires an explicit `PASS usb_fixture: CPU ELF ...` marker. Compiling or loading a model isn't a pass.
