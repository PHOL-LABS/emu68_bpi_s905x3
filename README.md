# Emu68
M68K emulation for ARM

## Banana Pi BPI-M5 evaluation port

This branch adds a bare-metal AArch64 port for the **BPI-M5 (S905X3)** and
**classic PiStorm/PiStorm2K with EPM240**. On an Amiga2000, Workbench, SysInfo and several demos are running from the M5 SD card.
The existing 68k CPU implementation and classic CPLD firmware are retained.
See commit history and particularly the folder docs\platforms\releases for more information on how the AI-assisted development was done. 

Normal builds boot automatically: an SD build starts its embedded
Kickstart and HDF through a pure68k hardware driver; a ROM-only build
starts the fitted Amiga ROM. Hardware diagnostics are compiled out by
default; build with `-DM5_DIAGNOSTICS=ON` to retain the UART test console.

To evaluate:

1. Prepare an SD image with the M5 signed bootloader and matching Emu68/DTB.
   SD boot requires your own supported Kickstart and RDB/HDF inputs.
2. Flash the raw `.img` using Win32DiskImager or another image writer;
   use the existing validated board wiring/power arrangement.
3. Power on and use the Amiga's native video. No serial commands are
   required in the default build; optional UART is 115200 8N1.
4. Record SysInfo scores, exact demo names, ROM version and the build ID.
   The test console is available in a separate diagnostic build.

This is an evaluation port: M5 HDMI/RTG, USB and networking drivers are
not implemented; PiStorm32/PiStorm32-lite are not supported by this M5
backend. The SD mount layout is prepared from the supplied HDF at build
time. 

### Photos from the Amiga 2000 hardware tests

The following photos document the BPI-M5 port operating with the custom
classic PiStorm2K (EPM240) in an Amiga 2000. Screen output uses the
Amiga's native video. Click a photo to view it at full size.

| BPI-M5 and PiStorm2K installed in the Amiga 2000 | Kickstart 3.1.4 (46.143) insert-disk screen |
| --- | --- |
| [<img src="images/bpi2.jpg" alt="BPI-M5 mounted on PiStorm2K inside the Amiga 2000" height="260">](images/bpi2.jpg) | [<img src="images/bpi1.jpg" alt="Kickstart 3.1.4 insert-disk screen on the test monitor" height="260">](images/bpi1.jpg) |

| SysInfo 4.0 running on the test machine | Demo output on the test machine |
| --- | --- |
| [<img src="images/bpi3.jpg" alt="SysInfo 4.0 displaying system information and speed-test results" height="260">](images/bpi3.jpg) | [<img src="images/bpi4.jpg" alt="Amiga demo graphics displayed during the BPI-M5 hardware tests" height="260">](images/bpi4.jpg) |

### Make an SD image from an HDF and Kickstart

