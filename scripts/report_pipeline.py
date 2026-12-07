"""Validate frame measurements and optionally compare to a saved baseline CSV."""
import argparse
import csv
import json
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
validate = runpy.run_path(str(ROOT/'tests/perf/timing_oracle.py'))['validate']
MATCH = ('case', 'img_w', 'img_h', 'k', 'lanes', 'clock_ns', 'profile')


def key(row):
    return tuple(str(row[k]) for k in MATCH)


def rows(paths, baseline=None):
    for path in paths:
        data = json.loads(path.read_text(encoding='utf-8'))
        if [f['profile'] for f in data['profiles']] != [0, 1]:
            raise ValueError(f'{path}: expected both memory profiles in order')
        for frame, stage in zip(data['profiles'], data['pipeline'], strict=True):
            validate(frame, stage)
            row = {'case': data['case'], 'simulator': data['simulator'], 'clock_ns': data['clock_ns'], **frame, **stage}
            if baseline is not None:
                old = baseline.get(key(row))  # e.g. mini has no historical row
                row['baseline_cycles'] = int(old['cycles']) if old else None
                row['cycle_speedup'] = int(old['cycles'])/frame['cycles'] if old else None
            yield row


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records', nargs='+', type=Path, help='per-case JSON from run_frame_counts.py')
    parser.add_argument('--baseline', type=Path, help='use git show 8d99bbc:docs/pipeline-counts.csv to obtain serial measurements')
    parser.add_argument('--csv', type=Path, help='default: stdout')
    args = parser.parse_args()
    baseline = None
    if args.baseline:
        with args.baseline.open(encoding='utf-8', newline='') as f:
            baseline = {key(row): row for row in csv.DictReader(f)}
    results = list(rows(args.records, baseline))
    def write(out):
        writer = csv.DictWriter(out, results[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(results)
    if args.csv:
        with args.csv.open('w', encoding='utf-8', newline='') as f:
            write(f)
    else:
        write(sys.stdout)
