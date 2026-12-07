"""Make standard-sized test inputs from the rectified Middlebury Motorcycle pair.

Download im0.png and im1.png from the Motorcycle-perfect directory linked in
../docs/resolution-timing.md. This changes image geometry, not camera baseline.
"""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, __version__ as pillow_version

SOURCE = 'https://vision.middlebury.edu/stereo/data/scenes2014/datasets/Motorcycle-perfect/'
HASHES = ('caed0f8d075dd962c3720b134c6684f3b8e0cbd621c608c626093c6427b08edf',
          '3202c23bdab212b31f4f6505607f0d539a8bdf59fc20ea85cc2b5a43012ac3c0')
SIZES = ((320, 240), (640, 480), (1280, 720), (1920, 1080))


def prepare(source, out):
    receipts = []
    for eye, expected in enumerate(HASHES):
        name = f'im{eye}.png'
        p = source / name
        if hashlib.sha256(p.read_bytes()).hexdigest() != expected:
            raise ValueError(f'{p}: not the expected original {SOURCE}{name}')
        with Image.open(p) as original:
            if original.size != (2964, 2000):
                raise ValueError(f'{p}: unexpected source dimensions {original.size}')
            gray = original.convert('L')
            for w, h in SIZES:
                # Match each family's field of view. Crop identically in both eyes;
                # never stretch one axis or pretend that resizing moves a camera.
                cw, ch = (1440, 1080) if w*3 == h*4 else (1920, 1080)
                x, y = (gray.width-cw)//2, (gray.height-ch)//2
                box = (x, y, x+cw, y+ch)
                image = gray.crop(box)
                if image.size != (w, h):
                    image = image.resize((w, h), Image.Resampling.LANCZOS)
                dst = out / f'{w}x{h}' / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                image.save(dst)
                receipts.append(dict(source=SOURCE+name, source_sha256=expected,
                                     crop=box, width=w, height=h, eye=eye,
                                     gray8_sha256=hashlib.sha256(image.tobytes()).hexdigest()))
    (out/'inputs.json').write_text(json.dumps(dict(pillow=pillow_version, images=receipts), indent=2)+'\n')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source_dir', type=Path)
    p.add_argument('out_dir', type=Path)
    a = p.parse_args()
    prepare(a.source_dir, a.out_dir)
