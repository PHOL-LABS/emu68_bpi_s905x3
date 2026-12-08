# M5 SD boot v2: installed A2000 result

The established test setup is Banana Pi BPI-M5 with a custom classic
PiStorm2K/EPM240 in an Amiga2000, original68000 removed, direct40-pin
header and unchanged classic CPLD firmware. The image uses the supplied
Kickstart46.143 and HSTWB HDF, with ordinary68k m5-sd.device accessing
the real M5 SD controller, PFS DH0/DH1 and64MiB reserved real Fast RAM.

Codex-AI assisted the SD driver, boot mapping, image tooling, checks and
documentation and implementation. Testing was performed by me on a real machine. Image/HDF/Kickstart
contents are private and are not included here. Existing as-built
manifests are unchanged; this document records the subsequent result.

See `../../bananapi_m5_sd_boot.md` for architecture and reproduction.
