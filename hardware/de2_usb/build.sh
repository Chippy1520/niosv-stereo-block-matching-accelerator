#!/usr/bin/env bash
# Windows Git Bash; build in a new directory so stale outputs cannot be published.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd -W)
repo=$(cd "$src/../.." && pwd -W)
q=${QUARTUS_ROOTDIR:-C:/intelFPGA_lite/22.1std/quartus}
q=${q//\\//}
bundled_rvcc="$q/../riscfree/toolchain/riscv32-unknown-elf/bin/riscv32-unknown-elf-gcc.exe"
if [[ -z ${RVCC:-} && -f $bundled_rvcc ]]; then
  export RVCC="$bundled_rvcc"
fi
hand=$repo/build/usb-handoff
mkdir -p "$hand"
work=$(mktemp -d "$hand/board-build-XXXXXX")
cd "$work"
build=$(pwd -W)
elf=usb-service.elf
manifest="$work/board-location.txt"
publish_location() {
  local current
  current=$(mktemp "$hand/.board-location-XXXXXX")
  cp "$manifest" "$current"
  mv "$current" "$hand/board-location.txt"
}
printf 'build=%s\n' "$build" > "$manifest"
publish_location
cp "$src"/{de2_usb.qsf,de2_usb.qpf,de2_usb.sv,board.sdc} .
paths="--search-path=$src,$repo/hardware/platform,\$"
"$q/sopc_builder/bin/qsys-script" "$paths" --script="$src/system.tcl" |& tee system.log
"$q/sopc_builder/bin/qsys-generate" usb_system.qsys --synthesis=VERILOG "$paths" |& tee generate.log
test -s usb_system.sopcinfo
python "$src/check_map.py" usb_system.sopcinfo
python "$repo/software/usb/build.py" --sopcinfo usb_system.sopcinfo --output "$build/$elf"
# Embed the firmware at the CPU reset vector. No separate debugger download or
# live mailbox reset is required after programming a freshly built image.
ramhex=usb_system/synthesis/submodules/usb_system_ram.hex
test -f "$ramhex"
"$q/../niosv/bin/elf2hex" --width=32 --base=0 --end=0xffff \
  --input="$elf" --output="$ramhex"
# Quartus can resolve the bare INIT_FILE name from the project directory too.
cp "$ramhex" usb_system_ram.hex
python "$src/check_firmware.py" "$elf" "$ramhex"
sha256sum "$ramhex" "$elf" > firmware.sha256
printf 'sopcinfo=%s/usb_system.sopcinfo\nelf=%s/%s\n' "$build" "$build" "$elf" >> "$manifest"
publish_location
for stage in map fit; do "$q/bin64/quartus_$stage" de2_usb |& tee "$stage.log"; done
asm_rc=0; "$q/bin64/quartus_asm" de2_usb |& tee asm.log || asm_rc=$?
"$q/bin64/quartus_sta" de2_usb |& tee sta.log
if (( asm_rc )); then exit "$asm_rc"; fi
sof=output_files/de2_usb.sof
test -s "$sof"
sha256sum "$sof" > bitstream.sha256
printf 'sof=%s/%s\n' "$build" "$sof" >> "$manifest"
publish_location
