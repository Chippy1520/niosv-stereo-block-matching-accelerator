"""Run the early-stop RTL probe and compare its accepted edge to full-frame counts."""
import csv
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/usb-handoff/latency'
TOP = 'tb_strip_latency'
SIZES = [(320, 240), (640, 480), (960, 540), (1280, 720), (1920, 1080)]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with (ROOT / 'docs/resolution-counts.csv').open(newline='') as f:
        counts = list(csv.DictReader(f))
    for w, h in SIZES:
        exe = OUT / f'probe-{w}'
        cmd = ['iverilog', '-g2012', '-s', TOP, f'-P{TOP}.W={w}', f'-P{TOP}.H={h}',
               '-o', exe, *sorted((ROOT / 'rtl').glob('*.sv')), ROOT / f'tests/perf/{TOP}.sv']
        with (OUT / f'build-{w}.log').open('w') as log:
            subprocess.run(cmd, cwd=OUT, stdout=log, stderr=subprocess.STDOUT, check=True)
        for p in (0, 1):
            out = subprocess.run(['vvp', exe, f'+PROFILE={p}'], cwd=OUT, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)
            (OUT / f'{w}-{p}.log').write_text(out.stdout)
            out.check_returncode()
            m = re.search(rf'^PASS {w}x{h} profile={p} .* accepted=(\d+) record=[0-9a-f]+$',
                          out.stdout, re.MULTILINE)
            refs = {r['first_write'] for r in counts if
                    (r['img_w'], r['img_h'], r['n'], r['profile']) == tuple(map(str, (w, h, 3, p)))}
            if not m or refs != {m[1]}:
                raise ValueError(f'{w}x{h} profile {p}: first-write mismatch: {refs} vs {out.stdout}')
            print(m[0], flush=True)


if __name__ == '__main__':
    main()
