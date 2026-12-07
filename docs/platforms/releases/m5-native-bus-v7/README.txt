Emu68 M5 native classic native-bus-v7. AI-assisted; new kernel hardware results PENDING.
Flash emu68-bananapi-m5-native-bus-v7.img (128MiB raw) with Win32DiskImager.
Existing installed A2000/direct40pin setup; original68000 REMOVED. User-managed power.
No manual reset jumper; firmware asserts STATUS0 before READY, earlier firmware interval not controlled.
t=full ROM/RAM/address/width/abort/DMA/IPL/CIA/video/reset tests. Allow several minutes.
v3: b=focused8 rounds/16blits+RAM restore; send full BD audit. b does not unlock g; full t still required.
v4: p=read timing (invalidates PASS); after full t use G=verified cached512KiB ROM, g=physical-ROM baseline.
v7: no fixed waits; checks/statistics OFF; one WR-high store then one WR-low store.
No f/c/o/v profiles: compile-time options only. Capture p, then b, then full t, then G.
TXN polling remains mandatory and is unbounded by default; failed transport may hang/corrupt data.
V5 initializes cold state once with DMA-off programming and a one-word A-only job; no destination DMA; no retry.
Require NATIVE TESTS PASS and visually confirm red/green/blue/white/black on Amiga display.
Then g=try fitted DiagROM through existing68k runtime on SAME image. JIT default; interpreter via U-Boot emu68_mode.
After g, pre-boot UART commands end. Send full UART capture and screen observation.
On FAIL/STOP, save log and power OFF; scratch may be changed and a stalled CPLD cycle may persist.
M5 HDMI RTG/SD drivers/Fast RAM injection not implemented. Use native Amiga RGB/composite.
CPLD unchanged; nominal200MHz; no new waveform or timing claims.
137 Python tests and native C model/sanitizers/ABI/vector/RPi preservation/image/source checks passed.
Read bananapi_m5_native_bus.md; reference DiagROM CRC850209CD; no ROM binary included.
BuildID 939f1b00651f15882e12da4d0e0abe5c20d03c23
U-Boot/FIP sources/licenses retained in ../release. Native source snapshot and recipes included.
