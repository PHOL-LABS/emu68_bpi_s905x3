"""Validate RDB input bounds/checksums and ordinary68k filesystem relocation."""
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
import hashlib
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'build-scripts'))
from make_m5_image import write_image, write_fat_update, IMAGE_SIZE

spec=importlib.util.spec_from_file_location('m5_sd_prepare',Path(__file__).resolve().parents[1]/'build-scripts/m5_sd_prepare.py')
sd=importlib.util.module_from_spec(spec)
spec.loader.exec_module(sd)


def longs(*values):
    return struct.pack('>'+'I'*len(values),*values)


class SdInputTests(unittest.TestCase):
    def kick(self):
        data=bytearray(512*1024)
        data[:8]=longs(0x11144ef9,0x00f800d2)
        struct.pack_into('>I',data,len(data)-4,0xffffffff-0x120c4fcb)
        return bytes(data)

    def test_kick_normal_and_word_swapped_are_identical(self):
        data=self.kick()
        self.assertEqual(sd.normalize_kick(data),data)
        swapped=bytes(v for pair in zip(data[1::2],data[::2]) for v in pair)
        self.assertEqual(sd.normalize_kick(swapped),data)

    def test_bad_kick_checksum_and_size_are_rejected(self):
        data=bytearray(self.kick());data[100]=1
        for item in (data,data[:100]):
            with self.assertRaises(ValueError):sd.normalize_kick(item)

    def test_single_hunk_relocation_and_zero_bss(self):
        data=longs(1011,0,2,0,1,2,3,1001,2,0x4e750000,4,
                   1004,1,1,4,0,1010,1003,3,1010)
        flat,links,relocs=sd.flatten_hunk(data)
        self.assertEqual(links,[4]);self.assertEqual(relocs,[12])
        self.assertEqual(sd.u32(flat,12),28)
        self.assertEqual(flat[24:],bytes(12))
        for base in (0x10000000,0x12345000,0x13f00000):
            relocated=bytearray(flat)
            for at in links:struct.pack_into('>I',relocated,at,sd.u32(flat,at)+(base>>2))
            for at in relocs:struct.pack_into('>I',relocated,at,sd.u32(flat,at)+base)
            self.assertEqual(sd.u32(relocated,4)<<2,base+20)
            self.assertEqual(sd.u32(relocated,12),base+28)

    def test_bad_hunk_offsets_targets_and_truncation_are_rejected(self):
        good=longs(1011,0,1,0,0,1,1001,1,0,1004,1,0,0,0,1010)
        for item in (good[:20],good[:-4],good[:44]+longs(1)+good[48:],
                     good[:48]+longs(4)+good[52:]):
            with self.assertRaises(ValueError):sd.flatten_hunk(item)

    def image(self):
        data=bytearray(2048*512)
        def block(lba,magic,fields):
            b=bytearray(512);b[:4]=magic;struct.pack_into('>I',b,4,128)
            for offset,value in fields.items():struct.pack_into('>I',b,offset,value)
            if magic==b'PART':b[36:40]=b'\x03DH0'
            struct.pack_into('>I',b,8,(-sum(struct.unpack('>128I',b))) & 0xffffffff)
            data[lba*512:(lba+1)*512]=b
        block(0,b'RDSK',{16:512,28:1,32:2})
        env=[16,128,0,1,1,32,2,0,0,1,62,20,0,0x1fe00,0x7ffffffe,0,0x50445303,0,0,0]
        block(1,b'PART',{16:0xffffffff,20:1,**{128+4*i:v for i,v in enumerate(env)}})
        block(2,b'FSHD',{16:0xffffffff,32:0x50445303,36:0x130002,72:3})
        hunk=longs(1011,0,1,0,0,1,1001,1,0x4e750000,1010)
        block(3,b'LSEG',{16:0xffffffff,**{20+4*i:v[0] for i,v in enumerate(struct.iter_unpack('>I',hunk))}})
        return data

    def read(self,data):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'disk.hdf';path.write_bytes(data)
            return sd.read_rdb(path)

    def test_valid_rdb_filesystem_and_partition(self):
        _,parts,fs=self.read(self.image())
        self.assertEqual(parts[0]['name'],'DH0')
        self.assertEqual(fs[0x50445303]['version'],0x130002)
        self.assertEqual(len(sd.flatten_hunk(fs[0x50445303]['data'])[0]),12)

    def test_corrupt_checksum_and_out_of_bounds_pointer(self):
        data=self.image();data[100]=1
        with self.assertRaises(ValueError):self.read(data)
        data=self.image();struct.pack_into('>I',data,28,0x200000)
        struct.pack_into('>I',data,8,0)
        struct.pack_into('>I',data,8,(-sum(struct.unpack_from('>128I',data))) & 0xffffffff)
        with self.assertRaises(ValueError):self.read(data)

    def test_cyclic_partition_chain(self):
        data=self.image();struct.pack_into('>I',data,512+16,1)
        struct.pack_into('>I',data,512+8,0)
        struct.pack_into('>I',data,512+8,(-sum(struct.unpack_from('>128I',data,512))) & 0xffffffff)
        with self.assertRaises(ValueError):self.read(data)

    def test_raw_partition_packaging_preserves_hdf_and_refuses_overwrite(self):
        original=self.image()
        with tempfile.TemporaryDirectory() as d:
            hdf=Path(d)/'disk.hdf';hdf.write_bytes(original)
            output=Path(d)/'sd.img'
            digest=write_image(output,bytes(IMAGE_SIZE),hdf)
            with output.open('rb') as stream:
                header=stream.read(512)
                self.assertEqual(header[466],0x76)
                self.assertEqual(struct.unpack_from('<II',header,470),(IMAGE_SIZE//512,len(original)//512))
                stream.seek(IMAGE_SIZE)
                self.assertEqual(stream.read(),original)
                stream.seek(0)
                self.assertEqual(hashlib.file_digest(stream,'sha256').hexdigest(),digest)
            with self.assertRaises(FileExistsError):write_image(output,bytes(IMAGE_SIZE),hdf)
            self.assertEqual(hdf.read_bytes(),original)

    def test_invalid_hdf_is_rejected_before_output_creation(self):
        data=self.image();data[100]^=1
        with tempfile.TemporaryDirectory() as d:
            hdf=Path(d)/'bad.hdf';hdf.write_bytes(data)
            output=Path(d)/'sd.img'
            with self.assertRaises(ValueError):write_image(output,bytes(IMAGE_SIZE),hdf)
            self.assertFalse(output.exists())

    def test_fat_update_zip_contains_exact_boot_files_and_refuses_overwrite(self):
        import zipfile
        files={'EMU68.IMG':b'kernel','M5.DTB':b'dtb','BOOT.SCR':b'boot'}
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/'update.zip'
            digest=write_fat_update(output,files)
            with zipfile.ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(set(archive.namelist()),set(files))
                for name,data in files.items():self.assertEqual(archive.read(name),data)
            self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(),digest)
            with self.assertRaises(FileExistsError):write_fat_update(output,files)


if __name__=='__main__':unittest.main()
