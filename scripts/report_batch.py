"""Summarize one completed native batch capture. Wall and observed device time are distinct."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median

PIXELS = 640 * 480


def summarize(folder):
    receipt = json.loads((folder/'complete.json').read_text(encoding='utf-8'))
    count = receipt['frames']
    with (folder/'telemetry.csv').open(newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    if type(count) is not int or count < 1 or len(rows) != count:
        raise ValueError('receipt and telemetry frame counts disagree')
    times = []
    last = 0
    for i, row in enumerate(rows):
        ticks = (int(row['done_observed_tick']) - int(row['start_tick'])) & 0xffffffff
        hz, observed = int(row['clock_hz']), int(row['host_since_run_ns'])
        if int(row['frame_id']) != i or ticks != int(row['elapsed_ticks']) or hz <= 0 or observed <= last:
            raise ValueError(f'frame {i}: invalid timing or sequence')
        if (folder/f'{i:03d}.disp.u8').stat().st_size != PIXELS:
            raise ValueError(f'frame {i}: incomplete disparity map')
        last = observed
        times.append(1000*ticks/hz)
    preload = receipt['preload_ns']/1e9
    received = last/1e9
    final = receipt['run_through_final_ok_ns']/1e9
    if preload <= 0 or not 0 < received <= final:
        raise ValueError('invalid host interval')
    return (f'{count} full 640x480 maps; {count*PIXELS:,} disparity bytes\n'
            f'Preload (including acknowledgements): {preload:.3f} s ({2*count*PIXELS/preload/1e6:.3f} useful MB/s)\n'
            f'RUN to last CRC-checked MAP receipt: {received:.3f} s\n'
            f'RUN through final ACK/OK, including depth conversion and writes: {final:.3f} s\n'
            f'Preload + run through final OK: {preload+final:.3f} s\n'
            f'Nios START to observed DONE: median {median(times):.3f} ms, worst {max(times):.3f} ms\n'
            'Device observations include polling delay. Host and device clocks are not synchronized.\n'
            'This validates receipt consistency and sizes, not pixel correctness or physical-board provenance.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    a = parser.parse_args()
    try:
        print(summarize(a.capture))
    except (OSError, ValueError, KeyError, TypeError) as e:
        parser.exit(1, f'Incomplete or invalid capture: {e}\n')
