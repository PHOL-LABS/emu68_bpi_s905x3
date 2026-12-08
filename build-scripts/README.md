# Building with docker made easy

The current [M5 evaluation release guide](../docs/platforms/bananapi_m5_release.md)
documents automatic boot, optional `M5_DIAGNOSTICS`, clean-checkout SD
input preparation and image flashing. `build_sd_boot.py --prepare-only`
and `make_m5_image.py --native-bus [--hdf ...]` are the portable path;
`--fat-update` creates a ZIP for an existing card. The workspace-only
`package_sd_boot.py`/`verify_sd_boot.py` preserve the historical SD-v2
recipe; use `verify_m5_release.py` for the newer build configurations.

For Banana Pi M5 bare-metal build, SD packaging and hardware-test details,
see [the platform guide](../docs/platforms/bananapi_m5.md) and
[native classic PiStorm guide](../docs/platforms/bananapi_m5_native_bus.md).
`build_native_bus.py`, `verify_native_bus.py` and `package_native_bus.py`
preserve the existing workspace release recipes. They use the provisioned
WSL tools and source archives under `build-m5/`; use the guides' standalone
CMake/image commands when building without that local cache.

## Parameters
```bash
$ ./build-with-docker -h
Helper script to build Emu68 with docker

Syntax: build-with-docker [-t|v|c|b|h]
Options:
-t		Sets which Emu68 target to build (raspi|raspi64|pbpro|rockpro64|virt).
-v		Sets which Emu68 variant to build (none|pistorm).
-c		Cleans build directory before building.
-b		Builds example programs to run in Emu68.
-h		Print this Help.
```

## Build
```bash
$ mkdir <PATH-TO-EMU68-DIR>/build
$ cd <PATH-TO-EMU68-DIR>/build
$ ../build-scripts/build-with-docker -t raspi64 -v pistorm -c
```

## Run in QEMU
```bash
qemu-system-aarch64 -M raspi3 -kernel ./Emu68.img -dtb ./firmware/bcm2710-rpi-3-b.dtb -serial stdio -initrd ./SysInfo -append "enable_cache" -accel tcg,tb-size=64
```
