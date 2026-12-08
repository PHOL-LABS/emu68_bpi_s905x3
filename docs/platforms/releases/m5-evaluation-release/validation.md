# M5 automatic boot and diagnostic build preparation

Prepared on 2026-12-08 with AI assistance for boot selection, diagnostic
gating, packaging, tests and documentation. These new boot selections
have not yet been run on the board. The prior SD-v2 user report of
Workbench, SysInfo and some demos remains the hardware baseline.

Three linked configurations passed verification:

| Configuration | Diagnostics | SD boot | Build ID |
| --- | --- | --- | --- |
| Fitted-ROM automatic boot | OFF | OFF | `7bf09429f151f0a773aa9008c324a850604a641e` |
| Embedded Kickstart/SD automatic boot | OFF | ON | `f01bb29d600c954fa2fa695e610c9fa5aa72eba7` |
| Interactive diagnostics with SD boot | ON | ON | `15b5172ffa5577c3791c6d86546162dbed7dea30` |

The corresponding `*-host-checks.json` files record the linked-binary
checks. Normal builds omit the console, test functions and scratch
buffers; diagnostic builds retain the console. The actual startup
disassembly was inspected: normal builds select their ROM mode, pulse
reset and enter runtime preparation without a UART-input wait. The
cold-start blitter initialization remains in all three configurations.

The checked CPU/MMU/exception and native bus source files are byte-identical
to SD-v2. All 16 exception-vector offsets are preserved; the checked hot
GPIO functions have no calls, DSB or counter reads, and byte paths have
no stack accesses. Both SD configurations embed the same 68k SD ROM and
normalized Kickstart bytes as the working SD-v2 build.

`python-tests.txt` records 147 passing tests, including the new raw-HDF
partition preservation/overwrite-rejection and FAT-update ZIP checks.
A fresh CMake configuration of the root checkout, without using the
workspace source archive or specifying any M5 options, also confirmed
that `M5_DIAGNOSTICS`, `M5_SD_BOOT`, `M5_BUS_CHECKS` and `M5_BUS_STATS`
all default to OFF. This was a configure check; the three linked builds
were checked separately.

`evaluation-artifacts.json` records actual artifact sizes and hashes.
The ROM-free image passed FAT inspection and six independent mcopy
extractions. Both private SD update ZIPs passed ZIP CRC, exact kernel/DTB
and per-file SHA256 checks. All three use identical boot scripts.
Sources matched the copies used by each compiled build. No firmware,
clock-rate or performance claims were added by these host checks.

The ROM-free image is suitable for the fitted-ROM evaluation path. The SD
ZIPs include private embedded Kickstart data and are not public release
assets. No ROM/HDF/image binaries are committed. Existing v1/v2 images,
manifests and hardware records are preserved.

See [evaluation and image instructions](../../bananapi_m5_release.md).
