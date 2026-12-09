# Native USB DEVICE batch capture (Windows)

For the Cypress CY7C67200 board and 64-disparity live capture, see the [Cypress demo](../../docs/cypress-demo.md). The commands below describe the ISP1362 profile.

This client requires a programmed DE2-115 whose **USB DEVICE** controller enumerates and implements the batch ABI below. The [USB-Blaster/JTAG application](README.md) is a different transport: its mailbox image alone cannot service these requests. Do not rebind the programming cable's driver. Software tests are not board qualification, evidence of timing closure, or a measured frame rate.

## First capture

1. Use Python 3.10+ and install `python -m pip install -r host/windows/requirements.txt` (prefer a virtual environment). This supplies PyUSB and a Windows libusb DLL. The native device's batch interface needs a compatible driver such as WinUSB; pip does not install a kernel driver. Check the **native interface's** hardware IDs and interface number in Device Manager against the firmware descriptors. Select the active configuration, alternate setting zero; the selected interface must have exactly one bulk IN and one bulk OUT endpoint. No endpoint addresses are guessed. Close other programs using it.
2. Prepare this UTF-8 JSON manifest. Numbers below illustrate the schema; **replace them with your rectified projection calibration at 640×480**, not the original distorted camera intrinsics. Pair order in the array is capture order. Paths are relative to the manifest. Each eye is either an 8-bit grayscale PNG (mode L) or a `.raw` file with exactly 307200 row-major bytes, no header, pitch or padding. There is no conversion, resizing, rectification or compression on the wire. The user must verify rectification and left/right assignment; dimensions alone cannot establish alignment.

```json
{
  "rectified": true,
  "calibration": {"focal_px": 700.0, "baseline_m": 0.12, "cx_left_minus_right_px": 0.0},
  "pairs": [{"left": "left/001.raw", "right": "right/001.raw"}]
}
```

3. From PowerShell at the repository root, substitute the descriptor values. There is no default VID/PID, mock mode or JTAG fallback. The [ISP1362 board firmware](../../hardware/de2_native/README.md) uses interface 0 and has no serial descriptor: connect just one matching native device. `--serial` is available for compatible firmware that provides unique serial numbers.

```powershell
$vid = Read-Host 'Native device VID (0x...)'
$pid = Read-Host 'Native device PID (0x...)'
$iface = Read-Host 'Batch interface number'
python host/windows/batch.py pairs.json runs/trial01 --vid $vid --pid $pid --interface $iface --timeout-ms 30000
python -m unittest discover -s host/windows -p test_batch.py -v
```

All 1–100 pairs are decoded/validated in host memory before contacting the device. Allow about 62 MB for raw pairs at the maximum count, plus Python and driver overhead. Each pair is confirmed preloaded before RUN. A transport, integrity, sequence, telemetry, map or output error stops capture. No retries or ACK for an unverified map. After failure, inspect the diagnostic and partial files, reset/reinitialize the native batch firmware/endpoint state as required, and retry with a **new** output directory/session. `--timeout-ms` bounds each message, not the entire capture.

## Result files

- `000.disp.u8`, `001.disp.u8`, …: full 640×480 row-major maps, one unsigned byte per pixel. Codes 0–31 are disparities; 255 means no valid match. Pixels x<41 or y<10 must be 255. Coordinates use the accelerator output raster (window end, not a shifted center pixel).
- `NNN.depth.f32le`: corresponding full raster of IEEE little-endian float32 depths in metres. For disparity `d`, use `q = d - (cx_left - cx_right)`, `Z = focal_px * baseline_m / q`. For aligned centers explicitly set the correction to zero. Invalid code 255 is always **NaN**, even with aligned centers. For a valid code, q=0 gives **+infinity**, q<0 gives NaN. `depth-lut.csv` records all 32 calibrated entries. To read one depth without NumPy: `struct.unpack_from('<f', Path('000.depth.f32le').read_bytes(), 4*(640*y+x))[0]` (import `struct` and `Path`).
- `telemetry.csv`: zero-based frame ID, Nios start and done-observed ticks, device-reported clock Hz, unsigned modulo-2³² delta and derived milliseconds. Valid only for intervals less than one full counter wrap; includes done-observation latency. `host_since_run_ns` uses the PC monotonic performance counter, sampled after receiving the complete CRC-checked response; it is cumulative, not accelerator cycles.
- `manifest.json` snapshots inputs/calibration (relative paths still refer to the **original** manifest location). `complete.json` is written only after final device OK and closing output streams. It records session, count, preload ns (BEGIN through final PAIR OK, excluding local input loading), and run ns (RUN through final OK, including validation, depth conversion, file writes and ACK/USB). No existing output directory is reused. Partial files without a valid completion record are not a successful batch.

## Wire ABI and integration test seam

All integers LE uint32. Header `<6I>`: magic `0x31424153`, version `1`, kind, nonzero host session, index, payload length. Trailer `<I>`: IEEE CRC32 of header and payload (Python `zlib.crc32`). USB packet boundaries are not frame boundaries. The client chunks reads/writes to at most 16 KiB and handles short positive transfers; replies ending on a full packet must allow the host's pending read to complete (use a short/ZLP termination when needed).

| Host command (index) | Payload | Required response |
|---|---|---|
| BEGIN=1 (count) | empty | OK=0x81, same index, empty |
| PAIR=2 (i) | raw left then right, 614400 bytes | OK for i |
| RUN=3 (count) | empty | MAP=0x82 for 0, **no OK** |
| ACK=4 (verified i) | empty | next MAP, or OK for i if final |

MAP payload is `<4I>` (start_tick, done_observed_tick, clock_hz, frame_id) then the 307200 map bytes. Header index and frame_id must match expected order; clock_hz must be positive. ERROR=0xff carries one LE error code and the failing index. All responses must echo the session and pass CRC. These checks verify transport and encoding, not correctness of the stereo algorithm: for board acceptance compare a known rectified input's returned ROI with an independent reference.

To interoperate with a compiled C peer without USB, import `batch` from `host/windows` and call `run(io, pairs, nonzero_session, timeout_ms, save)`. `pairs` contains exact raw concatenated planes. Implement `io.write(data, timeout_ms) -> positive byte count` and `io.read(max_bytes, timeout_ms) -> nonempty bytes` with real deadlines; set `io.packet` to the required read alignment (default 1). `save(index, map_bytes, telemetry_dict)` may verify reference pixels and raise to withhold ACK. The executable always uses `usb_device`; the protocol peer in `test_batch.py` exists only for tests.
