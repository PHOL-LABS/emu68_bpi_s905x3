/* SPDX-License-Identifier: MPL-2.0
 * Pure 68040 AmigaOS driver for the real SM1 SD_EMMC_B controller.
 * Register/command reference: U-Boot meson_gx_mmc.{c,h}, Linux
 * drivers/mmc/host/meson-gx-mmc.c. No ARM service or virtual disk.
 * First version uses the controller SRAM and single512-byte commands.
 * GNU m68k assembler, already used for this port's68k test programs.
 */
 .include "m5_sd_config.inc"
 .equ SD,0xf2e05000
 .equ UART,0xf2803000
 .equ SYS,34
 .equ ROM,38
 .equ RCA,42
 .equ LASTCMD,46
 .equ STATUS,50
 .equ RESPONSE,54
 .equ CDEV,58
 .equ SEGLIST,62
 .equ EXPLIB,66
 .equ PKT,80
 .equ BUFFER,256
 .equ BASESIZE,768
 /* expansion.library ABI: -126 is ReleaseConfigBinding, not a getter.
  * NDK expansion_lib.fd: GetCurrentBinding(a0,d0) is vector23 (-138).
  */
 .equ LVO_GET_CURRENT_BINDING,-138
 .section .text
 .globl rom_start,diag_start,ramcopy_end,diag_point,boot_point,device_name
rom_start:
 /* Existing Emu68 ZIII boot-ROM identification/encoding; no new device API. */
 .long 0x90000000,0xf000d000,0xa000f000,0xf000f000
 .long 0x90002000,0x8000c000,0xc0002000,0x3000f000
 .long 0x2000d000,0x5000b000,0xf000f000,0x7000f000
 .long 0xf000f000,0xf000f000,0xf000f000,0xf000f000
 .long 0,0xf000f000,0xf000f000,0xf000f000
 .rept 12
 .long 0xf000f000
 .endr
diag_start:
 .byte 0x90,0
 .word ramcopy_end-diag_start,diag_point-diag_start,boot_point-diag_start
 .word device_name-diag_start
 .long 0
resident:
 .word 0x4afc
 .long resident,ramcopy_end
 .byte 1,1,0,120
 .long device_name,device_id,rom_init
device_name: .asciz "m5-sd.device"
device_id: .asciz "m5-sd.device 0.2 (08.12.2026) pure68040 SM1 SD SRAM"
dos_name: .asciz "dos.library"
 .balign 2
diag_point:
 /* A0=board ROM,A2=copied diagnostic area,A3=ConfigDev. */
 move.l %a2,%d0
 subi.l #diag_start,%d0
 add.l %d0,resident+2-diag_start(%a2)
 add.l %d0,resident+6-diag_start(%a2)
 move.l %a0,%d0
 add.l %d0,resident+14-diag_start(%a2)
 add.l %d0,resident+18-diag_start(%a2)
 add.l %d0,resident+22-diag_start(%a2)
 moveq #1,%d0
 rts
boot_point:
 move.l 4.w,%a6
 lea dos_name(%pc),%a1
 jsr -96(%a6)
 tst.l %d0
 beq 1f
 move.l %d0,%a0
 move.l 22(%a0),%a1
 jmp (%a1)
1: rts
ramcopy_end:

/* All code below executes from ROM, PC-relative; mutable state is in a5. */
rom_init:
 movem.l %d2-%d7/%a2-%a6,-(%sp)
 lea rom_start(%pc),%a3
 lea msg_init(%pc),%a0
 bsr puts
 /* Real M5 RAM, explicitly reserved/mapped by the board boot path. */
 move.l #0x04000000,%d0
 moveq #5,%d1
 moveq #10,%d2
 move.l #0x10000000,%a0
 lea ram_name(%pc),%a1
 jsr -618(%a6)
 suba.l #32,%sp
 move.l %sp,%a0
 lea device_vectors(%pc),%a1
 moveq #5,%d2
