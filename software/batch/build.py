"""Freestanding Nios V/m batch build: --core doesn't need a USB driver."""
import argparse
import os
from pathlib import Path
import runpy
import subprocess

here = Path(__file__).resolve().parent
usb = here.parent / 'usb'
root = here.parents[1]
out = root / 'build/batch-fw'

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--core', action='store_true', help='link relocatable service only')
    p.add_argument('--output', type=Path, help='output file (default: under build/batch-fw)')
    p.add_argument('--usb-source', type=Path, default=here/'native_usb.c')
    p.add_argument('--vid', type=lambda v:int(v,0), default=0)
    p.add_argument('--pid', type=lambda v:int(v,0), default=0)
    p.add_argument('--require-ids', action='store_true', help='reject link-check IDs in board builds')
    args = p.parse_args()
    if bool(args.vid)!=bool(args.pid) or not all(0<=x<=65535 for x in (args.vid,args.pid)):
        p.error('supply both authorized nonzero 16-bit IDs, or neither for link-only')
    if args.require_ids and not args.vid:
        p.error('board build requires nonzero assigned IDs')
    if not args.core and not args.usb_source.is_file():
        p.error('supply --usb-source path/to/native_usb.c, or --core')
    out.mkdir(parents=True, exist_ok=True)
    cc = runpy.run_path(str(usb/'build.py'))['compiler']()
    flags = [cc, '-march=rv32i', '-mabi=ilp32', '-Os', '-std=c11', '-Wall', '-Wextra',
             '-Werror', '-ffreestanding', '-fno-pic', '-msmall-data-limit=0', '-mno-relax',
             '-nostdlib', '-nostartfiles', '-Wl,--build-id=none',
             '-I'+os.environ.get('BSP_INCLUDE', str(usb/'standalone'))]
    src = [here/f for f in ('start.S', 'batch.c', 'board.c', 'native_service.c')]
    if args.core:
        flags += ['-r']; target = out/'batch-core.o'
    else:
        flags += ['-T', here/'reset.ld', f'-DNATIVE_USB_VID={args.vid}', f'-DNATIVE_USB_PID={args.pid}']; src.append(args.usb_source)
        target = out/'batch-service.elf'
    target = args.output or target
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([*flags, *src, '-lgcc', '-o', target], check=True)
    print(target)
