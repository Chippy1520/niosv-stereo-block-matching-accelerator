/* Standalone subset of the board BSP. Never use the CPU reset RAM as mailbox. */
#ifndef USB_STANDALONE_SYSTEM_H
#define USB_STANDALONE_SYSTEM_H
#define SAD_BASE     0x00010000u
#define MAILBOX_BASE 0x00020000u
#define SDRAM_BASE   0x08000000u
#endif