1: move.l (%a1)+,%d0
 add.l %a3,%d0
 move.l %d0,(%a0)+
 dbra %d2,1b
 move.l #-1,(%a0)
 move.l %sp,%a0
 suba.l %a1,%a1
 suba.l %a2,%a2
 move.l #BASESIZE,%d0
 moveq #0,%d1
 jsr -84(%a6)
 adda.l #32,%sp
 tst.l %d0
 beq init_failure
 move.l %d0,%a5
 move.l %a6,SYS(%a5)
 move.l %a3,ROM(%a5)
 move.b #3,8(%a5)
 lea device_name(%pc),%a0
 move.l %a0,10(%a5)
 move.w #0,20(%a5)
 move.w #1,22(%a5)
 lea device_id(%pc),%a0
 move.l %a0,24(%a5)
 /* Recover ConfigDev from the standard expansion current binding. */
 lea expansion_name(%pc),%a1
 moveq #0,%d0
 jsr -552(%a6)
 tst.l %d0
 beq init_failure
 move.l %d0,EXPLIB(%a5)
 move.l %d0,%a6
 lea PKT(%a5),%a0
 moveq #16,%d0
 jsr LVO_GET_CURRENT_BINDING(%a6)
 move.l PKT(%a5),CDEV(%a5)
 move.l SYS(%a5),%a6
 /* BootPoint booting needs the actual board's ConfigDev and copied
  * DiagArea. Reject a missing/wrong binding before installing anything.
  */
 move.l CDEV(%a5),%d0
 beq init_failure
 move.l %d0,%a0
 move.l 32(%a0),%d0
 cmp.l ROM(%a5),%d0
 bne init_failure
 move.l 28(%a0),%d4
 beq init_failure
 lea msg_binding(%pc),%a0
 bsr puts
 move.l CDEV(%a5),%d0
 bsr hex32
 move.l %d4,%d0
 bsr hex32
 lea newline(%pc),%a0
 bsr puts
 /* Reuse the project's existing ordinary68k68040.library. */
 move.l ROM(%a5),%a1
 adda.l #0x10008,%a1
 moveq #0,%d1
 jsr -102(%a6)
 bsr card_init
 tst.l %d0
 bne init_failure
 /* Inspect the physical card before exposing a writable unit. */
 moveq #0,%d4
 lea BUFFER(%a5),%a2
 moveq #0,%d5
 bsr sector_io
 tst.l %d0
 bne init_failure
 lea msg_mbr(%pc),%a0
 bsr puts
 move.l BUFFER(%a5),%d0
 bsr hex32
 moveq #0,%d0
 move.w BUFFER+510(%a5),%d0
 bsr hex32
 lea newline(%pc),%a0
 bsr puts
 cmpi.w #0x55aa,BUFFER+510(%a5)
 bne init_failure
 cmpi.b #0x76,BUFFER+466(%a5)
 bne init_failure
 move.l BUFFER+470(%a5),%d0
 bsr swap32
 cmpi.l #HDF_START,%d0
 bne init_failure
 move.l BUFFER+474(%a5),%d0
 bsr swap32
 cmpi.l #HDF_SECTORS,%d0
 bne init_failure
 move.l #HDF_START,%d4
 lea BUFFER(%a5),%a2
 bsr sector_io
 tst.l %d0
 bne init_failure
 cmpi.l #0x5244534b,BUFFER(%a5)
 bne init_failure
 lea BUFFER(%a5),%a0
 bsr crc_sector
 move.l %d0,%d4
 lea msg_crc(%pc),%a0
 bsr puts
 bsr hex32
 lea newline(%pc),%a0
 bsr puts
 move.l %d4,%d0
 cmpi.l #RDB_CRC32,%d0
 bne init_failure
 lea msg_card(%pc),%a0
 bsr puts
 /* Install ordinary68k device and filesystem before adding boot nodes. */
 move.l %a5,%a1
 jsr -432(%a6)
 bsr filesystem_load
 tst.l %d0
 beq init_failure
 bsr mount_partitions
 tst.l %d0
 beq init_failure
 move.l CDEV(%a5),%a0
 andi.b #0xfe,14(%a0)
 lea msg_ready(%pc),%a0
 bsr puts
 move.l %a5,%d0
 bra init_return
init_failure:
 lea msg_fail(%pc),%a0
 bsr puts
 /* Do not release/replace/reset hardware or execute guest ARM code. */
 moveq #0,%d0
init_return:
 movem.l (%sp)+,%d2-%d7/%a2-%a6
 rts
