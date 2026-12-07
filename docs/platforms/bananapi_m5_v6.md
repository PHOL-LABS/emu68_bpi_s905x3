# M5 v6: GPIO transaction overhead

The user supplied a combined capture with earlier v4 failures followed by
one v5 run. The v5 build ID is `cf26b27b7f9a3c9052a1546350c1b688e3d6340d`.
Its cold A-only initialization reports error=0 from initial BUSY=1, the
16-blit repeat restores RAM, the full hardware suite passes, and uppercase
`G` verifies the mapped fitted ROM at CRC `850209cd`. JITCTRL `00000080`
has the interpreter bit clear. The user reports it operates but is still
very slow; no elapsed menu time or independent video capture is provided.

## Actual v5 measurements

| Probe | Default 2 us packet guard | 500 ns packet guard |
| --- | ---: | ---: |
| 4096 physical ROM words | 120097 us | 83061 us |
| 4096 physical Chip RAM words | 120094 us | 83079 us |
| 1024 DMACONR reads | 29816 us | 20558 us |

ROM latency calculated from the captured durations is 29.3 versus 20.3 us
per word, a 30.8% latency reduction. The faster ROM-read loop transfers
about 98.6 kB/s, including its loop/checksum work. These are bus probes,
not guest CPU benchmarks. ROM copy takes 5335658 us once; mapped CRC takes
9400 us. The ROM shadow is active, so its absence does not explain the
remaining slowness. Chip RAM and custom-chip accesses still pay the real
GPIO transaction cost, with no Fast RAM board in this target yet.

## Next image and run

Flash `build-m5/native-bus-v6/emu68-bananapi-m5-native-bus-v6.img` with
Win32DiskImager. Keep the existing direct-header installed A2000 setup,
original 68000 removed, dedicated UART and real Amiga video. No wiring
change or manual reset jumper is requested. Require `Console v6`.

1. Send `f`, then `p` for the previously tested 500 ns timing with the
   ordinary GPIO path. Capture all `[BM]` output.
2. Send `o`, then `p` to measure the new GPIO path with the same timing.
   Compare both duration and GPIO read/write operation counts. `v`
   restores the per-write verified path. `c` restores 2 us packet timing.
3. Send `b` and require all 16 actual blits and restored RAM. Then send
   `t` and require the complete suite PASS, including the screen test.
4. Send uppercase `G`; retain `[RS]` and the remaining UART output. Report
   elapsed time to the DiagROM menu and whether its menu/tests respond faster.

`b`, `p`, `f`, `c`, `o`, `v` and `a` invalidate the full-test gate.
Changing a profile requires another full `t` before either ROM boot mode.
On FAIL/STOP, retain the log and power off before retrying. The new profile
is optional and **has not been validated on hardware**. No maximum-speed
claim is made. Default startup retains per-write verification and 2 us.

## Implementation and limits

The `o` profile reads the actual three GPIO direction/output pairs when
enabled at an idle boundary, then maintains their latches in CPU0-owned
state. It writes changed values without a separate register readback for
each update. Direction stays output between write packets while RD/WR
are low; all data pins are released before RD is asserted. Packet data
is still sampled from the actual input pads and compared before WR.

Both profiles retain the selected setup/WR guards, 2 us read settling and
post-TXN bus release, existing MMIO barriers, TXN-start/completion checks,
bounded timeout and no retry after a transport error. No faster clock is
selected. Every 256 bus/status operations, `o` compares the actual owned
latch/direction bits with its saved values. Audits also run on profile
changes, full-suite PASS and runtime entry; audit divergence stops. Error
cleanup disables caching and uses actual register reads.

The assumption is exclusive CPU0 ownership of these GPIO writes. CPU2
only samples inputs. No other driver/core may modify these registers
while `o` is active. Periodic audit is not immediate write verification;
it can detect divergence after earlier cycles. Packet input and TXN checks
cover additional failures but do not prove physical timing margins.
Retaining directions also needs the next hardware test for contention or
unexpected CPLD behavior. The full RAM/lane/DMA suite remains required.

Host regressions exercise all four combinations of timing and GPIO paths,
all data lanes, byte/odd/wide/wrap ordering, IPL, explicit/periodic audit
faults, failed output writes, missing TXN and bounded timeout/frozen timer
cleanup. A separate 512-read model comparison checks fewer GPIO reads and
writes; this is an operation count, not a physical speed measurement.
The recorded normal/sanitized model counts for 512 words are 35836 GPIO
reads and 12284 writes on the verified path, versus 6668 reads and 9212
writes on `o`. This removes about 67% of modeled MMIO operations; actual
board speed still requires the paired benchmark.

V5 cold initialization, CPU/JIT engines, exception handling, MMU code,
core roles, cached-ROM implementation and CPLD firmware are retained.
No Chip RAM cache/shadow is introduced: DMA still operates on real RAM.

## Build

Use the existing local tool/source cache:

```sh
python3 build-scripts/build_native_bus.py --release native-bus-v6
python3 -m unittest discover -s tests -p 'test_*.py' > build-m5/native-bus-v6/python-tests.txt 2>&1
python3 build-scripts/verify_native_bus.py --release native-bus-v6
python3 build-scripts/package_native_bus.py --release native-bus-v6
```

The release keeps the original combined UART capture and a structured v5
observation alongside exact source, tests, image checks and hashes. Earlier
release images/manifests remain unchanged.
