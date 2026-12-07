# Installed A2000: first pure68k SD candidate

This is AI-assisted implementation and capture analysis. The user ran
the hardware test on Banana Pi BPI-M5, custom classic PiStorm2K/EPM240,
and Amiga2000, with the original68000 removed and direct40-pin header.

Image: `emu68-bananapi-m5-sd-boot-v1.img`

Build ID: `b49566b257d9ae1186ced8744f0e750fee7b7aaa`

Image SHA256: `a6c7d52a705bb73b91296022b7c179153321687339bfcf0df1d28909c2a3b04c`

`uart.txt` is an unchanged copy of the user's serial attachment, SHA256
`19c40b782bc6639f942975b8d99b64265330a6056e0cd2c6c529199bcd667dcd`.
It shows:

- Full native tests PASS, including two physical-ROM reads with CRC32
  `850209cd`, RAM widths/MMU fault accesses, blitter fill/copy, IPL and CIA.
- File Kickstart mapping, existing ZIII boot-ROM mapping at `40000000`,
  and execution of the pure68k SD ROM and existing68040.library.
- Card MBR signature `55aa`, HDF RDB CRC32 `3a2a05f3`, real-controller
  SRAM read PASS and reported DH0/DH1 boot-node registration.

In follow-up messages, the user confirmed the native display showed the
Kickstart insert-disk animation and reported a recoverable alert
`01000008 00006428` during boot. These screen observations are not present
in the UART capture. Workbench, filesystem activity, SD writes and
SysInfo/demo performance are not established by this run.

Source review found that v1 used expansion.library vector -126
(ReleaseConfigBinding) instead of -138 (GetCurrentBinding). V2 fixes this
specific ABI error and validates the returned ConfigDev/DiagArea. The
original v1 artifact remains unchanged; a v2 hardware result is pending.
