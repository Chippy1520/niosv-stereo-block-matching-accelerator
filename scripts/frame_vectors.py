"""Generate packed stereo frames and a full-frame, trailing-window SAD oracle."""
import argparse
from pathlib import Path

import numpy as np

SENTINEL = 0xDEADBEEF
VALID = 1 << 31
PATTERNS = ('shifted', 'noise', 'tie')


def photographs(paths):
    from PIL import Image
    images = []
    for path in paths:
        with Image.open(path) as image:
            images.append(np.array(image.convert('L')))
    left, right = images
    if left.shape != right.shape:
        raise ValueError('Stereo photographs must have identical dimensions; no resizing is applied.')
    return left, right


def frames(w, h, lanes, pattern, seed):
    rng = np.random.default_rng(seed % (1 << 128) if seed < 0 else seed)
    left, right = rng.integers(256, size=(2, h, w), dtype=np.uint8)
    if pattern == 'shifted':
        # Copy the overlapping random texture; exposed right edge stays random.
        d = min(lanes // 2, w - 1)
        right[:, :w-d] = left[:, d:]
    elif pattern == 'tie':
        left.fill(117)
        right.fill(39)
    return left, right


def sad_bits(k):
    return 8 + (k*k - 1).bit_length()


def expected(left, right, k, lanes):
    h, w = left.shape
    x0, y0 = k + lanes - 2, k - 1
    result = np.full((h, w), SENTINEL, dtype=np.uint32)
    if x0 >= w or y0 >= h:
        return result
    interior = result[y0:, x0:]
    best = np.full(interior.shape, np.iinfo(np.int64).max, dtype=np.int64)
    for d in range(lanes):
        # Each difference column starts at left x=lanes-1, for every d.
        diff = np.subtract(left[:, lanes-1:], right[:, lanes-1-d:w-d], dtype=np.int64)
        np.abs(diff, out=diff)
        sat = np.zeros((h+1, diff.shape[1]+1), dtype=np.int64)
        sums = sat[1:, 1:]
        np.cumsum(diff, axis=0, out=sums)
        np.cumsum(sums, axis=1, out=sums)
        cost = sat[k:, k:] - sat[:-k, k:] - sat[k:, :-k] + sat[:-k, :-k]
        better = cost < best  # Equal costs retain the earlier, smaller d.
        best[better] = cost[better]
        interior[better] = VALID | (d << sad_bits(k)) | best[better]
    return result


def self_check():
    for w, h, k, lanes in [(9, 6, 3, 4), (1, 1, 1, 1), (5, 3, 3, 3),
                           (3, 6, 3, 4), (9, 2, 3, 4)]:
        for pattern in PATTERNS:
            left, right = frames(w, h, lanes, pattern, 12345)
            actual = expected(left, right, k, lanes)
            for y, x in np.ndindex(h, w):
                word = SENTINEL
                if y-k+1 >= 0 and x-k+1 >= lanes-1:
                    cost, d = min((sum(abs(int(left[y-dy, x-dx]) -
                                           int(right[y-dy, x-dx-i]))
                                       for dy in range(k) for dx in range(k)), i)
                                  for i in range(lanes))
                    word = VALID | (d << sad_bits(k)) | cost
                if word != actual[y, x]:
                    raise AssertionError((w, h, k, lanes, pattern, x, y, word, actual[y, x]))


def packed(image, padding):
    extra = -image.shape[1] % 4
    return np.pad(image, ((0, 0), (0, extra)), constant_values=padding).view('<u4')


def write_hex(path, words):
    with path.open('w', encoding='utf-8', newline='\n') as f:
        for row in words:
            f.writelines(f'{word:08x}\n' for word in row)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('width', 'height', 'k', 'lanes', 'seed'):
        p.add_argument('--' + name, type=int, required=True)
    p.add_argument('--pattern', choices=PATTERNS, required=True)
    p.add_argument('--out-dir', type=Path, required=True)
    a = p.parse_args()
    w, h, k, lanes = a.width, a.height, a.k, a.lanes
    if min(w, h, k, lanes) < 1:
        p.error('width, height, k and lanes must be positive')
    if sad_bits(k) + max(1, (lanes-1).bit_length()) > 31:
        p.error('cost and disparity must fit below the result valid bit')
    self_check()
    left, right = frames(w, h, lanes, a.pattern, a.seed)
    result = expected(left, right, k, lanes)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    write_hex(a.out_dir / 'left.hex', packed(left, 0))
    write_hex(a.out_dir / 'right.hex', packed(right, 0xa5))
    write_hex(a.out_dir / 'expected.hex', result)
    x, y = k + lanes - 2, k - 1
    count = max(0, w-x) * max(0, h-y)
    ends = (f'first=({x},{y}):{result[y,x]:08x} last=({w-1},{h-1}):{result[-1,-1]:08x}'
            if count else 'first=none last=none')
    print(f'{a.pattern} seed={a.seed} {w}x{h} K={k} lanes={lanes} interior={count} {ends}')


if __name__ == '__main__':
    main()
