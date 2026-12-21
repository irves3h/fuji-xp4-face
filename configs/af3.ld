/* 中文说明：前段为函数和常量，后段为接点跳板。 */
PHDRS { code PT_LOAD FLAGS(5); data PT_LOAD FLAGS(6); extra PT_LOAD FLAGS(5); }
SECTIONS {
 .text 0x890000 : { *(.text*) *(.rodata*) } :code

 .eye4 0x897200 : { *(.eye4) } :extra
 ASSERT(SIZEOF(.eye4)<=0xe00,"第四窗代码越过独立页")

 .bss 0x4930000 (NOLOAD) : { *(.bss*) *(COMMON) } :data
 /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
 ASSERT(SIZEOF(.text)<=0x4c00,"AF三窗代码超过跳板前空间")
 ASSERT(SIZEOF(.bss)<=2097152,"AF三窗上下文及图像缓冲超过声明容量")
}