device_vectors:
 .long dev_open,dev_close,dev_expunge,dev_ext,dev_beginio,dev_abortio

/* Load a normal DOS seglist into writable Amiga RAM, then relocate it. */
filesystem_load:
 move.l #FS_SIZE,%d0
 move.l #0x10005,%d1
 jsr -198(%a6)
 tst.l %d0
 beq 9f
 move.l %d0,%a2
 move.l %d0,%a3
 move.l ROM(%a5),%a0
 adda.l #fs_blob,%a0
 move.l #FS_SIZE/4-1,%d1
1: move.l (%a0)+,(%a3)+
 dbra %d1,1b
 move.l %d0,%d2
 lsr.l #2,%d2
 move.l ROM(%a5),%a0
 adda.l #fs_links,%a0
2: move.l (%a0)+,%d1
 bmi 3f
 add.l %d2,(%a2,%d1.l)
 bra 2b
3: move.l ROM(%a5),%a0
 adda.l #fs_relocs,%a0
4: move.l (%a0)+,%d1
 bmi 5f
 add.l %d0,(%a2,%d1.l)
 bra 4b
5: addq.l #1,%d2
 move.l %d2,SEGLIST(%a5)
 jsr -636(%a6)
 move.l %a2,%d0
9: rts

mount_partitions:
 move.l ROM(%a5),%a2
 adda.l #partitions,%a2
 moveq #PART_COUNT-1,%d7
1: btst #1,7(%a2)
 bne 8f
 lea PKT(%a5),%a0
 move.l (%a2),%d0
 add.l ROM(%a5),%d0
 move.l %d0,(%a0)+
 move.l 10(%a5),(%a0)+
 clr.l (%a0)+
 clr.l (%a0)+
 lea 8(%a2),%a1
 moveq #19,%d0
2: move.l (%a1)+,(%a0)+
 dbra %d0,2b
 move.l EXPLIB(%a5),%a6
 lea PKT(%a5),%a0
 jsr -144(%a6)
 tst.l %d0
 beq mount_failure
 move.l %d0,%a0
 move.l SEGLIST(%a5),32(%a0)
 move.l #-1,36(%a0)
 clr.l 8(%a0)
 move.l 8+15*4(%a2),%d0
 moveq #0,%d1
 suba.l %a1,%a1
 btst #0,7(%a2)
 beq 3f
 move.l CDEV(%a5),%a1
 bra 4f
3: move.l #-128,%d0
4: jsr -36(%a6)
 tst.l %d0
 beq mount_failure
8: adda.l #88,%a2
 dbra %d7,1b
 move.l SYS(%a5),%a6
 moveq #1,%d0
 rts
mount_failure:
 move.l SYS(%a5),%a6
 moveq #0,%d0
 rts

dev_open:
 tst.l %d0
 bne 1f
 addq.w #1,32(%a6)
 move.l %a6,20(%a1)
 move.l %a6,24(%a1)
 clr.b 31(%a1)
 moveq #0,%d0
 rts
1: move.b #-1,31(%a1)
 moveq #-1,%d0
 rts
dev_close:
 subq.w #1,32(%a6)
dev_expunge:
dev_ext:
 moveq #0,%d0
 rts
dev_abortio:
 moveq #-3,%d0
 rts

dev_beginio:
 movem.l %d0-%d7/%a0-%a6,-(%sp)
 move.l %a6,%a5
 move.l %a1,%a4
 move.l SYS(%a5),%a6
 jsr -132(%a6)
 move.l 32(%a4),%d6
 clr.l 32(%a4)
 clr.b 31(%a4)
 moveq #0,%d7
 move.w 28(%a4),%d7
 cmpi.w #28,%d7
 beq io_scsi
 cmpi.w #0x4000,%d7
 beq io_query
 cmpi.w #22,%d7
 beq io_geometry
 cmpi.w #24,%d7
 beq io_read64
 cmpi.w #0xc000,%d7
 beq io_read64
 cmpi.w #25,%d7
 beq io_write64
 cmpi.w #0xc001,%d7
 beq io_write64
 cmpi.w #2,%d7
 beq io_read
 cmpi.w #3,%d7
 beq io_write
 cmpi.w #11,%d7
 beq io_write
 cmpi.w #4,%d7
 beq io_done
 cmpi.w #5,%d7
 beq io_done
 cmpi.w #9,%d7
 beq io_done
 cmpi.w #13,%d7
 beq io_done
 cmpi.w #14,%d7
 beq io_done
 cmpi.w #15,%d7
 beq io_done
 cmpi.w #18,%d7
 beq io_done
 bra io_badcommand
