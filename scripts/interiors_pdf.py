"""Lay out original stereo views and verified FPGA disparity maps for print."""

import matplotlib
matplotlib.use("pdf")
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
import numpy as np
from PIL import Image


def render_pdf(destination, originals, maps, receipt):
    page_width, page_height = 8.2677, 11.6929
    image_width = .429
    image_height = image_width * page_width / page_height * receipt["height"] / receipt["width"]
    anchors = np.array([(36, 45, 105), (43, 114, 160), (53, 181, 177),
                        (154, 214, 94), (252, 235, 77)])
    lanes = receipt["lanes"]
    levels = np.sqrt(np.arange(lanes) / (lanes - 1))
    colors = np.stack([np.interp(levels, np.linspace(0, 1, len(anchors)), channel)
                       for channel in anchors.T], axis=-1).astype(np.uint8)
    palette = np.full((256, 3), (16, 22, 30), np.uint8)
    palette[:lanes] = colors
    groups = [range(min(2, len(originals)))]
    groups.extend(range(i, min(len(originals), i + 3)) for i in range(2, len(originals), 3))
    title = "Interiors 100 | FPGA disparity maps"
    ink, muted, rule = "#152331", "#365069", "#b9cbd8"

    with (
        matplotlib.rc_context({"pdf.fonttype": 42, "pdf.compression": 7}),
        PdfPages(destination, metadata={"Title": title}) as pdf,
    ):
        for number, indices in enumerate(groups, 1):
            page = Figure(figsize=(page_width, page_height), facecolor="white")
            if number == 1:
                page.text(.06, .965, title, size=23, weight="bold", color=ink, va="top")
                width, height = receipt["width"], receipt["height"]
                page.text(.06, .917,
                          f"{receipt['frames_verified']} verified {width} × {height} pairs over USB-Blaster/JTAG\n"
                          f"11 × 11 SAD window, {lanes} disparity candidates",
                          size=10, color=muted, va="top")
                page.text(.06, .868, "Scenes by Skokloster Castle and ruslans3d, via Habitat Test Scenes",
                          size=8, color=muted)
                bar = page.add_axes([.06, .831, .65, .013])
                bar.imshow(colors[None, :, :], aspect="auto", interpolation="none")
                bar.set_xticks([0, 8, 16, 32, 48, 63])
                bar.set_yticks([])
                bar.tick_params(axis="x", length=0, labelsize=8, colors=muted)
                for spine in bar.spines.values():
                    spine.set_visible(False)
                page.text(.73, .833, "Disparity (pixels)", size=8, color=muted)
                tops = (.790, .495)
            else:
                page.text(.06, .970, title, size=10, weight="bold", color=muted, va="top")
                page.add_artist(Line2D([.06, .94], [.946, .946], color=rule, lw=.6))
                tops = (.923, .638, .353)

            for top, index in zip(tops, indices):
                page.text(.06, top, f"Pair {index:03}", size=12, weight="bold", color=ink, va="top")
                raw = np.fromfile(maps / f"{index:03}.disp.u8", np.uint8)
                disparity = palette[raw.reshape(receipt["height"], receipt["width"])]
                with Image.open(originals[index]) as image:
                    left = np.asarray(image.convert("RGB"))
                for x, caption, pixels in ((.06, "Original left image", left),
                                           (.511, "FPGA disparity map", disparity)):
                    page.text(x, top - .024, caption, size=8.5, color=muted, va="top")
                    axes = page.add_axes([x, top - .047 - image_height, image_width, image_height])
                    axes.set_axis_off()
                    axes.imshow(pixels, interpolation="none")

            page.add_artist(Line2D([.06, .94], [.045, .045], color=rule, lw=.6))
            page.text(.06, .030, "Stereo Interiors 100 v1 dataset", size=8, color=muted,
                      url="https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/releases/tag/interiors-100-v1")
            page.text(.94, .030, f"{number} / {len(groups)}", size=8, color=muted, ha="right")
            pdf.savefig(page)
