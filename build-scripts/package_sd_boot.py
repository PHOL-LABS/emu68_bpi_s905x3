"""Create a private Win32DiskImager candidate; never write a physical device.

Retain the M5 signed FIP and16MiB FAT placement. Append the original HDF as
an MBR0x76 raw partition, not a file-backed ARM device. Contains user data.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from make_m5_image import make_image
from m5_sd_prepare import HDF_START

root=Path(__file__).resolve().parents[1]
out=root/'build-m5/sd-boot-v2'
tools=root/'build-m5/deps/tools/usr'
env=dict(os.environ,PATH=str(tools/'bin')+':'+str(tools/'sbin')+':/usr/bin:/bin',
         LD_LIBRARY_PATH=str(tools/'lib/x86_64-linux-gnu'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def package():
    report=json.loads((out/'input-report.json').read_text())
    hdf=Path(report['hdf'])
    assert hdf.stat().st_size==report['hdf_size']
    assert file_sha(Path(report['kick_source']))==report['kick_source_sha256']
    with hdf.open('rb') as stream:assert sha(stream.read(512))==report['rdb_sha256']
    kernel=(out/'Emu68.img').read_bytes()
    dtb=(out/'emu68-bananapi-m5.dtb').read_bytes()
    loader=(root/'build-m5/straight-header/u-boot.bin.sd.bin').read_bytes()
    assert sha(loader)=='7a803d6548a0374050fa23c7abad8f56d41d4cad085dabe4186f7ef62b8ca84b'
    native=Path((out/'native-path.txt').read_text().strip())
    for name in json.loads((out/'build-source-files.json').read_text()):
        assert (root/name).read_bytes()==(native/'emu68-m5'/name).read_bytes(),name
    assert kernel==(native/'build/Emu68.img').read_bytes()
    tests=(out/'python-tests.txt').read_text()
    assert 'Ran 144 tests' in tests and tests.rstrip().endswith('OK')
    assert json.loads((out/'sd-host-checks.json').read_text())['passed']
    symbols=subprocess.check_output(['aarch64-linux-gnu-nm','--defined-only',str(out/'Emu68.elf')],env=env,text=True)
    address=int(re.search(r'^([0-9a-f]+)\s+\w\s+g_note_build_id$',symbols,re.M)[1],16)
    offset=address-0xffffff8000080000
    assert struct.unpack_from('>III',kernel,offset)==(4,20,3)
    build_id=kernel[offset+16:offset+36].hex()
    readme=(
        'Emu68 M5 pure68k SD boot v2 CANDIDATE. Hardware validation PENDING.\r\n'
        'Fix GetCurrentBinding ABI (-138); v1 semaphore alert01000008.\r\n'
        'PRIVATE: contains your Kickstart and HDF. Original input files unchanged.\r\n'
        'Existing installed A2000/direct header,68000 removed, user-managed power.\r\n'
        'UART1152008N1: run t; after full PASS use k for file Kickstart + real SD.\r\n'
        '64MiB real M5 Fast RAM; pure68040 m5-sd.device; PFS DH0/DH1.\r\n'
        'SD transport uses internal controller SRAM; no ARM disk service.\r\n'
        'g/G still boot fitted DiagROM. p=bus benchmark. No automatic ROM boot.\r\n'
        'Use native Amiga RGB/composite. M5 HDMI/RTG is not implemented.\r\n'
        'Send the full UART log, especially [SD] lines, plus screen behavior.\r\n'
        'Read bananapi_m5_sd_boot.md. BuildID '+build_id+'\r\n').encode('ascii')
    prefix,files=make_image(kernel,dtb,loader,native_bus=True,native_readme=readme)
    prefix=bytearray(prefix)
    assert len(prefix)==HDF_START*512
    prefix[462:478]=struct.pack('<B3sB3sII',0,b'\0\0\0',0x76,b'\0\0\0',HDF_START,hdf.stat().st_size//512)
    image=out/'emu68-bananapi-m5-sd-boot-v2.img'
    hdf_hash=hashlib.sha256()
    initial=hdf.stat()
    with image.open('xb') as target,hdf.open('rb') as source:
        target.write(prefix)
        copied=0
        while chunk:=source.read(16<<20):
            target.write(chunk);hdf_hash.update(chunk);copied+=len(chunk)
            if copied%(512<<20)==0:print(f'Copied HDF {copied//(1<<20)}MiB',flush=True)
    assert hdf.stat().st_mtime_ns==initial.st_mtime_ns and hdf.stat().st_size==initial.st_size
    # Independently reread both the source and the actual appended partition.
    assert file_sha(hdf)==hdf_hash.hexdigest(),'Source HDF changed during packaging'
    with image.open('rb') as stream:
        stream.seek(HDF_START*512)
        assert hashlib.file_digest(stream,'sha256').hexdigest()==hdf_hash.hexdigest()
    with tempfile.TemporaryDirectory(prefix='m5-sd-fat-') as name:
        directory=Path(name)
        fat=directory/'fat.img';fat.write_bytes(prefix[16<<20:])
        with (out/'image-host-checks.txt').open('w') as log:
            subprocess.run(['fsck.fat','-vn',str(fat)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
            for name,data in files.items():
                path=directory/name
                subprocess.run(['mcopy','-o','-i',str(image)+'@@16777216','::'+name,str(path)],
                               env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
                assert path.read_bytes()==data,name
            log.write('FAT six file extractions, source HDF hash and appended partition hash PASS\n')
    report.update(build_id=build_id,image=str(image),image_size=image.stat().st_size,
                  image_sha256=file_sha(image),hdf_sha256=hdf_hash.hexdigest(),kernel_sha256=sha(kernel),
                  source_files_unchanged=True,hardware_validation='PENDING',
                  bootable_on_hardware=False,meaning='SD boot v2 binding correction; Workbench validation pending',
                  source_sha256={name:file_sha(root/name) for name in json.loads((out/'build-source-files.json').read_text())})
    report['m68k_driver_source_sha256']=file_sha(root/'drivers/m5_sd/m5_sd.s')
    report['m68k_driver_rom_sha256']=file_sha(out/'m5-sd.rom')
    report['filesystem_template_sha256']=file_sha(out/'filesystem.bin')
    report['recipe_sha256']={name:file_sha(root/'build-scripts'/name) for name in
                            ('build_sd_boot.py','m5_sd_prepare.py','verify_sd_boot.py','package_sd_boot.py')}
    (out/'provenance.json').write_text(json.dumps(report,indent=2)+'\n')
    (out/'README.txt').write_bytes(readme)
    (out/'SHA256SUMS').write_text(report['image_sha256']+'  '+image.name+'\n')
    print(json.dumps({key:report[key] for key in ('build_id','image_size','image_sha256','hdf_sha256')},indent=2),flush=True)


if __name__=='__main__':package()
