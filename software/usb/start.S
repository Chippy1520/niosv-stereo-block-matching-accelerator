.section .reset,"ax",@progbits
.globl _start
_start:
    la sp, __stack_top
    call usb_main
1:  j 1b
