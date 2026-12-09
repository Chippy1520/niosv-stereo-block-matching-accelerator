"""Capture the 100-pair release at 64 disparities and update the local PDF."""

import argparse
import csv
from datetime import datetime
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from uuid import uuid4
import xml.etree.ElementTree as ET

import numpy as np

from frame_vectors import expected, photographs, sad_bits
from interiors_pdf import render_pdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host/windows"))
import stereo

WIDTH, HEIGHT, WINDOW, LANES = 640, 480, 11, 64
FRAME_COUNT = 100
FIELDS = ("frame", "sequence", "slot", "upload_ms", "download_ms", "transaction_ms", "sha256")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_sof(location):
    properties = dict(line.split("=", 1) for line in location.read_text().splitlines() if line)
    if "sof" not in properties:
        raise ValueError("The board build did not produce a SOF")
    module = ET.parse(properties["sopcinfo"]).getroot().find("module[@name='sad']")
    if module is None:
        raise ValueError("The board build has no SAD module")
    profile = tuple(module.findtext(f"parameter[@name='{name}']/value")
                    for name in ("IMG_W", "IMG_H", "K", "LANES", "N"))
    if profile != tuple(str(value) for value in (WIDTH, HEIGHT, WINDOW, LANES, 1)):
        raise ValueError("The board build must use the 640×480, one-strip, 64-disparity profile")
    sof = Path(properties["sof"])
    recorded = (sof.parent.parent / "bitstream.sha256").read_text().split()[0]
    if sha256(sof) != recorded.lower():
        raise ValueError("SOF hash differs from the build receipt")
    summary = sof.with_suffix(".sta.summary").read_text()
    slacks = [float(n) for n in re.findall(r"(?m)^Slack\s*:\s*([-+]?\d+\.\d+)", summary)]
    if not slacks or min(slacks) < 0:
        raise ValueError("Quartus timing summary is missing or reports negative slack")
    return sof, recorded.lower()


def program(sof):
    quartus = Path(os.environ.get("QUARTUS_ROOTDIR", "C:/intelFPGA_lite/22.1std/quartus"))
    tools = quartus / "bin64"
    chain = subprocess.check_output([tools / "jtagconfig.exe"], text=True)
    cables = re.findall(r"(?m)^\d+\) (USB-Blaster \[[^\n]+\])\s*$", chain)
    devices = re.findall(r"(?m)^\s+([\dA-Fa-f]{8})\s+", chain)
    if len(cables) != 1 or devices != ["020F70DD"]:
        raise RuntimeError("Expected one USB-Blaster cable and one DE2-115 FPGA on the JTAG chain")
    subprocess.run(
        [tools / "quartus_pgm.exe", "-c", cables[0], "-m", "jtag", "-o", f"p;{sof}@1"],
        check=True,
    )


def capture(args, run, pairs, sof):
    work = run / "work"
    work.mkdir()
    maps = run / "maps"
    maps.mkdir()
    for index, (left, right) in enumerate(pairs):
        frame = work / f"{index:03}"
        frame.mkdir()
        for eye, source in (("left", left), ("right", right)):
            stereo.pack(source, frame / f"{eye}.bin", (WIDTH, HEIGHT))

    env = dict(os.environ, SAD_MODE="batch", SAD_BATCH_COUNT=str(len(pairs)),
               SAD_MASTER="", SAD_DIR=str(work), SAD_W=str(WIDTH), SAD_H=str(HEIGHT),
               SAD_EXPECT_W=str(WIDTH), SAD_EXPECT_H=str(HEIGHT), SAD_EXPECT_LANES=str(LANES),
               SAD_CHUNK="65536", SAD_TIMEOUT="120")
    bridge = ROOT / "host/windows/bridge.tcl"
    command = [stereo.console_path(args.console), "-cli", f"--script={bridge}"]
    x0, y0 = stereo.crop_origin(LANES)
    bits = sad_bits(WINDOW)
    rows = []
    row = {}

    with (
        (run / "jtag.log").open("w", encoding="utf-8", buffering=1) as transcript,
        (run / "frames.csv").open("w", newline="", encoding="utf-8", buffering=1) as metrics,
    ):
        writer = csv.DictWriter(metrics, FIELDS)
        writer.writeheader()

        def log(message):
            transcript.write(message + "\n")
            kind, *values = message.split()
            if kind == "frame-start":
                row.clear()
            elif kind in {"upload_ms", "download_ms"}:
                row[kind] = int(values[0])
            elif kind == "verified":
                row.update((k, int(v)) for k, v in (value.split("=") for value in values))
                row["sequence"] = row.pop("seq")
            elif kind == "frame-finished":
                index, duration = map(int, values)
                if index != len(rows) or row["sequence"] != index + 1 or row["slot"] != (index + 1) % 2:
                    raise RuntimeError(f"Unexpected capture sequence at pair {index:03}")
                frame = work / f"{index:03}"
                roi = np.asarray(stereo.decode(frame / "result.bin", WIDTH, HEIGHT, LANES))
                reference = expected(*photographs(pairs[index]), WINDOW, LANES)
                wanted = (reference[y0:, x0:] >> bits) & (LANES - 1)
                mismatch = np.argwhere(roi != wanted)
                if mismatch.size:
                    y, x = mismatch[0]
                    raise RuntimeError(f"Pair {index:03} differs at ({x+x0}, {y+y0}): "
                                       f"FPGA {roi[y,x]}, CPU {wanted[y,x]}")

                full = np.full((HEIGHT, WIDTH), 255, np.uint8)
                full[y0:, x0:] = roi
                raw = full.tobytes()
                (maps / f"{index:03}.disp.u8").write_bytes(raw)
                row.update(frame=index, transaction_ms=duration, sha256=hashlib.sha256(raw).hexdigest())
                writer.writerow(row)
                rows.append(dict(row))
                for filename in ("left.bin", "right.bin", "result.bin", "chunk.bin"):
                    (frame / filename).unlink(missing_ok=True)
                frame.rmdir()
                print(f"Verified FPGA pair {index:03} ({len(rows)}/{len(pairs)})", flush=True)

        program(sof)
        stereo.invoke(command, env, work, 3600, log)
    if len(rows) != len(pairs):
        raise RuntimeError(f"System Console returned {len(rows)} of {len(pairs)} maps")
    work.rmdir()
    return rows


