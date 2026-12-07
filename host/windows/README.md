# Windows stereo host — USB-Blaster JTAG to Avalon-MM

This page covers the legacy programming-cable client. The native USB DEVICE batch has a [different wire protocol](../../docs/batch-protocol.md); do not run this GUI against it.

From the repository root in PowerShell, use Python 3.10+ with Tk and the locally installed Quartus System Console. No COM port, serial driver, programmer, or network server is used by this client.

```powershell
python -m pip install -r host/windows/requirements.txt
python host/windows/stereo.py list
python host/windows/stereo.py status
python host/windows/gui.py
python host/windows/stereo.py run --left left.png --right right.png --output new-disparity.png --timeout 180
```

`status` is the default and never writes. If several masters appear, supply `--master 'exact path from list'` (or paste it into the GUI). Use `--console 'C:\...\system-console.exe'` or `SYSTEM_CONSOLE` for a nonstandard install. The GUI runs the same host operation in a worker and shows progress, mailbox fields, transfer times and a wall stopwatch. Input must be a rectified 640×480 pair of 8-bit grayscale images (Pillow mode L), with no implicit resize, rectification, or color conversion. Choose a **new** PNG. The output is raw disparity in pixels, range 0–31, not stretched for display: its origin corresponds to full-frame (41,10). Ignore the entire unwritten border, require bit 31 on valid records, and take bits 19:15 above the 15-bit SAD.

## Transaction / recovery

Use only with the matching [firmware and reset procedure](../../software/usb/README.md). Establish a known boot epoch before running. V1 has no boot ID, heartbeat or firmware hash: even a perfectly formed retained mailbox cannot prove the CPU is alive or identify a same-ABI build. The client does not reset hardware or clear a stale mailbox. Use one cooperating host only (no other Tcl writers, programmers or resets mid-run). A local Windows writer lock and one exclusive master claim cover each run.

The client checks the v1 descriptor, fixed firmware geometry (K=11, 32 lanes, three strips), fixed SDRAM base, two slots and independently calculated stride. It accepts only fault-free IDLE/DONE with request=ack=completed before allocating the opposite slot. Inputs are packed little-endian with per-row word padding. It rechecks the mailbox before uploading and before publishing slot then sequence (skip zero). Matching DONE, ACK and completion are required **before** downloading; a final mailbox check precedes publishing the output. On timeout, disconnection, or firmware error no retry or cleanup writes are attempted. Inspect status read-only. If ownership or boot epoch is uncertain, follow coordinated reset/recovery before reusing either slot.

The installed 22.1 build 915 `help` (see [help.tcl](help.tcl)) specifies `master_write_from_file path filename byteAddress` and `master_read_to_file path filename byteAddress byteCount`. These are synchronous bulk bridge commands, not CPU copies or a new DMA engine. The host uses temporary binary chunks (default 64 KiB, `--chunk` accepts 4-byte multiples through 1 MiB), validates file lengths and reads one output plane. `--timeout` bounds the entire System Console process including startup; separately reported upload/download times include temporary-file I/O, not just bus time. No hardware throughput has been measured here.

## Reproduce offline verification

```powershell
python host/windows/stereo.py --self-test
python host/windows/stereo.py --self-test --console 'C:\intelFPGA_lite\22.1std\quartus\sopc_builder\bin\system-console.exe'
python -m unittest discover -s host/windows -v
```

Both self-test paths replace **all hardware service operations** with [mock.tcl](mock.tcl); ordinary list/status/run never fall back to a mock. A deterministic 47×14 odd-width pair shifted by five pixels tests row padding, aligned slot offsets, chunk boundaries, packed words and sequence transitions. The Tcl reference computes full 11×11 SAD over 32 disparities from the uploaded bytes, independently of the expected shift. On Windows, both Tcl runtimes produced the 6×4 raw ROI with every disparity 5, SHA-256 `ba43b0bd99c45b724c8643ee77ab128bbddd05b5e82c4901fbcfd25ee0b46330`. The suite injects pending/busy requests, bad ABI/stride, multiple/missing masters, wrong completion, stalled completion, short reads and bad input. Installed System Console separately returned no Avalon master on a real read-only probe. This verifies host behavior offline, **not** board operation or cable throughput.
