#!/usr/bin/env bash
# Windows Git Bash, Quartus Lite 22.1std. Never publish a JTAG mailbox image.
set -euo pipefail
case ${1:-} in --generate|--map|--compile) ;; *) printf 'usage: %s --generate|--map|--compile\n' "$0" >&2; exit 2;; esac
src=$(cd "$(dirname "$0")" && pwd -W); repo=$(cd "$src/../.." && pwd -W)
q=${QUARTUS_ROOTDIR:-C:/intelFPGA_lite/22.1std/quartus}; q=${q//\\//}
mkdir -p "$repo/build/native"; cd "$(mktemp -d "$repo/build/native/isp1362-XXXXXX")"; pwd
cp "$src"/{de2_native.qsf,de2_native.qpf,de2_native.sv} "$repo/hardware/de2_usb/board.sdc" .
paths="--search-path=$src,$repo/hardware/de2_usb,$repo/hardware/platform,\$"
"$q/sopc_builder/bin/qsys-script" "$paths" --script="$src/system.tcl" |& tee system.log
"$q/sopc_builder/bin/qsys-generate" native_system.qsys --synthesis=VERILOG "$paths" |& tee generate.log
test -s native_system.sopcinfo
python "$src/check_map.py" native_system.sopcinfo
[[ $1 != --generate ]] || exit 0
if [[ $1 == --compile ]]; then
  NATIVE_ELF="$(pwd -W)/native-batch.elf"
  python "$repo/software/batch/build.py" --require-ids --vid "${NATIVE_USB_VID:?assigned VID required}" --pid "${NATIVE_USB_PID:?assigned PID required}" --output "$NATIVE_ELF"
  hex=native_system/synthesis/submodules/native_system_ram.hex
  test -f "$hex"; "$q/../niosv/bin/elf2hex" --width=32 --base=0 --end=0xffff --input="$NATIVE_ELF" --output="$hex"; cp "$hex" native_system_ram.hex
  python "$repo/hardware/de2_usb/check_firmware.py" "$NATIVE_ELF" "$hex" --max-segment-end 57344
fi
"$q/bin64/quartus_map" de2_native |& tee map.log
[[ $1 != --map ]] || exit 0
for stage in fit sta asm; do "$q/bin64/quartus_$stage" de2_native |& tee "$stage.log"; done
