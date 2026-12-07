"""Full-plane USB/JTAG frame budgets; rates are decimal payload MB/s, not TCK."""
import argparse
import csv
from dataclasses import dataclass
from math import ceil, isfinite
from pathlib import Path

RECORDS = Path(__file__).resolve().parents[1] / 'docs/resolution-counts.csv'
CLOCK = 50_000_000  # simulation assumption, not fitted board frequency


def align(n, boundary):
    return (n + boundary - 1) // boundary * boundary


@dataclass(frozen=True)
class Frame:
    width: int
    height: int

    def __post_init__(self):
        if min(self.width, self.height) <= 0:
            raise ValueError('dimensions must be positive')

    @property
    def eye(self):
        return align(self.width, 4) * self.height

    @property
    def result(self):
        return 4 * self.width * self.height

    @property
    def slot(self):
        return 2 * align(self.eye, 64) + align(self.result, 64)

    @property
    def payload(self):
        return 2 * self.eye + self.result

    def commands(self, reads, writes):
        return self.payload // 4 + reads + writes

    def periods(self, up, down, compute_s):
        if not all(isfinite(x) and x > 0 for x in (up, down, compute_s)):
            raise ValueError('rates and compute time must be finite and positive')
        port_mb_s = 4 * CLOCK / 1e6
        usb = (2 * self.eye / min(up, port_mb_s) + self.result / min(down, port_mb_s)) / 1e6
        return usb + compute_s, max(usb, compute_s)


def extra_slots(fps, stall_ms):
    if not (isfinite(fps) and fps > 0 and isfinite(stall_ms) and stall_ms >= 0):
        raise ValueError('invalid target or stall')
    return ceil(fps * stall_ms / 1000)


def records(profile):
    by_size = {}
    with RECORDS.open(newline='') as data:
        for row in csv.DictReader(data):
            if (row['n'], row['profile']) != ('3', str(profile)):
                continue
            size = int(row['img_w']), int(row['img_h'])
            counts = tuple(int(row[k]) for k in ('cycles', 'reads', 'writes'))
            if by_size.setdefault(size, counts) != counts:
                raise ValueError(f'inconsistent records for {size}')
    if not by_size:
        raise ValueError('no matching N=3 records')
    return sorted(by_size.items())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--up', required=True, type=float, help='PC to board payload MB/s')
    p.add_argument('--down', required=True, type=float, help='board to PC payload MB/s')
    p.add_argument('--fps', default=30.0, type=float)
    p.add_argument('--stall-ms', default=0.0, type=float)
    p.add_argument('--profile', type=int, choices=(0, 1), default=1, help='0 ready, 1 delayed')
    a = p.parse_args()
    try:
        extra = extra_slots(a.fps, a.stall_ms)
        print('size up_B down_B slot_B double_B extra_B payload_MB/s SDRAM_Mwords/s SDRAM_MB/s seq_fps pipe_fps_ceiling')
        for (w, h), (cycles, reads, writes) in records(a.profile):
            f = Frame(w, h)
            seq, pipe = f.periods(a.up, a.down, cycles / CLOCK)
            commands = f.commands(reads, writes)
            # Shared 32-bit port: at most one accepted word per modeled clock.
            pipe = max(pipe, commands / CLOCK)
            words = commands * a.fps / 1e6
            print(f'{w}x{h}', 2*f.eye, f.result, f.slot, 2*f.slot, extra*f.slot,
                  f'{f.payload*a.fps/1e6:.3f} {words:.4f} {4*words:.3f} {1/seq:.4f} {1/pipe:.4f}')
    except ValueError as err:
        p.error(str(err))


if __name__ == '__main__':
    main()
