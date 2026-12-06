# System architecture

[[Home]] → [[Module Blocks.canvas|System map]]

- **[[Project Plan]]** — the complete future system, frontend/bank contracts, Nios V/SDRAM integration and acceptance gates. No separate unimplemented-module notes.
- **[[Frame Controller]] → [[Accelerator Architecture]]** — implemented frame control, Avalon memory transactions and the arithmetic datapath. The [Nios V/m example](../hardware/platform/shared_ram.tcl) connects CPU and accelerator to the same on-chip RAM.
- [[Datapath Study Guide]] — module-by-module learning route.
- [[Verification Map]] — benches and evidence; component synthesis is not board integration.
- [[docs/progress|Progress log]] and [[docs/resources|Reference resources]].

The accelerator is a subsystem of the intended board system, not an already-integrated CPU/memory/display design. Detailed planning reports are linked from the main plan rather than presented as extra implemented modules.
