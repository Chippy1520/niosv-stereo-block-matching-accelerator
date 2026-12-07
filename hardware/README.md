# Connect the Avalon accelerator

![Nios V controls the accelerator; both managers reach the same frame memory](../docs/diagrams/avalon.png)

[Editable diagram](../docs/diagrams/avalon.excalidraw) · [Register map and C API](../software/README.md) · [Paper design](../docs/design.md) · [Verification](../docs/verification.md)

[`stereo_sad_accel_hw.tcl`](platform/stereo_sad_accel_hw.tcl) packages the [strip wrapper](../rtl/stereo_sad_strips.sv). Its `N` parameter defaults to 1, which instantiates the [original controller](../rtl/stereo_sad_accel.sv) directly. Larger values split full-width bands across cores on the **same** memory port. The CPU programs `sad.csr`; `sad.memory` reads both images and writes final results. There is no interrupt, strip-copy step or new firmware API.

## Reproduce the small Nios V/m system

[`shared_ram.tcl`](platform/shared_ram.tcl) is the executable wiring example, not a VGA or SDRAM system. It uses 19×15 pixels, K=3 and five disparities. In Platform Designer:

* Connect `clock.clk` (50 MHz) to `cpu.clk`, `ram.clk1` and `sad.clock`; distribute `clock.clk_reset` to `cpu.reset`, `ram.reset1` and `sad.reset`. Export `clk` and `reset`.
* Map `ram.s1` at zero for **all three** managers: `cpu.instruction_manager`, `cpu.data_manager` and `sad.memory`. Set the CPU reset slave to `ram.s1`. The shared RAM is 64 KiB. The accelerator manager uses byte addresses, 32-bit data, `waitrequest`, and one outstanding read with `readdatavalid` returned **after** the acceptance cycle.
* Map `cpu.data_manager` to `sad.csr` at `0x10000`. The CSR agent uses **word** addressing on its local port, with zero read latency; Platform Designer translates the CPU's byte addresses. The script also wires the CPU timer and debug agents.

Start in the checkout root in Git Bash with Quartus 22.1std and Nios V tools on PATH. Generate fresh RTL and BSP files in a new scratch directory (use a space-free `TMPDIR` for the Windows BSP launcher):

Optionally add `--cmd="set strip_count 3"` to the `qsys-script` invocation below to exercise three bands; omit it for the single-core baseline. This is a build-time choice, not a runtime CSR. Confirm `.N (3)` on the `stereo_sad_strips` instance in the generated `shared_ram/synthesis/shared_ram.v` before interpreting a multicore test.

```sh
REPO=$(pwd -W)
work=$(mktemp -d) && cd "$work" || exit 1
qsys-script "--search-path=$REPO/hardware/platform,\$" --script="$REPO/hardware/platform/shared_ram.tcl"
qsys-generate shared_ram.qsys --synthesis=VERILOG "--search-path=$REPO/hardware/platform,\$"
quartus_sh -t "$REPO/hardware/platform/check_map.tcl" shared_ram
mkdir -p bsp
niosv-bsp -c -s=shared_ram.sopcinfo -t=hal -i=cpu bsp/settings.bsp
BSP="$(pwd -W)/bsp"
SYNTH="$(pwd -W)/shared_ram/synthesis"
```

Check `bsp/system.h`: `RAM_BASE=0x0`, `SAD_BASE=0x10000`, `SAD_SPAN=32`, `SAD_IRQ=-1`. Regenerate after RTL or map changes: Platform Designer copies the sources.

### Run the CPU comparison in Questa

Continue in the same shell and directory. Set `CC` to your RV32 bare-metal GCC executable and **export `QUARTUS_ROOTDIR`** for the Python runner. Put Python, Intel `elf2hex` and Questa on PATH.

The loop runs two firmware images sequentially in separate directories on the generated interconnect with Intel’s Mentor CPU models. The [frame comparison](../software/shared_ram_smoke.c) checks every output word; the [API regression](../tests/system/test_api.c) checks errors, busy rejection and timeout recovery. Neither uses a host MMIO mock.

```sh
(set -e
for src in "$REPO/software/shared_ram_smoke.c" "$REPO/tests/system/test_api.c"; do
  name=$(basename "$src" .c)
  mkdir -p "$name"
  "$CC" -Wall -Wextra -Werror -march=rv32ia -mabi=ilp32 -mno-relax -msmall-data-limit=0 \
    -Os -ffreestanding -nostdlib -I"$BSP" -I"$BSP/HAL/inc" -I"$REPO/software" \
    -T"$BSP/linker.x" "$REPO/tests/system/reset.S" "$src" -lgcc -o "$name/test.elf"
  (cd "$name" && python "$REPO/tests/system/questa.py" "$SYNTH" test.elf)
done
)
```

The simulation reset entry reports `0x600d0000 | main()` through scratch; `firmware.log` must contain `PASS shared_ram:`. The runner uses installed models without modifying vendor IP.

## Move from on-chip RAM to the DE2-115

Start with a board project with verified SDRAM pins, I/O standards, clocks, reset sequencing and constraints. Connect both data managers to the same SDRAM, confirm both address maps, and reset the accelerator, interconnect and memory interface together. Verify CPU memory access first, then run repeated frames against a CPU reference using the [packing, cache and ownership contract](../software/README.md). Fit and time the **combined board design** before programming or claiming throughput; the RAM simulation is not board validation.