io_read64:
 tst.l %d6
 bne io_badaddress
io_read:
 moveq #0,%d5
 bra io_transfer
io_write64:
 tst.l %d6
 bne io_badaddress
io_write:
 moveq #1,%d5
io_transfer:
 move.l 40(%a4),%a2
 move.l 36(%a4),%d3
 move.l 44(%a4),%d4
 move.l %d3,%d0
 or.l %d4,%d0
 andi.l #511,%d0
 bne io_badlength
 lsr.l #8,%d3
 lsr.l #1,%d3
 lsr.l #8,%d4
 lsr.l #1,%d4
 bsr blocks_io
 move.l %d1,32(%a4)
 tst.l %d0
 beq io_done
 move.b #20,31(%a4)
 bra io_done
io_badlength:
 move.b #-4,31(%a4)
 bra io_done
io_badaddress:
 move.b #-5,31(%a4)
 bra io_done
io_badcommand:
 move.b #-3,31(%a4)
io_done:
 jsr -138(%a6)
 btst #0,30(%a4)
 bne 1f
 move.l %a4,%a1
 jsr -378(%a6)
1: movem.l (%sp)+,%d0-%d7/%a0-%a6
 rts

io_query:
 cmpi.l #16,36(%a4)
 blo io_badlength
 move.l 40(%a4),%a0
 clr.l (%a0)
 move.l #16,4(%a0)
 move.w #5,8(%a0)
 clr.w 10(%a0)
 lea supported(%pc),%a1
 move.l %a1,12(%a0)
 move.l #16,32(%a4)
 bra io_done
io_geometry:
 cmpi.l #32,36(%a4)
 blo io_badlength
 move.l 40(%a4),%a0
 move.l #512,(%a0)+
 move.l #HDF_SECTORS,(%a0)+
 move.l #HDF_SECTORS/1008,(%a0)+
 move.l #1008,(%a0)+
 move.l #16,(%a0)+
 move.l #63,(%a0)+
 moveq #1,%d0
 move.l %d0,(%a0)+
 clr.l (%a0)
 move.l #32,32(%a4)
 bra io_done

/* SCSI-direct is needed by the supplied PDS3 filesystem. It maps only
 * standard block commands to this real SD unit, as brcm-sdhc.device does. */
io_scsi:
 cmpi.l #30,36(%a4)
 blo io_badlength
 move.l 40(%a4),%a3
 clr.l 8(%a3)
 clr.b 21(%a3)
 clr.w 28(%a3)
 move.w 16(%a3),18(%a3)
 cmpi.w #6,16(%a3)
 blo io_badlength
 move.l 12(%a3),%a0
 moveq #0,%d0
 move.b (%a0),%d0
 beq scsi_done
 cmpi.b #0x28,%d0
 beq scsi_read10
 cmpi.b #0x2a,%d0
 beq scsi_write10
 cmpi.b #8,%d0
 beq scsi_read6
 cmpi.b #10,%d0
 beq scsi_write6
 cmpi.b #0x25,%d0
 beq scsi_capacity
 cmpi.b #0x12,%d0
 beq scsi_inquiry
 cmpi.b #0x35,%d0
 beq scsi_done
 bra scsi_error
scsi_read10:
 moveq #0,%d5
 bra 1f
scsi_write10:
 moveq #1,%d5
1: cmpi.w #10,16(%a3)
 blo io_badlength
 move.l 2(%a0),%d4
 moveq #0,%d3
 move.w 7(%a0),%d3
 bra scsi_blocks
scsi_read6:
 moveq #0,%d5
 bra 1f
scsi_write6:
 moveq #1,%d5
1: move.l (%a0),%d4
 andi.l #0x1fffff,%d4
 moveq #0,%d3
 move.b 4(%a0),%d3
 bne scsi_blocks
 move.w #256,%d3
