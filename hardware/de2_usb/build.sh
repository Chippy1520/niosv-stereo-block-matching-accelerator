#!/usr/bin/env bash
# Windows Git Bash; build in a new directory so stale outputs cannot be published.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd -W)
repo=$(cd "$src/../.." && pwd -W)
q=${QUARTUS_ROOTDIR:-C:/intelFPGA_lite/22.1std/quartus}
q=${q//\\//}
hand=$repo/build/usb-handoff
mkdir -p "$hand"
work=$(mktemp -d "$hand/board-build-XXXXXX")
cd "$work"
cp "$src"/{de2_usb.qsf,de2_usb.qpf,de2_usb.sv,board.sdc} .
paths="--search-path=$src,$repo/hardware/platform,\$"
"$q/sopc_builder/bin/qsys-script" "$paths" --script="$src/system.tcl" |& tee system.log
"$q/sopc_builder/bin/qsys-generate" usb_system.qsys --synthesis=VERILOG "$paths" |& tee generate.log
test -s usb_system.sopcinfo
python "$src/check_map.py" usb_system.sopcinfo
python "$repo/software/usb/build.py"
# Embed the firmware at the CPU reset vector. No separate debugger download or
# live mailbox reset is required after programming a freshly built image.
ramhex=usb_system/synthesis/submodules/usb_system_ram.hex
test -f "$ramhex"
"$q/../niosv/bin/elf2hex" --width=32 --base=0 --end=0xffff \
  --input="$repo/software/usb/out/usb-service.elf" --output="$ramhex"
# Quartus can resolve the bare INIT_FILE name from the project directory too.
cp "$ramhex" usb_system_ram.hex
python "$src/check_firmware.py" "$repo/software/usb/out/usb-service.elf" "$ramhex"
sha256sum "$ramhex" "$repo/software/usb/out/usb-service.elf" > firmware.sha256
printf 'sopcinfo=%s/usb_system.sopcinfo\nbuild=%s\n' "$(pwd -W)" "$(pwd -W)" > "$hand/board-location.tmp"
mv "$hand/board-location.tmp" "$hand/board-location.txt"
for stage in map fit; do "$q/bin64/quartus_$stage" de2_usb |& tee "$stage.log"; done
asm_rc=0; "$q/bin64/quartus_asm" de2_usb |& tee asm.log || asm_rc=$?
for f in output_files/*.sof; do [[ ! -s $f ]] || printf 'sof=%s/%s\n' "$(pwd -W)" "$f" >> "$hand/board-location.txt"; done
"$q/bin64/quartus_sta" de2_usb |& tee sta.log
exit "$asm_rc"
