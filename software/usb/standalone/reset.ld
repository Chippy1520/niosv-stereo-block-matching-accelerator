OUTPUT_ARCH(riscv)
ENTRY(_start)
/* Require just the first 4 KiB of the board's reset RAM. */
MEMORY { ram (rwx) : ORIGIN = 0, LENGTH = 4096 }
SECTIONS {
  .text : { KEEP(*(.reset)) *(.text .text.*) *(.rodata .rodata.*) } >ram
  .data : { *(.data .data.* .sdata .sdata.*) } >ram
  .bss (NOLOAD) : { *(.bss .bss.* .sbss .sbss.* COMMON) } >ram
  ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "startup requires no writable statics")
  __stack_top = ORIGIN(ram) + LENGTH(ram);
  ASSERT(. <= __stack_top - 1024, "no space for stack")
}
