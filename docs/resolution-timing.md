# Camera spacing and stereo frame time

Changing the distance between the cameras changes **which disparity matches**, not **how many disparities this accelerator tries**. Changing frame resolution, on the other hand, changes how many rows the hardware must read and how many results it must write. The two experiments below separate those effects.

## Can the cameras be farther apart?

Yes, if the mount allows it. The **baseline** `B` is the physical separation of the cameras' optical centers. After moving a camera, measure the new relative pose, regenerate the stereo rectification maps and update the calibration used to convert disparity to depth. There is no baseline register in this SAD accelerator: it consumes already-rectified grayscale images and returns a disparity and a cost, not metres. Changing a software constant cannot change the viewpoints of images already captured.

For rectified cameras with aligned horizontal principal points, `d = fx × B / Z` (`fx` in pixels, `d` in pixels, and `B` and `Z` in the same length unit). At `fx = 600 px` and `Z = 2 m`, increasing the baseline from 6 cm to 12 cm increases the expected disparity from **18 px to 36 px**. The first fits this configuration's **0–31 px** search; the second does not. An out-of-range match can produce *any* in-range winner, not necessarily 31. A wider baseline helps distinguish distant depths but reduces the common visible area and makes nearby objects harder to match. For an aligned rig, `B ≤ 31 × Z_near / fx` is a first design bound; leave margin for calibration error. Use `fx` at the **processed** resolution. For rectified cameras with different principal points, use the calibration offset too: [Middlebury's convention](https://vision.middlebury.edu/stereo/data/scenes2014/) is `Z = fx × B / (d + doffs)`.

### Same scene, two physical baselines

The [Middlebury 2003 Cones sequence](https://vision.middlebury.edu/stereo/data/scenes2003/) was photographed from nine equally spaced, rectified viewpoints. We held the left view (`im2`), frame size (320×240 crop), three-core RTL and both memory schedules fixed. Only the right view changed. The baselines below are in **camera-position intervals**, not inferred centimetres.

| Views | Separation | Median winning disparity | Winners at the 31 px limit | Ready clocks | Delayed clocks |
|---|---:|---:|---:|---:|---:|
| `im2` / `im4` | 2 intervals | 16 px | 31 / 64,170 (0.05%) | 109,934 | 178,612 |
| `im2` / `im6` | 4 intervals | 26 px | 18,745 / 64,170 (29.21%) | 109,934 | 178,612 |

The wider pair uses the upper search limit much more often, but **frame time is identical**: 2.199 ms ready, 3.572 ms delayed. The distributions are from the pixel reference; the RTL matched every output word. These are estimated disparities, not a ground-truth accuracy score or a claim that every pixel should double its winning disparity.

## How long does a standard frame take?

All entries are **milliseconds per stereo pair**, from the accepted START to group DONE, in Verilator at a modeled **50 MHz**. The 11×11 window, 32 disparities, single 32-bit memory port and memory schedules are unchanged. “Native file” means no resampling or cropping by this experiment; it does not assert a camera's sensor mode. One core is the direct streaming bypass; three cores divide the output into horizontal bands.

| Resolution per eye | Timed input | 1 core: ready / delayed | 3 cores: ready / delayed |
|---|---|---:|---:|
| 320×240 (QVGA) | Motorcycle, crop + resize | 3.082 / 5.939 | 2.199 / 3.572 |
| 640×480 (VGA) | Motorcycle, crop + resize | 12.311 / 23.987 | 9.000 / 14.273 |
| 960×540 (qHD) | FoundationStereo example, native file | 20.714 / 40.547 | 15.309 / 24.333 |
| 1280×720 (720p) | CREStereo example, native file; Motorcycle, crop + resize | 36.835 / 72.234 | 27.322 / 43.078 |
| 1920×1080 (1080p) | Motorcycle, crop only | 82.903 / 162.957 | 61.716 / 96.641 |

The two unrelated 720p scenes differed in **879,688 of 879,690 valid output words** but had **identical frame clocks**: three cores took 1,366,094 ready or 2,153,881 delayed. At a 30-pair/s target (33.33 ms), three-core **720p meets the accelerator budget only with ready memory**. Three-core 1080p misses it under both profiles. Capture, rectification, CPU setup, display, actual SDRAM traffic and FPGA timing closure are outside these measurements.

[Exact counters and input hashes (CSV)](resolution-counts.csv) · [Memory profiles, strip architecture and verification](strip-comparison.md). Every run checked `(width − 41) × (height − 10)` accepted output words against an independent raw-pixel SAD reference, the untouched borders, and the packed input reads. The test does not check ground-truth depth. In particular, the [Motorcycle calibration](https://vision.middlebury.edu/stereo/data/scenes2014/datasets/Motorcycle-perfect/calib.txt) lists a **193.001 mm** baseline and **270** disparity levels at the original size; a 32-lane matcher is not expected to cover that whole scene's depth range.

## Inputs and reproduction

- **Controlled resolution sweep:** download the Middlebury 2014 Motorcycle-perfect [left](https://vision.middlebury.edu/stereo/data/scenes2014/datasets/Motorcycle-perfect/im0.png) and [right](https://vision.middlebury.edu/stereo/data/scenes2014/datasets/Motorcycle-perfect/im1.png) files to `build/motorcycle-source/`. The [preparation script](../scripts/prepare_resolution_pairs.py) verifies their SHA-256 hashes and their original 2964×2000 size. It takes the same centered crop in each eye: 1440×1080 for 4:3 and 1920×1080 for 16:9. It converts to 8-bit gray and downsamples with Lanczos where required. No image is enlarged. A crop changes field of view; a resize also scales disparity in pixels. Neither changes physical baseline.
- **Native qHD:** NVIDIA [FoundationStereo example files](https://github.com/NVlabs/FoundationStereo/tree/6e8806816b533e4d13ddbb95ffa907b797060a62/assets), `left.png` and `right.png`. Its supplied `K.txt` specifies a 0.063 m baseline. **Native 720p:** Megvii [CREStereo example files](https://github.com/megvii-research/CREStereo/tree/ad3a1613bdedd88b93247e5f002cb7c80799762d/img/test), `left.png` and `right.png`. We ran our SAD RTL, **not** either neural model. No baseline or metric-depth accuracy is assumed for the CREStereo pair.
- **Baseline experiment:** obtain the [nine-view Cones archive](https://vision.middlebury.edu/stereo/data/scenes2003/newdata/cones/cones-ppm-9.zip), SHA-256 `675c5a99d807201887b5738666e18d1cc1e681002eb997ed051cae4681a884d6`. Convert `im2.ppm`, `im4.ppm` and `im6.ppm` to Pillow mode `L`; crop each using `(65, 67, 385, 307)` (right/bottom exclusive). Compare `im2` with each right view separately, using `--n 3`. For the disparity distribution read bits 15 through 19 of valid reference words (11×11 on 8-bit pixels); omit the border sentinel.

From the repository root, with Python, NumPy, Pillow, Verilator 5, Make and a C++ compiler:

```sh
python scripts/prepare_resolution_pairs.py build/motorcycle-source build/motorcycle-sizes
for size in 320x240 640x480 1280x720 1920x1080; do
  python scripts/run_strip_sweep.py --photos build/motorcycle-sizes/$size/im0.png build/motorcycle-sizes/$size/im1.png --n 1 3 --out-dir build/resolution-runs/$size
done
```

For a native pair, pass its original left/right paths directly to the same runner. Both profiles run by default. The output directory contains the source and input hashes, simulator version, per-core logs and `strip_counts.csv`. Convert clocks to milliseconds by dividing by 50,000. Source images are linked rather than redistributed.
