"""Check measured stage records against an event model and export them to CSV."""
import argparse
import csv
import json
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
predict = runpy.run_path(str(ROOT / 'tests/perf/timing_oracle.py'))['predict']


def validate(frame, stage):
    w, h, k, lanes, profile = (frame[key] for key in ('img_w', 'img_h', 'k', 'lanes', 'profile'))
    model = predict(w, h, k, lanes, profile)
    gaps = model['write_spacing']
    outputs = max(0, w-k-lanes+2) * max(0, h-k+1)
    levels = (k-1).bit_length()
    winner = 3 + levels + max(1, (lanes-1).bit_length())
    issue = model['first_eligible_issue']
    expected = {key: model[key] for key in ('first_read', 'first_row_ready', 'kth_row_ready', 'first_scan', 'first_write', 'last_write')}
    expected.update(cycles=model['done'], writes=outputs, first_issue=issue,
                    loaded_rows=h if outputs else 0, border_scan_cycles=(k+lanes-2)*(h-k+1) if outputs else 0,
                    row_load_min=model['load_min'], row_load_max=model['load_max'], row_load_total=model['load_total'],
                    first_k_load_cycles=model['kth_row_ready']-k if outputs else None,
                    first_k_words=2*k*((w+3)//4) if outputs else None,
                    housekeeping_cycles=model['control_total'], eligible_issue_cycles=outputs,
                    wait_winner_cycles=outputs*(winner+1), output_write_cycles=outputs+frame['write_stalls'],
                    interval_count=sum(gaps.values()), interval_sum=sum(gap*n for gap,n in gaps.items()),
                    interval_min=min(gaps, default=None), interval_max=max(gaps, default=None))
    for key, offset in [('first_ram', 0), ('first_taps', 1), ('first_abs', 2), ('first_vertical', 2+levels),
                        ('first_window', 3+levels), ('first_winner', winner), ('first_offer', winner+1)]:
        expected[key] = issue + offset if outputs else None
    expected['load_check'] = model['load_total']
    expected['active_check'] = model['active_total']
    measured = dict(frame, **stage)
    measured['load_check'] = stage['left_load_cycles'] + stage['right_load_cycles']
    measured['active_check'] = sum(stage[key] for key in ('border_scan_cycles', 'eligible_issue_cycles',
                                                          'wait_winner_cycles', 'output_write_cycles'))
    for key, value in expected.items():
        if measured[key] != (-1 if value is None else value):
            raise ValueError(f'{w}x{h} profile {profile}: {key} measured {measured[key]}, expected {value}')


def rows(paths):
    for path in paths:
        data = json.loads(path.read_text(encoding='utf-8'))
        if [f['profile'] for f in data['profiles']] != [0, 1]:
            raise ValueError(f'{path}: expected both memory profiles in order')
        for frame, stage in zip(data['profiles'], data['pipeline'], strict=True):
            validate(frame, stage)
            yield {'case': data['case'], 'simulator': data['simulator'], 'clock_ns': data['clock_ns'], **frame, **stage}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records', nargs='+', type=Path, help='per-case JSON from run_frame_counts.py')
    parser.add_argument('--csv', type=Path, help='default: stdout')
    args = parser.parse_args()
    results = list(rows(args.records))  # Validate all records before creating output.
    def write(out):
        writer = csv.DictWriter(out, results[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(results)
    if args.csv:
        with args.csv.open('w', encoding='utf-8', newline='') as f:
            write(f)
    else:
        write(sys.stdout)
