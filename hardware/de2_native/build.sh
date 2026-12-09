#!/usr/bin/env bash
# Windows Git Bash, Quartus Lite 22.1std. Never publish a JTAG mailbox image.
set -euo pipefail
case ${1:-} in --generate|--map|--compile) ;; *) printf 'usage: %s --generate|--map|--compile\n' "$0" >&2; exit 2;; esac
src_posix=$(cd "$(dirname "$0")" && pwd)
repo_posix=$(cd "$src_posix/../.." && pwd)
src=$(cd "$src_posix" && pwd -W); repo=$(cd "$repo_posix" && pwd -W)
q=${QUARTUS_ROOTDIR:-C:/intelFPGA_lite/22.1std/quartus}; q=${q//\\//}
bundled_rvcc="$q/../riscfree/toolchain/riscv32-unknown-elf/bin/riscv32-unknown-elf-gcc.exe"
if [[ -z ${RVCC:-} && -f $bundled_rvcc ]]; then
  export RVCC="$bundled_rvcc"
fi
controller=${NATIVE_USB_CONTROLLER:-isp1362}
case "$controller" in isp1362|cypress) ;; *) echo "Unknown controller: $controller" >&2; exit 2;; esac
mkdir -p "$repo_posix/build/native"; cd "$(mktemp -d "$repo_posix/build/native/$controller-XXXXXX")"; pwd -W
cp "$src_posix"/{de2_native.qsf,de2_native.qpf,de2_native.sv} "$repo_posix/hardware/de2_usb/board.sdc" .
cypress=0
map_options=()
fit_options=()
if [[ $controller == cypress ]]; then
  sed -i '/OTG_DACK_N\|OTG_FSPEED\|OTG_LSPEED/d' de2_native.qsf
  echo 'set_global_assignment -name VERILOG_MACRO "CYPRESS_USB=1"' >> de2_native.qsf
  cypress=1
  map_options+=(--cypress)
  fit_options+=(--seed=2)
fi
printf 'set cypress %d\n' "$cypress" > configure.tcl
cat "$src_posix/system.tcl" >> configure.tcl
paths="--search-path=$src,$repo/hardware/de2_usb,$repo/hardware/platform,\$"
"$q/sopc_builder/bin/qsys-script" "$paths" --script=configure.tcl |& tee system.log
"$q/sopc_builder/bin/qsys-generate" native_system.qsys --synthesis=VERILOG "$paths" |& tee generate.log
test -s native_system.sopcinfo
python "$src/check_map.py" native_system.sopcinfo "${map_options[@]}"
[[ $1 != --generate ]] || exit 0
if [[ $1 == --compile ]]; then
  NATIVE_ELF="$(pwd -W)/native-batch.elf"
  if [[ $controller == cypress ]]; then
    python "$repo/software/batch/build.py" --cypress "${CYPRESS_PCD:?path to pcd_asm.h from the Terasic Cypress System CD required}" --output "$NATIVE_ELF"
  else
    python "$repo/software/batch/build.py" --require-ids --vid "${NATIVE_USB_VID:?assigned VID required}" --pid "${NATIVE_USB_PID:?assigned PID required}" --output "$NATIVE_ELF"
  fi
  hex=native_system/synthesis/submodules/native_system_ram.hex
  test -f "$hex"; "$q/../niosv/bin/elf2hex" --width=32 --base=0 --end=0xffff --input="$NATIVE_ELF" --output="$hex"; cp "$hex" native_system_ram.hex
  python "$repo/hardware/de2_usb/check_firmware.py" "$NATIVE_ELF" "$hex" --max-segment-end 57344
fi
"$q/bin64/quartus_map" de2_native |& tee map.log
[[ $1 != --map ]] || exit 0
"$q/bin64/quartus_fit" de2_native "${fit_options[@]}" |& tee fit.log
for stage in sta asm; do "$q/bin64/quartus_$stage" de2_native |& tee "$stage.log"; done