scsi_blocks:
 move.l %d3,%d0
 lsl.l #8,%d0
 lsl.l #1,%d0
 cmp.l 4(%a3),%d0
 bhi io_badlength
 move.l (%a3),%a2
 bsr blocks_io
 move.l %d1,8(%a3)
 tst.l %d0
 bne scsi_error
 bra scsi_done
scsi_capacity:
 cmpi.w #10,16(%a3)
 blo io_badlength
 cmpi.l #8,4(%a3)
 blo io_badlength
 move.l (%a3),%a0
 move.l #HDF_SECTORS-1,(%a0)
 move.l #512,4(%a0)
 move.l #8,8(%a3)
 bra scsi_done
scsi_inquiry:
 lea inquiry(%pc),%a1
 move.l (%a3),%a2
 moveq #0,%d1
 move.b 4(%a0),%d1
 cmpi.l #36,%d1
 bls 1f
 moveq #36,%d1
1: cmp.l 4(%a3),%d1
 bls 2f
 move.l 4(%a3),%d1
2: move.l %d1,8(%a3)
 tst.l %d1
 beq scsi_done
 subq.l #1,%d1
3: move.b (%a1)+,(%a2)+
 dbra %d1,3b
scsi_done:
 move.l #30,32(%a4)
 bra io_done
scsi_error:
 move.b #2,21(%a3)
 move.b #45,31(%a4)
 bra scsi_done

/* a2=byte buffer,d3=sector count,d4=relative LBA,d5=write(1)/read(0).
 * Returns d0=0/-1,d1=bytes completed; preserves caller-owned a3-a6,d5-d7. */
blocks_io:
 movem.l %d2/%d6-%d7/%a3,-(%sp)
 moveq #0,%d7
 move.l %d3,%d6
 move.l %d4,%d0
 add.l %d3,%d0
 bcs 8f
 cmpi.l #HDF_SECTORS,%d0
 bhi 8f
 tst.l %d3
 beq 7f
 addi.l #HDF_START,%d4
1: bsr sector_io
 tst.l %d0
 bne 8f
 addi.l #512,%d7
 addq.l #1,%d4
 subq.l #1,%d6
 bne 1b
7: moveq #0,%d0
 bra 9f
8: moveq #-1,%d0
 lea msg_ioerror(%pc),%a0
 bsr puts
9: move.l %d7,%d1
 movem.l (%sp)+,%d2/%d6-%d7/%a3
 rts

/* Single real card sector through internal SRAM, no DDR DMA/cache API. */
sector_io:
 movem.l %d2-%d3/%d6-%d7/%a0-%a1,-(%sp)
 tst.l %d5
 beq 2f
 lea SD+0x200,%a0
 move.l %a2,%a1
 moveq #127,%d7
1: /* Caller memory can be odd; SRAM only accepts aligned32-bit access. */
 move.b (%a1)+,%d0
 lsl.l #8,%d0
 move.b (%a1)+,%d0
 lsl.l #8,%d0
 move.b (%a1)+,%d0
 lsl.l #8,%d0
 move.b (%a1)+,%d0
 move.l %d0,(%a0)+
 dbra %d7,1b
2: move.l %d4,%d1
 moveq #17,%d0
 move.l #0x40201,%d2
 tst.l %d5
 beq 3f
 moveq #24,%d0
 ori.l #0x80000,%d2
3: bsr sd_command
 tst.l %d0
 bne 9f
 tst.l %d5
 bne 6f
 lea SD+0x200,%a0
 moveq #127,%d7
4: move.l (%a0)+,%d0
 rol.l #8,%d0
 move.b %d0,(%a2)+
 rol.l #8,%d0
 move.b %d0,(%a2)+
 rol.l #8,%d0
 move.b %d0,(%a2)+
 rol.l #8,%d0
 move.b %d0,(%a2)+
 dbra %d7,4b
 moveq #0,%d0
 bra 9f
6: adda.l #512,%a2
 move.l #100000,%d6
7: moveq #13,%d0
 move.l RCA(%a5),%d1
 moveq #0,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 move.l RESPONSE(%a5),%d0
 andi.l #0x1f00,%d0
 cmpi.l #0x900,%d0
 beq 8f
 subq.l #1,%d6
 bne 7b
 moveq #-1,%d0
 bra 9f