def refresh(args, manifest_path, pairs):
    if args.rebuild:
        bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe"
        subprocess.run([bash, "hardware/de2_usb/build.sh"], cwd=ROOT,
                       env=dict(os.environ, SAD_JTAG_LANES=str(LANES)), check=True)
    sof, digest = verified_sof(args.board_location)
    out = args.out.resolve()
    run = out / f"{datetime.now():%Y%m%d-%H%M%S}-64-{uuid4().hex[:6]}"
    run.mkdir(parents=True)
    print(f"Capture folder: {run}", flush=True)
    rows = capture(args, run, pairs, sof)
    receipt = {"frames_verified": len(rows), "width": WIDTH, "height": HEIGHT, "lanes": LANES,
               "valid_region_origin": stereo.crop_origin(LANES), "invalid_disparity": 255,
               "transport": "USB-Blaster/JTAG", "sof_sha256": digest,
               "manifest_sha256": sha256(manifest_path),
               "median_transaction_ms": statistics.median(row["transaction_ms"] for row in rows)}
    report = run / "interiors-100-disparity-64.pdf"
    render_pdf(report, [left for left, _ in pairs], run / "maps", receipt)
    (run / "complete.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    pending = out / f".{run.name}.pdf"
    shutil.copyfile(report, pending)
    latest = out / "latest-64.pdf"
    pending.replace(latest)
    print(f"Verified PDF: {latest}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    data = ROOT / "build/interiors-100-v1"
    parser.add_argument("--manifest", type=Path, default=data / "inputs/manifest.json")
    parser.add_argument("--out", type=Path, default=data / "reports")
    default_location = ROOT / "build/usb-handoff/board-location.txt"
    parser.add_argument("--board-location", type=Path, default=default_location)
    parser.add_argument("--console", help="Quartus System Console executable")
    parser.add_argument("--rebuild", action="store_true", help="build current SAD sources before capture")
    args = parser.parse_args()
    if args.rebuild and args.board_location.resolve() != default_location:
        parser.error("--rebuild writes the default board-location file")

    manifest_path = args.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("rectified") is not True or len(manifest.get("pairs", [])) != FRAME_COUNT:
        parser.error("Expected a rectified Interiors 100 manifest")
    pairs = [tuple(manifest_path.parent / item[eye] for eye in ("left", "right"))
             for item in manifest["pairs"]]
    for index, (left, right) in enumerate(pairs):
        if (left.name, right.name) != (f"{index:03}_left.png", f"{index:03}_right.png"):
            parser.error(f"Expected release pair {index:03} in manifest order")
    lock_path = Path(tempfile.gettempdir()) / "stereo-sad-v1.writer.lock"
    with lock_path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Another local JTAG operation is active") from exc
        refresh(args, manifest_path, pairs)


if __name__ == "__main__":
    main()
