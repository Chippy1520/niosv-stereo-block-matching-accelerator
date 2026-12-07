"""Compare a returned 640x480 byte disparity map with the CPU SAD reference.

This checks image content, independently of USB framing, CRC and frame IDs.
It accepts a raw .bin/.raw/.gray8 plane or a losslessly saved mode-L image.
"""
import argparse
import hashlib
from pathlib import Path
import runpy

import numpy as np
from PIL import Image

expected = runpy.run_path(str(Path(__file__).resolve().with_name('frame_vectors.py')))['expected']

W, H, K, D = 640, 480, 11, 32


def plane(path):
    if path.suffix.lower() in ('.bin', '.raw', '.gray8', '.u8'):
        data = path.read_bytes()
        if len(data) != W * H:
            raise ValueError(f'{path}: expected {W*H} raw bytes, got {len(data)}')
        return np.frombuffer(data, dtype=np.uint8).reshape(H, W)
    with Image.open(path) as im:
        if im.mode != 'L' or im.size != (W, H):
            raise ValueError(f'{path}: expected 640x480 mode L, got {im.size} {im.mode}')
        return np.array(im)


def check(left, right, returned):
    words = expected(left, right, K, D)
    ref = np.full((H, W), 255, dtype=np.uint8)
    y0, x0 = K - 1, K + D - 2
    # Only the geometrically eligible window is written by the accelerator.
    ref[y0:, x0:] = (words[y0:, x0:] >> 15) & 31
    bad = np.flatnonzero(ref.ravel() != returned.ravel())
    if bad.size:
        y, x = divmod(int(bad[0]), W)
        raise ValueError(f'{bad.size} wrong pixels; first at ({x},{y}): got {returned[y,x]}, expected {ref[y,x]}')
    return hashlib.sha256(returned.tobytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('left', 'right', 'returned'):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    try:
        digest = check(*(plane(path) for path in (a.left, a.right, a.returned)))
    except (OSError, ValueError) as e:
        p.exit(1, f'FAIL: {e}\n')
    print(f'PASS all {W*H} disparity bytes including border; sha256={digest}')


if __name__ == '__main__':
    main()
