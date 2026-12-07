# Camera spacing and stereo frame time

Changing the distance between the cameras changes **which disparity matches**, not **how many disparities this accelerator tries**. Changing frame resolution, on the other hand, changes how many rows the hardware must read and how many results it must write. The two experiments below separate those effects.

## Can the cameras be farther apart?

Yes, if the mount allows it. The **baseline** `B` is the physical separation of the cameras' optical centers. After moving a camera, measure the new relative pose, regenerate the stereo rectification maps and update the calibration used to convert disparity to depth. There is no baseline register in this SAD accelerator: it consumes already-rectified grayscale images and returns a disparity and a cost, not metres. Changing a software constant cannot change the viewpoints of images already captured.

For rectified cameras with aligned horizontal principal points, `d = fx × B / Z` (`fx` in pixels, `d` in pixels, and `B` and `Z` in the same length unit). At `fx = 600 px` and `Z = 2 m`, increasing the baseline from 6 cm to 12 cm increases the expected disparity from **18 px to 36 px**. The first fits this configuration's **0–31 px** search; the second does not. An out-of-range match can produce *any* in-range winner, not necessarily 31. A wider baseline helps distinguish distant depths but reduces the common visible area and makes nearby objects harder to match. For an aligned rig, `B ≤ 31 × Z_near / fx` is a first design bound; leave margin for calibration error. Use `fx` at the **processed** resolution. For rectified cameras with different principal points, use the calibration offset too: [Middlebury's convention](https://vision.middlebury.edu/stereo/data/scenes2014/) is `Z = fx × B / (d + doffs)`.

### Same scene, two physical baselines

The [Middlebury 2003 Cones sequence](https://vision.middlebury.edu/stereo/data/scenes2003/) was photographed from nine equally spaced, rectified viewpoints. For the table below we held the left view (`im2`), frame size (320×240 crop), strip count (`N=3`) and both memory schedules fixed. Only the right view changed. The baselines below are in **camera-position intervals**, not inferred centimetres.

| Views | Separation | Median winning disparity | Winners at the 31 px limit | Ready clocks | Delayed clocks |
|---|---:|---:|---:|---:|---:|
| `im2` / `im4` | 2 intervals | 16 px | 31 / 64,170 (0.05%) | 109,934 | 178,612 |
| `im2` / `im6` | 4 intervals | 26 px | 18,745 / 64,170 (29.21%) | 109,934 | 178,612 |

The wider pair uses the upper search limit much more often, but **frame time is identical**: 2.199 ms ready, 3.572 ms delayed. The distributions are from the pixel reference; the RTL matched every output word. These are estimated disparities, not a ground-truth accuracy score or a claim that every pixel should double its winning disparity.

## How long does a standard frame take?

**Three strips were fastest at every tested resolution on both memory profiles, among N=1, 2, 3 and 4.** Each column below is **ready / delayed milliseconds per stereo pair**, from accepted START to group DONE in Verilator at a modeled **50 MHz**. `N=1` is the direct streaming path. Higher counts divide the output rows among N concurrent cores; all still use an 11×11 window, search 32 disparities and share the same 32-bit memory port. “Native” means we used the source file at its supplied size, not that we verified the camera's sensor mode.

| Resolution per eye | Timed inputs | N=1 | N=2 | N=3 | N=4 |
|---|---|---:|---:|---:|---:|
| 320×240 (QVGA) | Motorcycle resized; both cropped Cones baselines | 3.082 / 5.939 | 2.212 / 3.942 | **2.199 / 3.572** | 2.209 / 3.657 |
| 640×480 (VGA) | Motorcycle resized | 12.311 / 23.987 | 9.030 / 15.772 | **9.000 / 14.273** | 9.020 / 14.428 |
| 960×540 (qHD) | FoundationStereo native | 20.714 / 40.547 | 15.318 / 33.728 | **15.309 / 24.333** | 15.355 / 24.550 |
| 1280×720 (720p) | CREStereo native; Motorcycle resized | 36.835 / 72.234 | 27.336 / 48.039 | **27.322 / 43.078** | 27.383 / 43.373 |
| 1920×1080 (1080p) | Motorcycle cropped, no resize | 82.903 / 162.957 | 61.738 / 108.131 | **61.716 / 96.641** | 61.807 / 97.008 |

The fourth core never improved frame time. At 720p, three cores already used **99.06%** of ready-memory clocks for an accepted transfer. A fourth strip still writes the same output but rereads ten boundary rows from each eye. For ready memory alone, two cores are nearly as fast as three at 720p (27.336 vs 27.322 ms). With delays the third core is more useful: 48.039 → 43.078 ms.

**30 pairs/s requires at most 33.33 ms per frame.** Three strips sustain 41.1 simulated pairs/s at qHD with delayed memory, and 36.6 at 720p with ready memory. More strips alone cannot achieve 30 pairs/s at 720p on the delayed profile: even without any overlap reads, a pair needs **1,340,490 transfers**, but at most **1,082,250** command slots are available in the budget. At 1080p the **2,010,530 output writes alone** exceed the 1,666,666-clock budget even with ready memory. These are limits of this port and output format; the measurements exclude capture, rectification, CPU setup, actual SDRAM and board timing closure.

**Correctness and coverage.** Eight stereo pairs × four strip counts × two profiles gave **64 measurements**: 36 new simulations and 28 archived measurements checked against the same image, RTL, testbench, runner and reference hashes and Verilator version. Across them, **37,848,160 output words** matched the full-frame SAD reference, including strip seams. Both Cones baselines had identical clocks at every N. So did the two 720p scenes despite differing at 879,688 of 879,690 valid output words.

[Exact counters and input hashes (CSV)](resolution-counts.csv) · [Memory profiles, strip architecture and verification](strip-comparison.md). Every run checked `(width − 41) × (height − 10)` accepted output words against an independent raw-pixel SAD reference, the untouched borders, and the packed input reads. The test does not check ground-truth depth. In particular, the [Motorcycle calibration](https://vision.middlebury.edu/stereo/data/scenes2014/datasets/Motorcycle-perfect/calib.txt) lists a **193.001 mm** baseline and **270** disparity levels at the original size; a 32-lane matcher is not expected to cover that whole scene's depth range.

## Inputs and reproduction

- **Controlled resolution sweep:** download the Middlebury 2014 Motorcycle-perfect [left](https://vision.middlebury.edu/stereo/data/scenes2014/datasets/Motorcycle-perfect/im0.png) and [right](https://vision.middlebury.edu/stereo/data/scenes2014/datasets/Motorcycle-perfect/im1.png) files to `build/motorcycle-source/`. The [preparation script](../scripts/prepare_resolution_pairs.py) verifies their SHA-256 hashes and their original 2964×2000 size. It takes the same centered crop in each eye: 1440×1080 for 4:3 and 1920×1080 for 16:9. It converts to 8-bit gray and downsamples with Lanczos where required. No image is enlarged. A crop changes field of view; a resize also scales disparity in pixels. Neither changes physical baseline.
- **Native qHD:** NVIDIA [FoundationStereo example files](https://github.com/NVlabs/FoundationStereo/tree/6e8806816b533e4d13ddbb95ffa907b797060a62/assets), `left.png` and `right.png`. Its supplied `K.txt` specifies a 0.063 m baseline. **Native 720p:** Megvii [CREStereo example files](https://github.com/megvii-research/CREStereo/tree/ad3a1613bdedd88b93247e5f002cb7c80799762d/img/test), `left.png` and `right.png`. We ran our SAD RTL, **not** either neural model. No baseline or metric-depth accuracy is assumed for the CREStereo pair.
- **Baseline experiment:** obtain the [nine-view Cones archive](https://vision.middlebury.edu/stereo/data/scenes2003/newdata/cones/cones-ppm-9.zip), SHA-256 `675c5a99d807201887b5738666e18d1cc1e681002eb997ed051cae4681a884d6`. Convert `im2.ppm`, `im4.ppm` and `im6.ppm` to Pillow mode `L`; crop each using `(65, 67, 385, 307)` (right/bottom exclusive). Compare `im2` with each right view separately, using `--n 3`. For the disparity distribution read bits 15 through 19 of valid reference words (11×11 on 8-bit pixels); omit the border sentinel.

From the repository root, with Python, NumPy, Pillow, Verilator 5, Make and a C++ compiler:

```sh
python scripts/prepare_resolution_pairs.py build/motorcycle-source build/motorcycle-sizes
for size in 320x240 640x480 1280x720 1920x1080; do
  python scripts/run_strip_sweep.py --photos build/motorcycle-sizes/$size/im0.png build/motorcycle-sizes/$size/im1.png --n 1 2 3 4 --out-dir build/resolution-runs/$size
done
```

For a native pair or either cropped Cones pair, pass its left/right files to the same runner with `--n 1 2 3 4` and a separate output directory per pair. Both memory profiles run by default. The output directory contains the source and input hashes, simulator version, per-strip-count logs and `strip_counts.csv`. Convert clocks to milliseconds by dividing by 50,000. Source images are linked rather than redistributed.
