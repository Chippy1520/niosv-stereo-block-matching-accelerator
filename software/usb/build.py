"""Cross-build the freestanding service. Set RVCC to override tool discovery."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
OUT = HERE / 'out'
ELF = OUT / 'usb-service.elf'


def compiler():
    if os.environ.get('RVCC'):
        return os.environ['RVCC']
    for name in ('riscv32-unknown-elf-gcc', 'riscv64-unknown-elf-gcc', 'riscv32-esp-elf-gcc'):
        if path := shutil.which(name):
            return path
    for root in (HERE.parents[1]/'build/tools', HERE.parents[1]/'tools', Path('C:/Espressif/tools/riscv32-esp-elf')):
        for path in sorted(root.glob('**/riscv*gcc.exe')):
            return str(path)
    raise SystemExit('Set RVCC to an RV32-capable GCC executable')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ELF)
    parser.add_argument('--sopcinfo', type=Path, help='use the generated JTAG hardware profile')
    args = parser.parse_args()
    elf = args.output.resolve()
    elf.parent.mkdir(parents=True, exist_ok=True)
    profile_flags = []
    if args.sopcinfo:
        sad = ET.parse(args.sopcinfo).getroot().find("module[@name='sad']")
        if sad is None:
            parser.error('generated system has no sad module')
        lanes, strips = (sad.findtext(f"parameter[@name='{param}']/value")
                          for param in ('LANES', 'N'))
        if (lanes, strips) not in {('32', '3'), ('64', '1')}:
            parser.error(f'unsupported JTAG profile: {lanes} lanes, {strips} strips')
        profile_flags = [f'-DUSB_D={lanes}', f'-DUSB_CORES={strips}']
    subprocess.run([compiler(), '-march=rv32i', '-mabi=ilp32', '-Os', '-std=c11',
                    '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-pic',
                    '-msmall-data-limit=0', '-mno-relax', '-nostdlib', '-nostartfiles',
                    '-Wl,--build-id=none,-s', '-Tstandalone/reset.ld',
                    '-I' + os.environ.get('BSP_INCLUDE', 'standalone'),
                    *profile_flags, 'start.S', 'service.c', '-o', str(elf)], cwd=HERE, check=True)
    print(elf)
