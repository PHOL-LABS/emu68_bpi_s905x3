# M5 SD boot v2: installed A2000 result

On 2026-12-08, following delivery of the v2 kernel and full SD image, the
user reported: "It works, enters few demos, works with workbench and
SysInfo. Please commit current results."

The established test setup is Banana Pi BPI-M5 with a custom classic
PiStorm2K/EPM240 in an Amiga2000, original68000 removed, direct40-pin
header and unchanged classic CPLD firmware. The image uses the supplied
Kickstart46.143 and HSTWB HDF, with ordinary68k m5-sd.device accessing
the real M5 SD controller, PFS DH0/DH1 and64MiB reserved real Fast RAM.

The report confirms a Workbench boot and execution of SysInfo and some
demos. It does not provide SysInfo scores, demo names, a new UART capture,
a screenshot, storage throughput, a dedicated write/readback test or a
long-run stability result. The build association is to the v2 artifact
delivered immediately before the report; no fresh build-ID capture was
provided. Do not infer benchmarks or general compatibility from this run.

Artifacts (private binaries remain outside Git):

- Build ID: `0fdd2cc2478d16085fd8df123a3737c5555f4558`
- Kernel SHA256: `9e6b6397c426615ac933a42d1339eeabc4d0704f23499983a6a8eb5926c846d9`
- Full image: `emu68-bananapi-m5-sd-boot-v2.img`,3934217728bytes
- Image SHA256: `f1dca693202e118e0bba0e1768d9a23e5e6f10b9f3fe5b0f1b0e21640889c352`

V2 corrects the GetCurrentBinding library vector from-126 to-138 and
validates the ConfigDev/DiagArea before mounting. V1's capture and
recoverable semaphore alert remain documented separately.

Recorded host evidence from the delivered build:

- `python-tests.txt`:144tests PASS.
- `sd-host-checks.json`: linked68k vector correction, resolved ROM
  relocations, embedded payloads, reserved-register ABI,16exception-vector
  offsets and unchanged v7 CPU/MMU/bus sources checked. Its SD hardware
  field intentionally describes the earlier host-verification state.
- `image-host-checks.txt`: FAT check and six file extractions PASS;
  original HDF and appended partition hashes match.
- Image SHA256 also matched an independent Windows Get-FileHash run.

AI assisted the SD driver, boot mapping, image tooling, checks and
documentation. The user performed the hardware run. Image/HDF/Kickstart
contents are private and are not included here. Existing as-built
manifests are unchanged; this document records the subsequent result.

See `../../bananapi_m5_sd_boot.md` for architecture and reproduction.
