# M5 SD boot v2

This document records the diagnostic SD-v2 milestone. For the newer
automatic boot builds, compile-time diagnostic option, current image
recipes and evaluation instructions, use the
[release guide](bananapi_m5_release.md).

V7's installed-machine result is committed as `6e748f3`. Its image remains
unchanged. This AI-assisted SD boot implementation has a user-reported
installed A2000 result: Workbench and SysInfo run, and several demos
start. No benchmark scores, demo names or long-run stability results
were supplied.

## Hardware result and v2 correction

The v1 installed A2000/PiStorm2K capture (build
`b49566b257d9ae1186ced8744f0e750fee7b7aaa`) passed the full native bus
suite. The pure68k driver initialized the real SD controller, read the
card MBR signature `55aa`, and read the expected HDF RDB with CRC32
`3a2a05f3`. It reported successful DH0/DH1 boot-node registration. The
user saw the Kickstart insert-disk animation and reported a recoverable
alert `01000008 00006428`; Workbench did not boot.

The v1 assembly incorrectly called expansion.library vector `-126`
(`ReleaseConfigBinding`) instead of `-138` (`GetCurrentBinding`). This
releases the binding semaphore without obtaining the ConfigDev pointer,
consistent with the semaphore alert and the missing BootPoint board
association. The [Amiga NDK function-offset reference](https://amigadev.elowar.com/read/ADCD_2.1/Includes_and_Autodocs_2._guide/node0550.html)
defines these two distinct vectors. V2 corrects the call, validates that
the returned ConfigDev belongs to this ROM and has a copied DiagArea,
and logs both pointers. The binary verifier checks the actual linked
`jsr -138(a6)` instruction and rejects the erroneous call.

After receiving v2, the user reported on 2026-12-08: "It works, enters
few demos, works with workbench and SysInfo." This establishes a reported
Workbench boot and application execution on the existing BPI-M5/classic
PiStorm2K/EPM240/A2000 setup. No new UART capture or screenshot accompanied
this report, so the build association follows the delivered v2 artifact.
No numerical SysInfo performance or specific demo compatibility is claimed.

The original v1 and v2 images and their as-built manifests are preserved.
The v2 manifests' pending-hardware fields describe packaging-time state;
the later user report and host-check evidence are recorded in
`releases/m5-sd-boot-v2/`.
The v1 capture and the user's screen/alert observations are recorded in
`releases/m5-sd-boot-v1/`.

## Image contents and architecture

The private image combines the existing signed M5 U-Boot/FIP, Emu68 v7 bus
transport, the supplied Kickstart46.143 and an exact copy of `4gb.hdf`.
Kickstart is normalized from its word-swapped EPROM format and checked
with the Amiga end-around-carry checksum. The input files are read only.
The resulting image contains the user's OS/files and is not a public
release or a source-control artifact.

The M5 bootloader stays before16MiB; FAT stays at16MiB. The unchanged HDF
is appended at128MiB as an MBR type0x76 partition. This borrows the raw
partition convention from [hdf2emu68](https://github.com/PiStorm/hdf2emu68).
Its standard FAT-at1MiB layout would overlap the M5 signed bootloader, so
the converter is not run directly on this image.

`m5-sd.device` is ordinary68040 code accessing the real SM1 SD_EMMC_B
controller through the existing M5 MMIO mapping. It reinitializes an
SDHC/SDXC card, uses24MHz default-speed one-bit transfers and the
controller's SRAM, and implements512-byte read/write, geometry,
NSD/TD64 low-address operations and SCSI-direct block access. It does not
call ARM code or use an ARM file-backed disk device. SRAM transfers
avoid DDR DMA buffer/address/cache requirements for this first version.
This favors a simple bring-up path; faster SD modes can follow a working
hardware result. CPU/GPIO performance remains the v7 path.

The existing virtual ZIII boot-ROM mechanism loads this68k driver and
the existing Emu68 `68040.library`. The68k ROM adds64MiB of real reserved
M5 RAM at10000000-13FFFFFF with Exec `AddMemList`, installs the PFS
filesystem from the HDF's RDB into writable Amiga RAM, and adds DH0/DH1
boot nodes through expansion.library. For this test image, partition
mount data and the filesystem payload are generated from the supplied
HDF at build time. Rebuild the image after changing its partition layout;
this is not yet a general partition-discovery/HDToolBox release.

ARM changes are limited to boot-time read-only ROM mapping, reservation
and mapping of real Fast RAM, and the existing ZIII boot-ROM mapper.
The established ROM-overlay fault handler is reused through an EL1
virtual ROM alias; physical firmware memory at E00000 is never written.
CPU/JIT/exception/MMU implementations, core roles and CPLD firmware are
unchanged. There is no new guest control channel.

The hardware interface was checked against the provisioned U-Boot
`drivers/mmc/meson_gx_mmc.{c,h}` and Linux's
[Meson controller driver](https://github.com/torvalds/linux/blob/master/drivers/mmc/host/meson-gx-mmc.c).
Amiga boot/device behavior follows the existing
[Emu68-tools](https://github.com/michalsc/Emu68-tools-old) boot ROM and SD
driver. No new toolchain, SDK or build dependency is installed; the
68k source uses the existing GNU assembler/linker.

## First hardware test

For a card already flashed with v1, a full reflash is optional: replace
only `EMU68.IMG` on its FAT boot partition with
`build-m5/sd-boot-v2/Emu68.img`, safely eject, and follow steps2-4 below.
The DTB is byte-identical and the boot commands/HDF layout are unchanged.
The replacement kernel SHA256 is
`9e6b6397c426615ac933a42d1339eeabc4d0704f23499983a6a8eb5926c846d9`.
This leaves the existing HDF partition contents in place. The old FAT
`README.TXT` and `SHA256.TXT` describe v1 until a full image is flashed;
use the v2 kernel hash above for this single-file update.

1. Flash `build-m5/sd-boot-v2/emu68-bananapi-m5-sd-boot-v2.img` with
   Win32DiskImager onto a card at least as large as the image. Keep the
   working v7 image available separately.
2. Keep the fitted DiagROM and existing installed/direct-header setup.
   No manual reset jumper or wiring change is requested. Capture UART
   from startup at1152008N1.
3. Run `t` and require complete `NATIVE TESTS PASS`. These checks still
   exercise the fitted physical ROM and Amiga bus. Then enter **`k`**.
   `g/G` retain the old fitted-ROM behavior; they do not start SD boot.
4. Capture `[SD]` messages: file ROM mapping, ZIII ROM mapping, pure68k
   init and `binding ConfigDev/DiagArea` with two nonzero pointers, card
   MBR signature, HDF RDB CRC, driver installation and boot
   nodes. Report the native Amiga screen behavior as well. A controller
   failure reports command/status; a boot that never reaches the driver
   has no card-init result to claim.

Use the real Amiga RGB/composite display. M5 HDMI/RTG is not implemented.
The physical Amiga still has its actual Chip RAM/chipset; the UAE
configuration's extra Chip RAM or AGA cannot be supplied by this image.
For further Workbench testing, run SysInfo and the chosen demos. Record
the build ID, CPU/RAM results and demo names/settings. CPU-only scores
and chipset/SD performance describe different paths.

## Historical v2 build checks

The following recipe describes the v2 source state at commit `1b88a06`.
The current scripts select separate automatic/diagnostic output
directories; use the release guide when building the latest tree.
In the original provisioned WSL environment, v2 used POSIX input paths:

```sh
python3 build-scripts/build_sd_boot.py --hdf /path/to/4gb.hdf --kick /path/to/kick.a500a600a2000.46.143.bin
python3 build-scripts/verify_sd_boot.py
python3 -m unittest discover -s tests -p 'test_*.py' > build-m5/sd-boot-v2/python-tests.txt 2>&1
python3 build-scripts/package_sd_boot.py
```

The standard native target keeps `M5_SD_BOOT=OFF`. Only this private
candidate enables it, pointing `M5_SD_DATA_DIR` to the prepared blobs.
No input ROM or HDF binary belongs in Git. Host checks validate RDB
checksums/bounds/chains, Kickstart byte ordering/checksum, filesystem
hunks/relocations, the linked68k ROM layout and embedded inputs, unchanged
v7 CPU/bus sources, reserved-register ABI, vector offsets, the corrected
expansion.library GetCurrentBinding vector, FAT extraction
and the complete appended-HDF hash. They do not execute the SD driver on
hardware or establish a successful OS boot.
