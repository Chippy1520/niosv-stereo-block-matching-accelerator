"""Run the independent SAD2 depth8 integration bench with Icarus on PATH."""
from pathlib import Path
import argparse
import subprocess
import runpy

ROOT = Path(__file__).resolve().parents[1]
DATAPATH_SOURCES = runpy.run_path(str(ROOT / 'scripts/run_tests.py'))['DATAPATH_SOURCES']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lanes', type=int, nargs='+', default=[1, 5, 32, 64], choices=[1, 5, 32, 64])
    args = parser.parse_args()
    work = ROOT / 'build' / 'depth8-rtl'
    work.mkdir(parents=True, exist_ok=True)
    for lanes in args.lanes:
        top = 'tb_sad2_depth8'
        image = work / f'{top}_{lanes}.vvp'
        cmd = ['iverilog', '-g2012', '-s', top, f'-P{top}.LANES={lanes}', '-o', image,
               *(ROOT / 'rtl' / f for f in [*DATAPATH_SOURCES, 'stereo_sad_burst.sv']),
               ROOT / 'tests/rtl' / f'{top}.sv']
        with image.with_suffix('.log').open('w') as log:
            subprocess.run(cmd, stderr=log, check=True, timeout=60)
        subprocess.run(['vvp', image], check=True, timeout=120)


if __name__ == '__main__':
    main()