8: moveq #0,%d0
9: movem.l (%sp)+,%d2-%d3/%d6-%d7/%a0-%a1
 tst.l %d0
 rts

/* d0=command index,d1=argument,d2=flags. Returns d0=0/-1;
 * response/status retained in state for diagnostics. */
sd_command:
 movem.l %d1-%d4/%a0,-(%sp)
 move.l %d0,LASTCMD(%a5)
 lea SD,%a0
 clr.l 0x40(%a0)
 move.l #0xffff,%d3
 bsr le_d3
 move.l %d3,0x48(%a0)
 lsl.l #8,%d0
 lsl.l #8,%d0
 lsl.l #8,%d0
 or.l %d2,%d0
 ori.l #0x8000c800,%d0
 btst #16,%d2
 bne 1f
 ori.l #0x400000,%d0
1: bsr swap32
 move.l %d0,0x50(%a0)
 move.l #0xffe05200,%d0
 bsr swap32
 move.l %d0,0x58(%a0)
 clr.l 0x5c(%a0)
 move.l %d1,%d0
 bsr swap32
 move.l %d0,0x54(%a0)
 move.l #0x1000000,%d4
2: move.l 0x48(%a0),%d0
 bsr swap32
 move.l %d0,%d3
 andi.l #0x3fff,%d3
 bne 3f
 subq.l #1,%d4
 bne 2b
3: move.l %d0,STATUS(%a5)
 move.l %d0,%d3
 andi.l #0x1fff,%d3
 bne 8f
 btst #13,%d0
 beq 8f
 move.l 0x5c(%a0),%d0
 bsr swap32
 move.l %d0,RESPONSE(%a5)
 move.l LASTCMD(%a5),%d3
 cmpi.l #17,%d3
 beq 5f
 cmpi.l #24,%d3
 beq 5f
 cmpi.l #7,%d3
 beq 5f
 cmpi.l #13,%d3
 beq 5f
 cmpi.l #55,%d3
 bne 6f
5: andi.l #0xfdffe008,%d0
 bne 8f
6:
 moveq #0,%d0
 bra 9f
8: clr.l 0x40(%a0)
 lea msg_command(%pc),%a0
 bsr puts
 move.l LASTCMD(%a5),%d0
 bsr hex32
 move.l STATUS(%a5),%d0
 bsr hex32
 moveq #-1,%d0
9: movem.l (%sp)+,%d1-%d4/%a0
 rts
le_d3:
 ror.w #8,%d3
 swap %d3
 ror.w #8,%d3
 rts
swap32:
 ror.w #8,%d0
 swap %d0
 ror.w #8,%d0
 rts

card_init:
 lea SD,%a0
 clr.l 0x4c(%a0)
 clr.l 0x40(%a0)
 move.l #0x00804890,%d0
 bsr swap32
 move.l %d0,0x44(%a0)
 move.l #0x33c,%d0 /* 24MHz /60, SM1 core phase270deg */
 bsr swap32
 move.l %d0,(%a0)
 moveq #0,%d0
 moveq #0,%d1
 move.l #0x10000,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 moveq #8,%d0
 move.l #0x1aa,%d1
 moveq #0,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 move.l RESPONSE(%a5),%d0
 andi.l #0xfff,%d0
 cmpi.l #0x1aa,%d0
 bne 8f
 move.l #100000,%d7
1: moveq #55,%d0
 moveq #0,%d1
 moveq #0,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 moveq #41,%d0
 move.l #0x40ff8000,%d1
 move.l #0x100000,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 move.l RESPONSE(%a5),%d0
 bmi 2f
 subq.l #1,%d7
 bne 1b
 bra 8f
