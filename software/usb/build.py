"""Cross-build the freestanding service. Set RVCC to override tool discovery."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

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
    elf = parser.parse_args().output.resolve()
    elf.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([compiler(), '-march=rv32i', '-mabi=ilp32', '-Os', '-std=c11',
                    '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-pic',
                    '-msmall-data-limit=0', '-mno-relax', '-nostdlib', '-nostartfiles',
                    '-Wl,--build-id=none,-s', '-Tstandalone/reset.ld',
                    '-I' + os.environ.get('BSP_INCLUDE', 'standalone'),
                    'start.S', 'service.c', '-o', str(elf)], cwd=HERE, check=True)
    print(elf)
