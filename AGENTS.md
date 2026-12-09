# Project working agreement

## Scope and authoritative artifacts
- SystemVerilog stereo SAD accelerator on DE2-115. Implement one verified stage at a time.
- Keep the design fundamental: aggregate cohesive logic; no unnecessary FIFOs, forwarding wrappers or module sprawl. Use agent-council before architectural choices, identify whether review is lightweight or independent, and prefer a small measured experiment over speculative abstraction. Do not claim a "perfect" partition without evidence.
- Use plain Markdown with relative links. Keep the original planning reports, the system → accelerator → frontend/engine → module reading path, and editable Excalidraw scenes with GitHub previews. No editor workspace belongs in the repo.
- `rtl/*.sv` is authoritative. Every functional module has a linked `docs/modules/<module>.md` walkthrough with line notes and one exact collapsible source snapshot, plus a standalone self-checking `tests/rtl/tb_<module>.sv` registered in `scripts/run_tests.py`. `scripts/check_walkthrough.py` verifies coverage; the serial synthesis-only wrapper is the exception.
- Verify each module standalone before its integration bench. Keep independent reference models; the engine scoreboard recomputes full raw-pixel windows.
- Quartus Lite 22.1 in this environment requires separately declared genvars; inline `for (genvar ...)` failed parsing.
- Preserve the input/flush timing contract: normal row end drains ceil(log2(K))+1 edges, then clears on a separate edge.
- Do not claim unimplemented Nios V integration, fitted timing, 32-lane throughput or board success.

## User-authorized milestone publishing
The user requested ongoing GitHub updates and authorized revamping the existing public repository `Chippy1520/niosv-stereo-block-matching-accelerator`.

For completed changes made as part of assisted project work:
1. Inspect `git status` first. Do not overwrite or publish unrelated user work.
2. Update affected guides, README status and `docs/progress.md` accurately. Keep source snapshots and line explanations synchronized when RTL changes.
3. Run `python scripts/check_walkthrough.py`, `python scripts/run_tests.py`, and `python scripts/check_test_sensitivity.py`. For synthesizable RTL/project changes, also run available Quartus Analysis & Synthesis and state what was or was not verified.
4. Review the exact staged diff and file list. Never stage credentials, `.env`, private notes, local tool binaries, datasets, build output, or workspace state.
5. Commit a coherent verified milestone and push to the existing origin using ordinary Git. Never force-push or rewrite history. If remote changes conflict, stop and resolve safely rather than overwriting them.
6. Check GitHub Actions and report the real outcome and commit/repository link. If tests fail or progress is incomplete, do not label the milestone verified.

This agreement is a workflow for active assisted work, not a background daemon. Manual edits are not automatically committed. A current explicit user request not to publish overrides the default.

## Local Interiors 100 PDF

After changes to SAD RTL or the JTAG board configuration or firmware that affect disparity results, run `python scripts/interiors_jtag.py --rebuild` with the DE2-115 connected. The workflow verifies 100 pairs before replacing the latest 64-disparity PDF. If the board or dataset is unavailable, report the blocker and keep the last verified PDF. See the [local capture instructions](docs/usb-handoff.md#refresh-the-interiors-100-pdf-locally).
