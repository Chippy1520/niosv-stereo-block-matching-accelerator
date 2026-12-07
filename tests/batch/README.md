# SAB1 native integration checks

From the repository root, with Python 3 and native GCC on PATH:

```sh
python tests/batch/test_wire.py -v
python tests/batch/integration.py --full
```

The second command builds `software/batch/batch.c` with `backend.c` in a temporary directory, launches the executable, and runs `host/windows/batch.py::run` against its stdin/stdout. Omit `--full` to exercise only 1 and 5 frames instead of 1, 5 and 100. Do not use Python `-O`. `CC` can select another GCC-compatible compiler. No device, pyusb, elevated permissions, or repository build products required.

`backend.c` replaces only the board adapter: allocated RAM instead of physical SDRAM, synchronous pipes instead of native USB, synthetic CSR and ticks instead of a Nios timer and SAD accelerator. Production C decides where and when to launch, wait, pack, CRC, send, release, or quarantine. The synthetic kernel sets disparity from both input planes and leaves poison words on the border; it emits invalid interior records periodically. `wire.py` computes expected bytes directly from the original planes, not C output. `integration.py` checks every MAP byte and requires the final OK, alternating output addresses, one start per frame, and exactly N−1 next-job completions inside previous-map writes. Slow first-MAP reads and a delayed first ACK stress packing and slot lifetime. Every process has a watchdog. Error cases check the emitted code and re-enter the failed firmware state machine to require the same error with no further transport or launches. `test_wire.py` separately checks the host with fragmented, corrupt and foreign replies, including that it never ACKs those maps.

## Interpretation and protocol review

Two additional tests exercise the native adapter without claiming cable validation. `isp1362_driver_test.c` runs the production C USB driver against a small register/FIFO model. `tb_isp1362_dc.sv` checks the external bus bridge's reset, select, strobe width/spacing, Avalon wait, tri-state release, tick counter and attach. The exact compiler and simulator commands are in the [native batch CI workflow](../../.github/workflows/native-batch.yml).

- This verifies the batch state machine and host stream API, not `native_service.c`, USB endpoint behavior, board addresses, measured throughput, bitstream timing, actual SAD pixels, or capture-to-disk durability.
- A fresh nonzero BEGIN is valid at boot or after final ACK. A second host/session cannot discard an active upload or an unacknowledged result. `software/batch/test_engine.py --full` checks this against the same production engine.
- A framing/order error can be detected at the header, before a sender has finished writing a long PAIR. A half-duplex host may encounter a blocked write/timeout rather than receive the ERROR. Do not require delivery of ERROR as evidence of quarantine; coordinated reset remains necessary. The negative header test deliberately sends only the header.
- Wrapped device intervals are checked against a synthetic u32 counter crossing wrap; these are completion *observations*, not cycle-accurate DONE timestamps. Blocking transport can make the observation late.
