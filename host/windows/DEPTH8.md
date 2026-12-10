# Cypress hardware depth capture

Use the native USB DEVICE interface (bulk OUT 0x02, IN 0x81), not the USB-Blaster. Install the [batch client's dependencies and driver](BATCH.md). Firmware must support SAD2 INFO, SET_DEPTH8 and depth MAP. The ordinary batch client remains a separate raw disparity workflow.

From the accelerator root:

```sh
python host/windows/depth8.py pairs.json runs/depth01 --metres-per-code 0.10
python -m unittest discover -s host/windows -p test_depth8.py -v
```

Use the [batch manifest format](BATCH.md) with **required integer `width` and `height`** matching the rectified planes. Use measured `focal_px`, `baseline_m`, and signed `cx_left_minus_right_px` for this resolution after crop/resize. Raw planes must be exactly width × height bytes; PNGs must already be grayscale L. This client does not rectify inputs or estimate calibration. Optional `window`, `lanes`, `cores` and `max_pairs` assert the expected live profile.

For `q = disparity - cx_left_minus_right_px`, nonpositive q yields invalid code 255. Otherwise round `focal_px * baseline_m / (q * metres_per_code)` to nearest with ties up, then clip to 254. Zero is a valid finite code. Code 254 cannot distinguish a rounded in-range sample from a clipped one. Hardware returns these codes directly. The client checks the invalid top and left margins, writes binary P5 without contrast stretching, reads the file back, then acknowledges the frame.

`metadata.json` records the live profile, ordered inputs, LUT (index = disparity), decimal scale and calibration. Multiply a nonsaturated valid byte by the scale for approximate metres; mask 255 rather than interpreting it as a distance. A fresh output directory is required. `complete.json` contains the per-frame telemetry and is written only after final OK; partial runs are not successful batches. On error, inspect/reset the device and start a new session rather than retrying in place.
