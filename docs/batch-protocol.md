# Preloaded stereo batch: host/firmware contract (SAB1)

This protocol is for the board's **native USB DEVICE** connector. It is not the older System Console/JTAG mailbox. The host sends uncompressed grayscale pixels, not PNG or JPEG file bytes. One exclusive host runs one batch per session. The accelerator always computes on the board; no disparity map is preloaded.

## Wire format

Both bulk directions are byte streams. A USB transaction or packet boundary does **not** delimit a message. Six unsigned little-endian 32-bit words form the header, in this order: `magic = 0x31424153` (ASCII `SAB1`), `version = 1`, `kind`, `session` (nonzero), `index`, `payload_bytes`. Then come exactly `payload_bytes` bytes, then a four-byte little-endian IEEE CRC-32 (`zlib.crc32(header + payload)`, no CRC bytes in the calculation). Even commands without a payload have a CRC. Never allocate a buffer using an unvalidated length. Indexes are zero-based except when explicitly carrying the pair count. Directions and valid message lengths are fixed:

| Kind | Direction | Index | Payload | When |
|---|---|---:|---|---|
| `1 BEGIN` | PC → board | count (1–100) | none | Start a fresh preload |
| `2 PAIR` | PC → board | pair ID | 614,400 B | Left plane, then right; row-major 640×480, one byte per pixel, no gaps |
| `3 RUN` | PC → board | count | none | Only once all requested pairs are committed |
| `4 ACK` | PC → board | map ID | none | Verified, accepted map; not permission to overwrite any other map |
| `0x81 OK` | board → PC | same index | none | Reply to BEGIN, each PAIR, and the **final** ACK, not every ACK |
| `0x82 MAP` | board → PC | map ID | 307,216 B | Four telemetry words, then **307,200** disparity bytes |
| `0xff ERROR` | board → PC | offending index | 4 B | Firmware error code, no usable result |

MAP telemetry: `start_tick`, `done_observed_tick`, `clock_hz`, `frame_id` (all LE32). The embedded ID must match the header. `(done_observed_tick - start_tick) mod 2^32` is the observed interval in device ticks; an interval of a whole counter wrap or longer is ambiguous. An observation made after a blocking transfer is not a hardware timestamp for the DONE edge. Use a host monotonic clock for preload and end-to-end times. Host and device times have different origins.

## Ordering, ownership and errors

**Division of responsibility:** BEGIN declares the actual count at runtime. Nios V bounds it against its reserved input library and tracks preload count, job ID, slot ownership and acknowledgements. The SAD hardware has no batch register or 100-frame loop: one CSR START means one stereo pair, regardless of the benchmark size. Changing the number of pairs within the firmware's admitted range requires neither resynthesis nor new firmware.

For three pairs the wire order is `BEGIN(3)/OK`, `PAIR(0)/OK`, `PAIR(1)/OK`, `PAIR(2)/OK`, `RUN(3)/MAP(0)`, `ACK(0)/MAP(1)`, `ACK(1)/MAP(2)`, `ACK(2)/OK`. No further inputs cross the wire after RUN. While sending a finished result, the board may have exactly the **next** pair executing in a different output slot. A delayed host stalls slot reuse; it must never silently drop a result. The first result fills the pipeline and the final result drains it. Checksums validate transport, not stereo correctness: compare sample maps with the pixel reference in [the results guide](batch-results.md).

The [Cypress lab profile](cypress-demo.md) and the default ISP1362 profile share SAB1 framing. The Cypress image uses 64 candidates, masks columns before x=73, and returns 0?63 for valid pixels. The ISP1362 image uses the 32-candidate geometry below.

Store disparity as a raw byte. At interior pixels (`x >= 41 && y >= 10`), extract bits `[19:15]` only from valid internal records; use `255` for invalid. Set the entire unwritten border to `255` regardless of old SDRAM contents. Valid range `0..31` includes zero. Depth is a *host-side* calibrated lookup in physical units; it does not add a second plane to the USB payload.

Nios polls for the next job's DONE after each 512-byte disparity chunk of the prior MAP while a job is outstanding. It remembers the first observation, so waiting for the host to save depth and send ACK normally does not inflate compute time if the job has already finished. A long blocking write or completion after the last poll can still make DONE appear late; these are not hardware-latched timestamps.

After a CRC, framing, session, index, timeout, or disconnect error, do not treat the current map as valid, guess a byte-stream resynchronization, or reuse a still-owned slot. Stop the transfer, establish a fresh coordinated transport/board epoch (including in-flight accelerator accesses), then preload again. There is no automatic mid-frame resume in V1.
