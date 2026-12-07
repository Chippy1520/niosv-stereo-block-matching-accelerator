OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY { ram (rwx) : ORIGIN = 0, LENGTH = 64K }
SECTIONS {
 .text : { KEEP(*(.reset)) *(.text .text.*) *(.rodata .rodata.*) } >ram
 .data : { *(.data .data.* .sdata .sdata.*) } >ram
 .bss (NOLOAD) : { . = ALIGN(4); __bss_start = .; *(.bss .bss.* .sbss .sbss.* COMMON) . = ALIGN(4); __bss_end = .; } >ram
 __stack_top = ORIGIN(ram)+LENGTH(ram);
 ASSERT(. <= __stack_top-8192,"native firmware leaves less than 8 KiB for stack")
}
