# Project status

**Paper-to-RTL teaching guide:** the [numbered block schematic](paper-core-to-rtl.md) maps each paper block to its module, instance or inline logic. The engine detail follows real pixel values through both sums, selection and writeback. These are documentation of the existing core, not new hardware.

The paper's fixed-disparity engine and frame controller have passed whole-image comparisons, including a 641-pixel-wide input with row padding. The [verification record](verification.md) separates clock counts on the accelerator bus, CPU integration on a small memory, and Quartus fit results.

**Remote board acceptance:** the [USB-only handoff](usb-handoff.md) connects the Windows GUI to a Nios V/m mailbox and three-strip accelerator through the onboard USB-Blaster. Standalone routed acceleration, model tests and capacity calculations are not a board pass. Use the known-answer two-slot test on the actual board and return its receipt. The [Avalon guide](../hardware/README.md) retains the smaller reproducible on-chip RAM experiment.

**Controller scheduling:** the controller now reserves a result-buffer slot for each eligible issue and releases it on accepted writeback. That lets successive columns share the existing arithmetic pipeline without changing SAD scores or the memory layout. See the [streaming comparison](streaming-comparison.md) for the schedule comparison; the [archived pipeline evaluation](pipeline-performance.md) records the serial controller at `8d99bbc`.

**Parallel row strips:** the [wrapper](modules/stereo_sad_strips.md) is selectable in Platform Designer; the default remains the one-core bypass. On [eight real stereo pairs from QVGA through 1080p](resolution-timing.md#how-long-does-a-standard-frame-take), N=3 was fastest among N=1–4 under both shared-port memory profiles. The [VGA sweep](strip-comparison.md) tests larger counts and explains the port limit. These are accelerator simulations, not board FPS.

**Camera geometry and frame size:** the [resolution experiment](resolution-timing.md) measures real stereo pairs from QVGA to 1080p. Changing viewpoint separation on the same-size Cones images changed the winning disparities but not the frame clocks.

**Original planning documents, not current implementation claims:** [feasibility report](stereo_block_matching_feasibility_report.pdf) · [design hierarchy](design_hierarchy.pdf). The original [accelerator sketch](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/blob/a1339a0476622ded14e30255711932aeb84f9e36/Accelerator/Paper%20Design%20Plan.canvas) and [system sketch](https://github.com/Chippy1520/niosv-stereo-block-matching-accelerator/blob/a1339a0476622ded14e30255711932aeb84f9e36/System/Paper%20System%20Plan.canvas) remain in project history. The [design guide](design.md) traces them to the current RTL.
