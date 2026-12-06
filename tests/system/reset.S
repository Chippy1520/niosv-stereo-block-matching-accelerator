/* Simulation only: RAM is initialized by elf2hex. Run the real C smoke test. */
.section .entry,"ax"
.global _start
_start:
    j boot
.text
boot:
    la sp, __alt_stack_pointer
    .option push
    .option norelax
    la gp, __global_pointer$
    .option pop
    call main
    li t0, 0x600d0000
    or a0, a0, t0
    li t0, 0x10014       /* shared_ram.tcl: SAD_BASE + scratch */
    sw a0, 0(t0)
1:  j 1b