Run the following from this checkout on **Linux or Windows WSL2**, with
the existing GCC15 AArch64/PowerPC toolchains, m68k GNU binutils, CMake,
Ninja, dtc, gzip and Python 3.11 or newer available. See the [toolchain and signed
M5 bootloader instructions](docs/platforms/bananapi_m5_release.md#build-from-a-source-checkout).
On WSL, a Windows path such as `C:\Amiga\disk.hdf` is `/mnt/c/Amiga/disk.hdf`.
Supply your own 512 KiB Kickstart and supported RDB/HDF smaller than 4 GiB:

```sh
git submodule update --init external/libdeflate external/capstone
python3 build-scripts/build_sd_boot.py --prepare-only \
  --hdf /path/to/disk.hdf --kick /path/to/kickstart.bin
cmake -S . -B build-m5/eval-sd -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=toolchains/aarch64-linux-gnu.cmake \
  -DTARGET=bananapi-m5 -DVARIANT=pistorm-classic \
  -DM5_SD_BOOT=ON -DM5_SD_DATA_DIR="$PWD/build-m5/sd-release"
cmake --build build-m5/eval-sd
python3 build-scripts/make_m5_image.py --native-bus \
  --kernel build-m5/eval-sd/Emu68.img \
  --dtb build-m5/eval-sd/emu68-bananapi-m5.dtb \
  --bootloader /path/to/u-boot.bin.sd.bin \
  --hdf /path/to/disk.hdf --output /path/to/emu68-m5.img
```

Use the **same HDF** for both commands. The bootloader must be signed for
the BPI-M5. These commands create a raw `.img`, preserving the original
input files, and print its SHA256. Use a card large enough for the image
(8 GB or larger for the exercised HDF). The image includes private ROM/OS
content and is not a public redistribution artifact.

**Windows:** open the `.img` in Win32DiskImager, select the SD card's
drive letter, choose **Write**, then safely eject. If building in WSL,
put the output under `/mnt/c/...` to access it from Windows.

**Linux:** identify the SD card with `lsblk -o NAME,SIZE,MODEL,MOUNTPOINTS`,
unmount its mounted partitions, and write the image to the whole card:

```sh
sudo dd if=/path/to/emu68-m5.img of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

Replace `/dev/sdX` with the actual SD device (for example `/dev/mmcblk0`),
checking its identity carefully: writing the image replaces that card's
contents. Reinsert it into the M5; the default build boots automatically.



# Building instructions

In order to build Emu68 several tools are necessary. The first one is of course git, which will be used to clone the repository. Further, cmake will be used to configure the build. Firmware, if required, will be downloaded by cmake during project configure phase, here, either curl or wget will be used. Finally, aarch64 or aarch32 toolchain will be necessary.

## Building on Ubuntu

Make sure your package repository is up to date

```bash
sudo apt-get update
```

Subsequently install the ``build-essential`` package as well as cross-compiler

```bash
sudo apt-get install build-essential gcc-aarch64-linux-gnu g++-aarch64-linux-gnu
```

After the compiler is fetched we are almost done. Almost. The AArch64 architecture allows bi-endian operation, but the majority of the world is focusing on little-endian format as the native one. The cross-compiler provided by Ubuntu is not an exception and it defaults to little-endian systems. Furthermore, it lacks one big-endian relevant header which will need to be fixed now

```bash
sudo cp /usr/aarch64-linux-gnu/include/gnu/stubs-lp64.h /usr/aarch64-linux-gnu/include/gnu/stubs-lp64_be.h
```

One might wonder how it could work if a little-endian header is taken for the big-endian target. Well, in this case it is fully possible - this file is almost empty. At this point everything is configured properly and building of Emu68 can start. First, clone the repository

```bash
git clone https://github.com/michalsc/Emu68.git
```

After entering the ``Emu68`` directory created by git, one need to pull the submodules

```bash
git submodule update --init --recursive
```

Now, create build directory and install directory, enter the build directory

```bash
mkdir build install
cd build
```

Finally, configure the cmake project

```bash
cmake .. -DCMAKE_INSTALL_PREFIX=../install -DTARGET=raspi64 -DVARIANT=pistorm \
				 -DCMAKE_TOOLCHAIN_FILE=../toolchains/aarch64-linux-gnu.cmake
```

In this example a 64-bit RaspberryPi build is selected with a PiStorm variant. Should you prefer a version of Emu68 which works in bare metal on Raspberry, but does not require PiStorm board, remove the ``-DVARIANT=pistorm`` from this line. If you prefer to not use the toolchain file, you need to specify your preferred compiler by yourself, e.g.

```bash
CC=aarch64-linux-gcc-10 CXX=aarch64-linux-g++-10 cmake .. -DCMAKE_INSTALL_PREFIX=../install \
         -DTARGET=raspi64 -DVARIANT=pistorm
```

During configuration process cmake will fetch the most recent RaspberryPi firmware by itself. After the configuration is completed, start building process and finally install the compiled files to previously created ``install`` directory

```bash
make && make install
```

Now, build process is completed. Copy the contents of the install directory onto FAT32 or FAT16 formatted SD card. Your Emu68 build is completed.
