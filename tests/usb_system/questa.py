"""Run the board service ELF against the mailbox and generated N=3 VGA datapath.
Generate fixture.tcl first (see README). Work products go to --out, never source.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import shutil


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('synthesis', type=Path)
    ap.add_argument('elf', type=Path)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    synth = args.synthesis.resolve()
    elf = args.elf.resolve(strict=True)
    d = args.out.resolve()
    d.mkdir(parents=True, exist_ok=True)
    mentor = Path(os.environ['QUARTUS_ROOTDIR']).parent / 'ip/altera/soft_processor/intel_niosv_m/mentor'
    files = []
    qip = (synth/'usb_fixture.qip').read_text()
    for rel in re.findall(r'-name (?:VERILOG|SYSTEMVERILOG)_FILE \[file join .*? "([^"]+)"\]', qip):
        model = mentor / Path(rel).name
        files.append(model if model.is_file() else synth/rel)
    if not files or not any(p.name == 'stereo_sad_strips.sv' for p in files):
        raise ValueError('generated QIP lacks N-strip RTL')
    def run(*args):
        subprocess.run(args, check=True, cwd=d)
    for name in ('mailbox', 'frames'):
        f = f'usb_fixture_{name}.hex'
        shutil.copyfile(synth/'submodules'/f, d/f)
    run('elf2hex','--width=32','--base=0','--end=0xffff',f'--input={elf}','--output=usb_fixture_ram.hex')
    if not (d/'work').exists(): run('vlib','work')
    run('vlog','-sv','-sfcu',f'+incdir+{synth}/submodules',f'+incdir+{mentor}',*files,Path(__file__).with_name('tb_usb_fixture.sv').resolve())
    libs = ['altera_mf_ver','lpm_ver','altera_ver','cycloneive_ver','altera_lnsim_ver']
    run('vsim','-c',*[arg for lib in libs for arg in ('-L',lib)],'-l','usb_system.log','-do','run -all; quit -f','tb_usb_fixture')
    if 'PASS usb_fixture: CPU ELF' not in (d/'usb_system.log').read_text(errors='replace'):
        raise SystemExit('No completion marker; see usb_system.log')


if __name__ == '__main__':
    main()
