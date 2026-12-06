"""Run the generated Nios V/m subsystem and a linked smoke ELF in a scratch directory."""
import argparse
import os
from pathlib import Path
import re
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('synthesis', type=Path, help='generated shared_ram/synthesis directory')
p.add_argument('elf', type=Path, help='RV32 smoke program linked with the generated BSP linker.x')
a = p.parse_args()
synth = a.synthesis.resolve()
mentor = Path(os.environ['QUARTUS_ROOTDIR']).parent / 'ip/altera/soft_processor/intel_niosv_m/mentor'
# Use the generated interconnect as-is and Intel's Questa models for the CPU IP.
qip = (synth / 'shared_ram.qip').read_text()
files = []
for rel in re.findall(r'-name (?:VERILOG|SYSTEMVERILOG)_FILE \[file join .*? "([^"]+)"\]', qip):
    model = mentor / Path(rel).name
    files.append(model if model.is_file() else synth / rel)

subprocess.run(['elf2hex', '--width=32', '--base=0', '--end=0xffff',
                f'--input={a.elf.resolve()}', '--output=shared_ram_ram.hex'], check=True)
subprocess.run(['vlib', 'work'], check=True)
subprocess.run(['vlog', '-sv', '-sfcu', f'+incdir+{synth}/submodules', f'+incdir+{mentor}',
                *files, Path(__file__).with_name('tb_shared_ram.sv').resolve()], check=True)
libs = ['altera_mf_ver', 'lpm_ver', 'altera_ver', 'cycloneive_ver', 'altera_lnsim_ver']
subprocess.run(['vsim', '-c', *[arg for lib in libs for arg in ('-L', lib)],
                '-l', 'firmware.log', '-do', 'run -all; quit -f', 'tb_shared_ram'], check=True)
if 'PASS shared_ram:' not in Path('firmware.log').read_text(errors='replace'):
    raise SystemExit('CPU did not report a matching frame; see firmware.log')
