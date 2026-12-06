/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * link.ld - the linker script of the target build test (tests/ports/lpc55-flexcomm/fc_port_target.py): the smallest that places a vector table, the code and the data of the port, the core and a
 * generated configuration in the memory of an LPC5536. It is a test fixture, not a part of the port: an application has its own. Memory (LPC553x Reference Manual Rev. 4, table 4): flash 256 KB
 * at 0x0000_0000 (the last 10 KB are reserved by the boot ROM on the 256 KB devices, Data Sheet Rev. 5.0, so the budget is 246 KB), SRAM 0 to 4 on the data bus, contiguous at 0x2000_0000,
 * 112 KB. The region sizes are the budget the image is checked against.
 */
ENTRY(Reset_Handler)

MEMORY
{
    FLASH (rx)  : ORIGIN = 0x00000000, LENGTH = 246K
    RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 112K
}

_estack = ORIGIN(RAM) + LENGTH(RAM);

SECTIONS
{
    .isr_vector : ALIGN(4)
    {
        KEEP(*(.isr_vector))
    } > FLASH

    .text : ALIGN(4)
    {
        *(.text*)
        *(.rodata*)
        *(.glue_7)
        *(.glue_7t)
        . = ALIGN(4);
    } > FLASH

    .ARM.exidx : ALIGN(4)
    {
        *(.ARM.exidx*)
    } > FLASH

    _sidata = LOADADDR(.data);

    .data : ALIGN(4)
    {
        _sdata = .;
        *(.data*)
        . = ALIGN(4);
        _edata = .;
    } > RAM AT > FLASH

    .bss (NOLOAD) : ALIGN(4)
    {
        _sbss = .;
        *(.bss*)
        *(COMMON)
        . = ALIGN(4);
        _ebss = .;
    } > RAM

    /DISCARD/ :
    {
        *(.comment)
        *(.note*)
    }
}
