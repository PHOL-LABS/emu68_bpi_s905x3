"""Host checks for the M5 SD container, not hardware/CPU validation.

Run: python3 -B -m unittest discover -s tests -p test_m5_image.py
"""

from pathlib import Path
import struct
import sys
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-scripts"))
from make_m5_image import make_boot_script, make_image  # noqa: E402


class M5ImageTests(unittest.TestCase):
    def setUp(self):
        self.kernel = bytearray(64)
        struct.pack_into("<QQQ", self.kernel, 8, 0x80000, 32 << 20, 0xb)
        self.kernel[56:60] = b"ARM\x64"
        self.kernel.extend(bytes(range(256)) * 25)
        self.dtb = b"\xd0\x0d\xfe\xed" + bytes(36)
        self.bootloader = bytes(range(256)) * 20

    def test_fat_files_and_firmware_survive_packaging(self):
        image, _ = make_image(self.kernel, self.dtb, self.bootloader)
        self.assertEqual(image[:440], self.bootloader[:440])
        self.assertEqual(image[512:len(self.bootloader)], self.bootloader[512:])
        self.assertEqual(image[510:512], b"\x55\xaa")
        partition = struct.unpack_from("<I", image, 454)[0] * 512
        self.assertGreater(partition, len(self.bootloader))
        sector_bytes, cluster_sectors, reserved, copies, entries = struct.unpack_from("<HBHBH", image, partition + 11)
        fat_sectors = struct.unpack_from("<H", image, partition + 22)[0]
        fat_bytes = fat_sectors * sector_bytes
        fat = partition + reserved * sector_bytes
        self.assertEqual(image[fat:fat + fat_bytes], image[fat + fat_bytes:fat + 2 * fat_bytes])
        directory = fat + copies * fat_bytes
        data = directory + ((entries * 32 + sector_bytes - 1) // sector_bytes) * sector_bytes
        extracted = {}
        for offset in range(directory, directory + entries * 32, 32):
            if not image[offset]:
                break
            if image[offset + 11] & 0x08:
                continue  # Volume label, not a file.
            name = bytes(image[offset:offset + 8]).decode().rstrip() + "." + bytes(image[offset + 8:offset + 11]).decode().rstrip()
            cluster = struct.unpack_from("<H", image, offset + 26)[0]
            length = struct.unpack_from("<I", image, offset + 28)[0]
            content = bytearray()
            visited = set()
            while cluster < 0xfff8:
                self.assertGreaterEqual(cluster, 2)
                self.assertNotIn(cluster, visited, "FAT chain contains a cycle")
                visited.add(cluster)
                start = data + (cluster - 2) * cluster_sectors * sector_bytes
                content.extend(image[start:start + cluster_sectors * sector_bytes])
                cluster = struct.unpack_from("<H", image, fat + cluster * 2)[0]
            extracted[name] = content[:length]
        self.assertEqual(extracted["EMU68.IMG"], self.kernel)
        self.assertEqual(extracted["M5.DTB"], self.dtb)
        self.assertIn(b"booti ", extracted["BOOT.CMD"])
        self.assertNotEqual(extracted["JIT.HNK"], extracted["INTERP.HNK"])

    def test_script_has_valid_uboot_checksums(self):
        script = make_boot_script("echo test\n")
        magic, header_crc, _, size, _, _, data_crc = struct.unpack_from(">7I", script)
        self.assertEqual(magic, 0x27051956)
        header = bytearray(script[:64])
        header[4:8] = bytes(4)
        self.assertEqual(zlib.crc32(header), header_crc)
        self.assertEqual(zlib.crc32(script[64:]), data_crc)
        self.assertEqual(size, len(script) - 64)

    def test_cpu_checks_option_preserves_kernel_and_boot_handoff(self):
        _, files = make_image(self.kernel, self.dtb, self.bootloader, cpu_checks=True)
        self.assertEqual(files["EMU68.IMG"], self.kernel)
        self.assertEqual(files["M5.DTB"], self.dtb)
        self.assertIn(b"CPU checks - PiStorm header unused", files["BOOT.CMD"])
        self.assertIn(b'"${emu68_mode}" = "interpreter"', files["BOOT.CMD"])
        self.assertIn(b"booti ${kernel_addr_r} ${ramdisk_addr_r}:${initrd_size} ${fdt_addr_r}", files["BOOT.CMD"])
        for name in ("JIT.HNK", "INTERP.HNK"):
            payload = files[name]
            header, _, count, first, last, allocation, kind, length = struct.unpack_from(">8I", payload)
            self.assertEqual((header, count, first, last, kind), (0x3f3, 1, 0, 0, 0x3e9))
            self.assertEqual(allocation, length)
            self.assertEqual(len(payload), 32 + length * 4 + 4)
            self.assertEqual(struct.unpack_from(">I", payload, len(payload) - 4)[0], 0x3f2)
            self.assertGreater(length * 4, 2048)  # Exercise a payload spanning multiple FAT clusters.
        self.assertNotEqual(files["JIT.HNK"], files["INTERP.HNK"])

    def test_gpio_probe_requires_an_explicit_image_choice(self):
        _, files = make_image(self.kernel, self.dtb, self.bootloader, gpio_probe=True)
        self.assertEqual(files["EMU68.IMG"], self.kernel)
        self.assertIn(b"AO8 input probe - disconnect PiStorm", files["BOOT.CMD"])
        self.assertIn(b"AO8 input and weak pull-up", files["README.TXT"])
        self.assertNotEqual(files["JIT.HNK"], files["INTERP.HNK"])

    def test_rejects_combining_gpio_probe_with_cpu_checks(self):
        with self.assertRaisesRegex(ValueError, "not both"):
            make_image(self.kernel, self.dtb, self.bootloader, cpu_checks=True, gpio_probe=True)

    def test_loopback_is_explicit_and_preserves_the_kernel(self):
        _, files = make_image(self.kernel, self.dtb, self.bootloader, gpio_loopback=True)
        self.assertEqual(files["EMU68.IMG"], self.kernel)
        self.assertEqual(files["M5.DTB"], self.dtb)
        self.assertIn(b"X0-AO8 loopback v2 - disconnect PiStorm", files["BOOT.CMD"])
        self.assertIn(b"Remove the previous pin-12-to-ground resistor", files["README.TXT"])
        self.assertNotEqual(files["JIT.HNK"], files["INTERP.HNK"])

    def test_loopback_cannot_be_combined_with_other_tests(self):
        for other in ("gpio_probe", "cpu_checks"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, "Select one"):
                make_image(self.kernel, self.dtb, self.bootloader, gpio_loopback=True, **{other: True})

    def test_pistorm_input_probe_requires_explicit_selection(self):
        _, files = make_image(self.kernel, self.dtb, self.bootloader, pistorm_probe=True)
        self.assertEqual(files["EMU68.IMG"], self.kernel)
        self.assertEqual(files["M5.DTB"], self.dtb)
        self.assertIn(b"PiStorm TMS input probe - no bus clock", files["BOOT.CMD"])
        self.assertIn(b"M5 pin 12 -- 1 kOhm -- PiStorm RPi pin 18", files["README.TXT"])
        self.assertNotEqual(files["JIT.HNK"], files["INTERP.HNK"])

    def test_pistorm_probe_cannot_be_combined_with_other_tests(self):
        for other in ("gpio_probe", "gpio_loopback", "cpu_checks"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, "Select one"):
                make_image(self.kernel, self.dtb, self.bootloader, pistorm_probe=True, **{other: True})

    def test_straight_header_preflight_precedes_loading_and_preserves_kernel(self):
        _, files = make_image(self.kernel, self.dtb, self.bootloader, straight_header=True)
        self.assertEqual(files["EMU68.IMG"], self.kernel)
        self.assertEqual(files["M5.DTB"], self.dtb)
        script = files["BOOT.CMD"]
        self.assertIn(b"STRAIGHT HEADER v1 - INPUTS ONLY", script)
        self.assertLess(script.index(b"U-Boot INPUTS READY"), script.index(b"setenv kernel_addr_r"))
        self.assertIn(b"28 GPIOs become inputs before kernel loading", files["README.TXT"])
        self.assertNotEqual(files["JIT.HNK"], files["INTERP.HNK"])

    def test_straight_header_cannot_be_combined_with_other_tests(self):
        for other in ("gpio_probe", "gpio_loopback", "cpu_checks", "pistorm_probe"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, "Select one"):
                make_image(self.kernel, self.dtb, self.bootloader, straight_header=True, **{other: True})

    def test_clock_scope_profile_starts_off_and_preserves_kernel(self):
        _, files = make_image(self.kernel, self.dtb, self.bootloader, clock_probe=True)
        self.assertEqual(files["EMU68.IMG"], self.kernel)
        self.assertEqual(files["M5.DTB"], self.dtb)
        self.assertIn(b"PIN7 CLOCK SCOPE v2 - KEEP PICLK DISCONNECTED",files["BOOT.CMD"])
        self.assertLess(files["BOOT.CMD"].index(b"U-Boot INPUTS READY"),files["BOOT.CMD"].index(b"setenv kernel_addr_r"))
        self.assertIn(b"Boots clock OFF",files["README.TXT"])
        self.assertNotEqual(files["JIT.HNK"],files["INTERP.HNK"])

    def test_clock_scope_cannot_be_combined_with_other_tests(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,clock_probe=True,**{other:True})

    def test_mclk_scope_is_explicit_and_preserves_kernel_and_preflight(self):
        _,files = make_image(self.kernel,self.dtb,self.bootloader,mclk_probe=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertEqual(files["M5.DTB"],self.dtb)
        self.assertIn(b"MCLK1 SCOPE v3 - KEEP PICLK DISCONNECTED",files["BOOT.CMD"])
        self.assertLess(files["BOOT.CMD"].index(b"U-Boot INPUTS READY"),files["BOOT.CMD"].index(b"setenv kernel_addr_r"))
        self.assertIn(b"nominal 1/2/10MHz",files["README.TXT"])
        self.assertNotEqual(files["JIT.HNK"],files["INTERP.HNK"])

    def test_mclk_cannot_be_combined_with_other_profiles(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,mclk_probe=True,**{other:True})

    def test_cpld_clock_profile_has_explicit_connection_instructions_and_preflight(self):
        _,files = make_image(self.kernel,self.dtb,self.bootloader,cpld_clock=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertEqual(files["M5.DTB"],self.dtb)
        self.assertIn(b"CPLD CLOCK DELIVERY v1 - AMIGA DISCONNECTED",files["BOOT.CMD"])
        self.assertIn(b"KEEP WR RD TCK OPEN",files["BOOT.CMD"])
        self.assertLess(files["BOOT.CMD"].index(b"U-Boot INPUTS READY"),files["BOOT.CMD"].index(b"setenv kernel_addr_r"))
        self.assertIn(b"M5 p7 -- 100 Ohm temporary series link -- PiStorm RPi p7/PICLK",files["README.TXT"])
        self.assertNotIn(b"keep physical7 disconnected",files["README.TXT"])
        self.assertNotEqual(files["JIT.HNK"],files["INTERP.HNK"])

    def test_cpld_clock_cannot_be_combined_with_other_profiles(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe","mclk_probe"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,cpld_clock=True,**{other:True})

    def test_rejects_wrong_kernel_format(self):
        with self.assertRaisesRegex(ValueError, "AArch64"):
            make_image(bytes(64), self.dtb, self.bootloader)

    def test_status_read_profile_preserves_kernel_and_preflights_inputs(self):
        from m5_cpld_status import make_cpld_status
        _,files = make_image(self.kernel,self.dtb,self.bootloader,cpld_status=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertEqual(files["M5.DTB"],self.dtb)
        self.assertIn(b"CLASSIC STATUS READ v1 - AMIGA DISCONNECTED",files["BOOT.CMD"])
        self.assertIn(b"KEEP TCK OPEN - WR RD SERIES LINKS",files["BOOT.CMD"])
        self.assertNotIn(b"KEEP WR RD TCK OPEN",files["BOOT.CMD"])
        self.assertLess(files["BOOT.CMD"].index(b"U-Boot INPUTS READY"),files["BOOT.CMD"].index(b"setenv kernel_addr_r"))
        self.assertIn(b"p26 -- 1 kOhm -- WR26",files["README.TXT"])
        self.assertEqual(files["JIT.HNK"],make_cpld_status(True))
        self.assertEqual(files["INTERP.HNK"],make_cpld_status(False))

    def test_status_read_is_exclusive_with_every_prior_profile(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe","mclk_probe","cpld_clock"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,cpld_status=True,**{other:True})

    def test_rejects_wrong_endianness(self):
        struct.pack_into("<Q", self.kernel, 24, 0xa)
        with self.assertRaisesRegex(ValueError, "big-endian"):
            make_image(self.kernel, self.dtb, self.bootloader)

    def test_data_turnaround_image_reuses_preflight_kernel_and_explicit_payload(self):
        from m5_cpld_status import make_cpld_status
        _,files = make_image(self.kernel,self.dtb,self.bootloader,cpld_data=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertEqual(files["M5.DTB"],self.dtb)
        self.assertIn(b"CLASSIC DATA TURNAROUND v1 - AMIGA DISCONNECTED",files["BOOT.CMD"])
        self.assertLess(files["BOOT.CMD"].index(b"U-Boot INPUTS READY"),files["BOOT.CMD"].index(b"setenv kernel_addr_r"))
        self.assertIn(b"No new links",files["README.TXT"])
        self.assertIn(b"WR stays LOW",files["README.TXT"])
        self.assertEqual(files["JIT.HNK"],make_cpld_status(True,True))
        self.assertEqual(files["INTERP.HNK"],make_cpld_status(False,True))

    def test_data_turnaround_is_exclusive_with_every_prior_profile(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe","mclk_probe","cpld_clock","cpld_status"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,cpld_data=True,**{other:True})

    def test_rejects_bad_dtb(self):
        with self.assertRaisesRegex(ValueError, "DTB"):
            make_image(self.kernel, bytes(40), self.bootloader)

    def test_write_profile_preserves_kernel_and_explains_reset_command(self):
        from m5_cpld_status import make_cpld_status
        _,files = make_image(self.kernel,self.dtb,self.bootloader,cpld_write=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertEqual(files["M5.DTB"],self.dtb)
        self.assertIn(b"CLASSIC STATUS WRITE v1 - AMIGA DISCONNECTED",files["BOOT.CMD"])
        self.assertLess(files["BOOT.CMD"].index(b"U-Boot INPUTS READY"),files["BOOT.CMD"].index(b"setenv kernel_addr_r"))
        self.assertIn(b"w writes STATUS 0/2/0",files["README.TXT"])
        self.assertIn(b"ends STATUS=0 (asserted)",files["README.TXT"])
        self.assertIn(b"INCONCLUSIVE",files["README.TXT"])
        self.assertEqual(files["JIT.HNK"],make_cpld_status(True,status_write=True))
        self.assertEqual(files["INTERP.HNK"],make_cpld_status(False,status_write=True))

    def test_status_write_is_exclusive_with_every_prior_profile(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe","mclk_probe","cpld_clock","cpld_status","cpld_data"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,cpld_write=True,**{other:True})

    def test_rejects_bootloader_that_overlaps_partition(self):
        with self.assertRaisesRegex(ValueError, "bootloader"):
            make_image(self.kernel, self.dtb, bytes(16 << 20))

    def test_direct_clock_image_preserves_kernel_and_has_correct_profile_text(self):
        from m5_straight_header import make_straight_header
        _,files = make_image(self.kernel,self.dtb,self.bootloader,direct_clock=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertEqual(files["M5.DTB"],self.dtb)
        self.assertIn(b"DIRECT HEADER CLOCK v2 - AMIGA DISCONNECTED",files["BOOT.CMD"])
        self.assertIn(b"ALL GPIO INPUT, NO STROBES",files["BOOT.CMD"])
        self.assertNotIn(b"KEEP WR RD TCK OPEN",files["BOOT.CMD"])
        self.assertIn(b"1=10MHz 2=20MHz 3=25MHz 4=200MHz",files["README.TXT"])
        self.assertEqual(files["JIT.HNK"],make_straight_header(True,mclk_probe=True,cpld_clock=True,direct_clock=True))
        self.assertEqual(files["INTERP.HNK"],make_straight_header(False,mclk_probe=True,cpld_clock=True,direct_clock=True))

    def test_direct_clock_excludes_all_other_profiles(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe","mclk_probe","cpld_clock","cpld_status","cpld_data","cpld_write","cpld_checks"):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,direct_clock=True,**{other:True})

    def test_operating_checks_image_preserves_kernel_and_declares_reset_effect(self):
        from m5_cpld_status import make_cpld_status
        _,files = make_image(self.kernel,self.dtb,self.bootloader,cpld_checks=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertEqual(files["M5.DTB"],self.dtb)
        self.assertIn(b"CLASSIC 200MHz CHECKS v1",files["BOOT.CMD"])
        self.assertIn(b"DIRECT HEADER - JTAG INPUT",files["BOOT.CMD"])
        self.assertNotIn(b"KEEP TCK OPEN",files["BOOT.CMD"])
        self.assertIn(b"RESET/HALT asserted",files["README.TXT"])
        self.assertIn(b"hardware results pending",files["README.TXT"])
        for jit,name in ((True,"JIT.HNK"),(False,"INTERP.HNK")):
            self.assertEqual(files[name],make_cpld_status(jit,operating_checks=True))

    def test_operating_checks_excludes_all_other_profiles(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe","mclk_probe","cpld_clock","cpld_status","cpld_data","cpld_write","direct_clock","amiga_reset"):
            with self.subTest(other=other),self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,cpld_checks=True,**{other:True})

    def test_amiga_reset_image_declares_external_hold_and_never_uses_standalone_profile(self):
        from m5_cpld_status import make_cpld_status
        _,files=make_image(self.kernel,self.dtb,self.bootloader,amiga_reset=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertIn(b"AMIGA RESET HOLD v1 - EXTERNAL RESET HELD",files["BOOT.CMD"])
        self.assertNotIn(b"AMIGA DISCONNECTED",files["BOOT.CMD"])
        self.assertIn(b"Hold physical Amiga /RESET LOW",files["README.TXT"])
        self.assertIn(b"No STATUS2/reset release",files["README.TXT"])
        self.assertIn(b"installed hardware result pending",files["README.TXT"])
        for jit,name in ((True,"JIT.HNK"),(False,"INTERP.HNK")):
            self.assertEqual(files[name],make_cpld_status(jit,amiga_reset=True))

    def test_rom_image_has_automatic_reset_control_and_correct_payloads(self):
        from m5_cpld_status import make_cpld_status
        _,files=make_image(self.kernel,self.dtb,self.bootloader,rom_read=True)
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertIn(b"DIAGROM BUS TEST v1 - FIRMWARE RESET CONTROL",files["BOOT.CMD"])
        self.assertNotIn(b"EXTERNAL RESET HELD",files["BOOT.CMD"])
        self.assertIn(b"asserts RESET/HALT automatically",files["README.TXT"])
        self.assertIn(b"two real CIA OVL writes",files["README.TXT"])
        for jit,name in ((True,"JIT.HNK"),(False,"INTERP.HNK")):
            self.assertEqual(files[name],make_cpld_status(jit,rom_read=True))
        for other in ("amiga_reset","cpld_checks","cpu_checks","gpio_probe","cpld_write","direct_clock"):
            with self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,rom_read=True,**{other:True})

    def test_amiga_reset_excludes_every_other_profile(self):
        for other in ("gpio_probe","gpio_loopback","cpu_checks","pistorm_probe","straight_header","clock_probe","mclk_probe","cpld_clock","cpld_status","cpld_data","cpld_write","direct_clock","cpld_checks"):
            with self.subTest(other=other),self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,amiga_reset=True,**{other:True})

    def test_native_image_uses_kernel_console_without_HUNK_or_initrd(self):
        _,files=make_image(self.kernel,self.dtb,self.bootloader,native_bus=True)
        self.assertEqual(set(files),{"EMU68.IMG","M5.DTB","BOOT.CMD","BOOT.SCR","README.TXT","SHA256.TXT"})
        self.assertEqual(files["EMU68.IMG"],self.kernel)
        self.assertIn(b"NATIVE CLASSIC v1 - INSTALLED A2000",files["BOOT.CMD"])
        self.assertIn(b"booti ${kernel_addr_r} - ${fdt_addr_r}",files["BOOT.CMD"])
        self.assertIn(b"fdt set /emu68/defaults enable-interpreter",files["BOOT.CMD"])
        self.assertNotIn(b"initrd",files["BOOT.CMD"])
        self.assertIn(b"ALL HEADER INPUT, JTAG INPUT",files["BOOT.CMD"])
        self.assertIn(b"g=boot fitted ROM after PASS",files["README.TXT"])

    def test_native_profile_excludes_all_diagnostic_payloads(self):
        for flag in ("cpu_checks","gpio_probe","gpio_loopback","pistorm_probe","straight_header", "clock_probe", "mclk_probe", "cpld_clock", "cpld_status", "cpld_data", "cpld_write", "direct_clock", "cpld_checks", "amiga_reset", "rom_read"):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError,"Select one"):
                make_image(self.kernel,self.dtb,self.bootloader,native_bus=True,**{flag:True})


if __name__ == "__main__":
    unittest.main()
