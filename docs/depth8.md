# SAD2: the FPGA returns an 8-bit depth image

The [burst controller](../rtl/stereo_sad_burst.sv) has a programmable byte table between the minimum comparator and the output packer. It does not change which engine wins. Raw disparity is still the reset/default mode. For a connected DE2-115, use the [Cypress system build and firmware on `sad0.2`](https://github.com/LGsekara1/HW_Accelerator/tree/sad0.2); an older SAD1 image or original SAD2 firmware cannot do this capture.

```text
Left columns                 Right columns
      ↘                        ↙
       SAD 0   SAD 1   …   SAD N−1
            ↘    ↓    ↙
          minimum comparator
                  │ winning disparity d
                  ▼
            depth_lut[d]  ◀── Nios writes N entries once per batch
                  │ one byte
                  ▼
        pack four bytes per 32-bit word
                  ▼
         SDRAM → Nios → USB DEVICE
                  ▼
          Windows: 8-bit PGM image
```

## What a pixel means

Use the focal length and principal points of the **rectified images at the capture resolution**, not the original sensor intrinsics. The [host function and capture client](../host/windows/depth8.py) calculate the table before sending the image pairs. For each candidate `d`, let `q = d − (cx_left − cx_right)`. If `q > 0`, the depth is `Z = focal_px × baseline_m / q` metres. For scale `s` metres per code, store `min(254, floor(Z/s + 0.5))`. `q ≤ 0` maps to **255** (no finite positive depth); an invalid border also produces 255, without indexing the table. Disparity zero is not itself a sentinel: a negative principal-point offset can make it valid.

| Stored byte | Interpretation |
|---|---|
| 0–253 | Estimate `byte × s` metres; rounded to the nearest step. |
| 254 | Top bin, including saturated far depths; not a unique physical distance. |
| 255 | Invalid. Mask this value before displaying or measuring depth. |

For example, **only** for `f=700 px`, `B=0.12 m`, equal principal points and `s=0.10 m`, disparity 7 gives 12 m → byte **120**, while disparity 14 gives 6 m → **60**. The larger valid codes are *farther*, not nearer. With this scale the largest represented distance is 25.4 m. A finer step improves quantization but reduces range; it cannot recover precision lost to integer disparity. Each USB image payload is `width × height` bytes, plus protocol framing and timestamps. This is the **same transfer size as raw SAD2 disparity**, not a fourfold USB reduction.

## Hardware and wire contract

- Use word-aligned 32-bit MMIO. Read offset `0x18` (word 6) for `0x44385531` (`D8U1`). While idle write `0` there to disable and invalidate the table. At `0x1c` (word 7), write `(d << 8) | depth_byte` for every candidate; read back status, bit 1 = all entries written. Write `1` at `0x18` to enable; check word 7 bit 0 = enabled. Entries persist across frames, **not reset**. Never change modes mid-frame.
- In a depth batch the host requests INFO, then BEGIN, then SET_DEPTH8 (`0x06`, index 0, exactly one byte per disparity) before the first PAIR. The board acknowledges only after programming. RUN/ACK return `0x84` depth maps, not `0x82` disparity maps. Each retains the same frame ID, timestamps and CRC as raw mode. There is no per-pixel host or Nios division.
- For input files, required `width` and `height`, and the capture command, see [Windows depth capture](../host/windows/DEPTH8.md). Keep the PGM image with its `metadata.json` scale. A valid transfer is not a camera calibration or a physical accuracy test.