2: btst #30,%d0
 beq 8f /* SDHC/SDXC block addressing only */
 moveq #2,%d0
 moveq #0,%d1
 move.l #0x200000,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 moveq #3,%d0
 moveq #0,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 move.l RESPONSE(%a5),%d1
 andi.l #0xffff0000,%d1
 beq 8f
 move.l %d1,RCA(%a5)
 moveq #9,%d0
 move.l #0x200000,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 lea SD,%a0
 move.l 0x68(%a0),%d0
 bsr swap32
 lsr.l #8,%d0
 lsr.l #8,%d0
 lsr.l #8,%d0
 lsr.l #6,%d0
 cmpi.l #1,%d0
 bne 8f
 move.l 0x64(%a0),%d0
 bsr swap32
 andi.l #63,%d0
 swap %d0
 move.l %d0,%d3
 move.l 0x60(%a0),%d0
 bsr swap32
 swap %d0
 andi.l #65535,%d0
 or.l %d3,%d0
 cmpi.l #(HDF_START+HDF_SECTORS+1023)/1024-1,%d0
 blo 8f
 move.l RCA(%a5),%d1
 moveq #7,%d0
 move.l #0x400,%d2
 bsr sd_command
 tst.l %d0
 bne 9f
 /* Default-speed card clock24MHz; no HS/UHS negotiation or voltage change. */
 lea SD,%a0
 move.l #0x301,%d0
 bsr swap32
 move.l %d0,(%a0)
 moveq #0,%d0
 bra 9f
8: moveq #-1,%d0
9: rts

crc_sector:
 moveq #-1,%d0
 move.w #511,%d2
1: moveq #0,%d1
 move.b (%a0)+,%d1
 eor.l %d1,%d0
 moveq #7,%d3
2: lsr.l #1,%d0
 bcc 3f
 eori.l #0xedb88320,%d0
3: dbra %d3,2b
 dbra %d2,1b
 not.l %d0
 rts
puts:
 movem.l %d0-%d2/%a0-%a1,-(%sp)
 lea UART,%a1
1: moveq #0,%d1
 move.b (%a0)+,%d1
 beq 4f
 move.l #100000,%d2
2: move.l 12(%a1),%d0
 btst #13,%d0 /* raw little-endian bit21 TX_FULL ->bit13 */
 beq 3f
 subq.l #1,%d2
 bne 2b
 bra 4f
3: move.l %d1,%d0
 bsr swap32
 move.l %d0,(%a1)
 bra 1b
4: movem.l (%sp)+,%d0-%d2/%a0-%a1
 rts
hex32:
 movem.l %d0-%d3/%a0,-(%sp)
 suba.l #12,%sp
 move.l %sp,%a0
 move.l %d0,%d2
 moveq #7,%d3
1: rol.l #4,%d2
 move.l %d2,%d0
 andi.b #15,%d0
 addi.b #48,%d0
 cmpi.b #57,%d0
 bls 2f
 addq.b #7,%d0
2: move.b %d0,(%a0)+
 dbra %d3,1b
 move.b #32,(%a0)+
 clr.b (%a0)
 move.l %sp,%a0
 bsr puts
 adda.l #12,%sp
 movem.l (%sp)+,%d0-%d3/%a0
 rts
 .balign 2
supported: .word 2,3,4,5,9,11,13,14,15,18,22,24,25,28,0x4000,0xc000,0xc001,0
inquiry: .byte 0,0,0,2,31,0,0,0
 .ascii "BANANAPI"; .ascii "M5 SD partition "; .ascii "0001"
expansion_name: .asciz "expansion.library"
ram_name: .asciz "M5 Fast RAM"
msg_init: .asciz "\r\n[SD] pure68k ROM init;64MiB real Fast RAM\r\n"
msg_card: .asciz "[SD] SDHC SRAM read PASS; MBR/HDF RDB match\r\n"
msg_ready: .asciz "[SD] m5-sd.device installed; PFS DH0/DH1 boot nodes ready\r\n"
msg_fail: .asciz "[SD] INIT FAILED; no boot nodes added\r\n"
msg_ioerror: .asciz "[SD] block IO failed\r\n"
msg_command: .asciz "[SD] command/status "
msg_mbr: .asciz "[SD] card MBR firstword/signature "
msg_crc: .asciz "[SD] HDF RDB CRC32 "
msg_binding: .asciz "[SD] binding ConfigDev/DiagArea "
newline: .asciz "\r\n"
 .balign 4
 .include "mounts.inc"
 .balign 4
fs_blob:
 .incbin "filesystem.bin"
 .balign 4096,0xff
