# Connect the accelerator

[`stereo_sad_accel_hw.tcl`](platform/stereo_sad_accel_hw.tcl) packages the [controller](../rtl/stereo_sad_accel.sv) and its datapath. The CPU writes the three **accelerator-visible byte addresses** to the CSR slave and starts the frame. The accelerator is a second bus master: it reads the two images and writes results directly to shared memory. No DMA software loop or interrupt is required.

## Reproduce the small Nios V/m system

[`shared_ram.tcl`](platform/shared_ram.tcl) is a complete Platform Designer example: CPU and accelerator share 64 KiB of on-chip RAM starting at zero; the CPU sees the accelerator CSRs at `0x10000`. It uses 19×15 pixels, a 3×3 window, five disparities and a 50 MHz clock. It is not the VGA configuration and contains **no SDRAM controller**.

Run in an empty build directory with Quartus 22.1std tools on PATH and `REPO` set to the absolute checkout path:

```sh
qsys-script "--search-path=$REPO/hardware/platform,\$" --script="$REPO/hardware/platform/shared_ram.tcl"
qsys-generate shared_ram.qsys --synthesis=VERILOG "--search-path=$REPO/hardware/platform,\$"
quartus_sh -t "$REPO/hardware/platform/check_map.tcl" shared_ram
mkdir -p bsp
niosv-bsp -c -s=shared_ram.sopcinfo -t=hal -i=cpu bsp/settings.bsp
```

On Windows use a scratch path without spaces for BSP generation if the 22.1 launcher misquotes the path. For a component-only project instead, generate [`check_component.tcl`](platform/check_component.tcl) and map `smoke` rather than `shared_ram`.

### Run the CPU comparison in Questa

The [C program](../software/shared_ram_smoke.c) fills two images, calls the [driver](../software/stereo_sad.h), then compares every output word with a CPU-calculated answer. The [simulation reset entry](../tests/system/reset.S) reports the return code through scratch. Zero means the comparison passed.

With a RISC-V ELF GCC in `CC`, Intel `elf2hex` and Questa on PATH, and `QUARTUS_ROOTDIR` pointing to the `quartus` installation directory, run in the same disposable build directory:

```sh
"$CC" -march=rv32ia -mabi=ilp32 -mno-relax -msmall-data-limit=0 -Os -ffreestanding -nostdlib \
  -Ibsp -Ibsp/HAL/inc -Tbsp/linker.x "$REPO/tests/system/reset.S" \
  "$REPO/software/shared_ram_smoke.c" -lgcc -o smoke.elf
python "$REPO/tests/system/questa.py" shared_ram/synthesis smoke.elf
```

The runner uses the generated interconnect and Intel's installed **Mentor** CPU models. This avoids requesting unrelated simulator models that may be absent from a Lite installation. It does not modify the installed IP. See [verification results](../docs/verification/frame-controller.md).

## Move from on-chip RAM to the DE2-115

1. Start from a working **board** project with verified SDRAM pins, I/O standards, clock phase, reset sequencing and timing constraints. The tracked component QSFs are not a substitute. Verify the intended image region with CPU reads and writes first.
2. Connect the CPU data manager to `sad.csr` (32-byte window; full-word accesses). Connect both `sad.memory` and the CPU data manager to the same SDRAM. Confirm both masters' address maps. Reads must assert `readdatavalid` at least one cycle after command acceptance. Reset the master, interconnect and memory interface together.
3. Regenerate the BSP; follow the [packing, cache and ownership contract](../software/README.md). The three buffers must not overlap or wrap the address bus. Test ID and scratch, then repeated frames against a CPU reference including untouched borders.
4. Fit and time the **combined board design** before programming or claiming throughput. The standalone accelerator fit is not board timing closure.
