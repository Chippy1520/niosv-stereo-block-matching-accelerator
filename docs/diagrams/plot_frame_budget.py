"""Redraw the VGA time budget from the measured CSV (optional: matplotlib)."""
import csv
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Patch

HERE = Path(__file__).resolve().parent
with (HERE.parent / 'pipeline-counts.csv').open(encoding='utf-8', newline='') as f:
    rows = [r for r in csv.DictReader(f) if r['case'] == 'vga-shift']
assert [r['profile'] for r in rows] == ['0', '1']
groups = [('Wait for winner', '#24466c', ('wait_winner_cycles',)),
          ('Load both eyes', '#178378', ('row_load_total',)),
          ('Issue', '#9ec4df', ('eligible_issue_cycles',)),
          ('Write', '#e2a64f', ('output_write_cycles',)),
          ('Border + control', '#77818b', ('border_scan_cycles', 'housekeeping_cycles'))]
fig, ax = plt.subplots(figsize=(9.2, 3.15))
fig.subplots_adjust(left=.16, right=.975, top=.75, bottom=.34)
fig.text(.035, .88, 'Where a VGA frame spends its time', fontsize=19, color='#192d40', weight='bold')
fig.text(.035, .79, '640 × 480   /   11 × 11 window   /   32 disparities   /   simulated at 50 MHz', fontsize=10, color='#4b5965')
for y, row in enumerate(rows):
    start = 0
    for label, color, keys in groups:
        ms = sum(int(row[key]) for key in keys) * int(row['clock_ns']) / 1e6
        ax.barh(y, ms, left=start, height=.48, color=color, zorder=3)
        if label == 'Wait for winner':
            ax.text(start+ms/2, y, f'{ms:.2f} ms', color='white', ha='center', va='center', weight='bold', zorder=4)
        start += ms
    ax.text(start+1.1, y, f'{start:.2f} ms', va='center', fontsize=10, weight='bold', color='#192d40')
ax.set(yticks=[0, 1], yticklabels=['Always ready', 'Delayed memory'], ylim=(1.62, -.62),
       xticks=range(0, 101, 20), xlim=(0, 115), xlabel='Accelerator time per frame (ms)')
ax.spines[:].set_visible(False)
ax.tick_params(length=0, colors='#4b5965')
ax.grid(axis='x', color='#dee4e8', linewidth=.8)
fig.legend([Patch(color=g[1]) for g in groups], [g[0] for g in groups], loc='lower center',
           ncol=5, frameon=False, bbox_to_anchor=(.5, .025), handlelength=1, columnspacing=1.4)
fig.savefig(HERE / 'vga-frame-budget.png', dpi=150, facecolor='white')
