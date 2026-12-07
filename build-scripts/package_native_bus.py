"""Package the native M5 kernel with the already tested signed bootloader.

Run in the existing Ubuntu WSL environment after build_native_bus.py and
verify_native_bus.py. Creates regular files only, never writes a device.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zlib

root = Path(__file__).resolve().parents[1]
base = root/'build-m5'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--release',choices=('native-bus','native-bus-v2','native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'),default='native-bus')
args = parser.parse_args()
out = base/args.release
tools = base/'deps/tools/usr'
env = dict(os.environ, PATH=str(tools/'bin')+':'+str(tools/'sbin')+':/usr/bin:/bin',
           LD_LIBRARY_PATH=str(tools/'lib/x86_64-linux-gnu'))
sys.path.insert(0, str(root/'build-scripts'))
from make_m5_image import make_image


def sha(data):
    return hashlib.sha256(data).hexdigest()


kernel = (out/'Emu68.img').read_bytes()
dtb = (out/'emu68-bananapi-m5.dtb').read_bytes()
bootloader = (base/'straight-header/u-boot.bin.sd.bin').read_bytes()
assert sha(bootloader) == '7a803d6548a0374050fa23c7abad8f56d41d4cad085dabe4186f7ef62b8ca84b'
# Verify the released sources are exactly those compiled, not merely a newer
# workspace snapshot. The build directory was recorded by the build recipe.
native = Path((out/'native-path.txt').read_text().strip())
compiled_names = json.loads((out/'build-source-files.json').read_text())
for name in compiled_names:
    assert (root/name).read_bytes() == (native/'emu68-m5'/name).read_bytes(), name
assert kernel == (native/'build/Emu68.img').read_bytes()
assert dtb == (native/'build/emu68-bananapi-m5.dtb').read_bytes()
assert 'Ran 137 tests' in (out/'python-tests.txt').read_text()
assert (out/'python-tests.txt').read_text().rstrip().endswith('OK')
assert 'All native host checks passed;' in (out/'native-host-checks.txt').read_text()

# The linker puts the GNU build-id note in .text, so readelf -n alone does
# not find it. Resolve its symbol in the raw image and decode the BE note.
symbols = subprocess.check_output(['aarch64-linux-gnu-nm','--defined-only',str(out/'Emu68.elf')],
                                  env=env, text=True)
note_address = int(re.search(r'^([0-9a-f]+)\s+\w\s+g_note_build_id$',symbols,re.M)[1],16)
offset = note_address-0xffffff8000080000
name_size,desc_size,kind = struct.unpack_from('>III',kernel,offset)
assert (name_size,desc_size,kind) == (4,20,3)
assert kernel[offset+12:offset+16] == b'GNU\0'
build_id = kernel[offset+16:offset+36].hex()
(out/'build-id.txt').write_text(build_id+'\n')

image_options={'native_bus':True}
if args.release=='native-bus-v7':
    image_options['native_readme']=(
        'Emu68 M5 native bus v7. AI-assisted; new timing hardware validation PENDING.\r\n'
        'No fixed transaction waits; transport checks/statistics OFF; WR one high/one low store.\r\n'
        'Default TXN polling is unbounded; a transport failure can hang or corrupt data.\r\n'
        'Existing installed A2000/direct40pin setup, original68000 removed; no reset jumper.\r\n'
        'UART1152008N1: p=benchmark b=16blits t=full tests G=cached fitted ROM after full PASS.\r\n'
        'Tests and explicit pre-boot comparisons remain active. p/b invalidate PASS.\r\n'
        'g=physical ROM a=assert r=status h=help. No f/c/o/v runtime profiles.\r\n'
        'Real Amiga RGB/composite output; M5 HDMI/RTG/SD drivers not implemented.\r\n'
        'CPLD firmware, nominal200MHz clock, CPU/MMU/core roles unchanged. No ROM file included.\r\n'
        'Earlier firmware boot interval is not reset-controlled. Read bananapi_m5_v7.md.\r\n'
    ).encode('ascii')
image,files = make_image(kernel,dtb,bootloader,**image_options)
assert set(files) == {'EMU68.IMG','M5.DTB','BOOT.CMD','BOOT.SCR','README.TXT','SHA256.TXT'}
assert b'booti ${kernel_addr_r} - ${fdt_addr_r}' in files['BOOT.CMD']
image_path = out/('emu68-bananapi-m5-'+args.release+'.img')
with image_path.open('xb') as stream:
    stream.write(image)
with image_path.with_suffix('.img.gz').open('xb') as stream:
    with gzip.GzipFile(filename='',fileobj=stream,mode='wb',mtime=0) as compressed:
        compressed.write(image)
with tempfile.TemporaryDirectory(prefix='emu68-native-fat-') as directory:
    temporary = Path(directory)
    partition = temporary/'fat.img'
    partition.write_bytes(image[16<<20:])
    with (out/'image-host-checks.txt').open('w') as log:
        subprocess.run(['fsck.fat','-vn',str(partition)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        for name,expected in files.items():
            target = temporary/name
            subprocess.run(['mcopy','-o','-i',str(image_path)+'@@16777216','::'+name,str(target)],
                           env=env,stdout=log,stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL,timeout=30,check=True)
            assert target.read_bytes() == expected, name
            log.write(name+' independently extracted and matched\n')
        subprocess.run(['/bin/sh','-n',str(temporary/'BOOT.CMD')],check=True,
                       stdout=log,stderr=subprocess.STDOUT)
        header = bytearray(files['BOOT.SCR'][:64])
        expected_crc = struct.unpack_from('>I',header,4)[0]
        header[4:8] = bytes(4)
        assert zlib.crc32(header) == expected_crc
        assert zlib.crc32(files['BOOT.SCR'][64:]) == struct.unpack_from('>I',files['BOOT.SCR'],24)[0]
        assert make_image(kernel,dtb,bootloader,**image_options)[0] == image
        with gzip.open(image_path.with_suffix('.img.gz')) as stream:
            assert stream.read() == image
        log.write('Boot-script CRC/syntax, deterministic image regeneration and gzip round trip passed.\n')
print('Native FAT, six independent extractions, script and gzip verified',flush=True)

shutil.copy2(base/'straight-header/u-boot.config',out/'u-boot.config')
(out/'u-boot.bin.sd.bin').write_bytes(bootloader)
evidence = [
    'rom-reference.json',
    'hardware-observation-diagrom-bus-2026-12-06.json',
    'hardware-observation-diagrom-interpreter-2026-12-06.json',
    'rom-comparison-2026-12-06.json','rom-comparison-interpreter-2026-12-06.json',
    'uart-installed-excerpt-2026-12-06.txt',
]
for name in evidence:
    shutil.copy2(base/'diagrom-read'/name,out/('prior-'+name))
for folder,names in (
    ('cpld-status',('reference-pistorm.v',)),
    ('direct-clock-v2',('reference-clk-sm1.c','reference-clock-sources.json'))):
    for name in names:
        shutil.copy2(base/folder/name,out/name)

prior = json.loads((base/'diagrom-read/provenance.json').read_text())
names = {name for name in prior['source_sha256'] if (root/name).is_file()}
names.update(compiled_names)
names.update(('README.md','CONTRIBUTING.md','CODING_STYLE.md',
              'tests/test_m5_native_bus.c','tests/test_m5_cpu_identity.c','tests/test_m5_image.py',
              'tests/test_m5_blitter_wait.c'))
if args.release=='native-bus-v7': names.add('tests/test_m5_native_inline.c')
names.update(str(p.relative_to(root)) for p in (root/'docs/platforms').iterdir()
             if p.is_file() and p.suffix in ('.md','.csv','.svg'))
overrides = {name:(root/name).read_bytes() for name in sorted(names)}
for name in ('build_native_bus.py','verify_native_bus.py','package_native_bus.py'):
    data=(root/'build-scripts'/name).read_bytes()
    overrides['build-scripts/'+name] = data
    overrides['release-scripts/'+name] = data
for name in ['prior-'+name for name in evidence]+[
        'reference-pistorm.v','reference-clk-sm1.c','reference-clock-sources.json',
        'python-tests.txt','native-host-checks.txt','image-host-checks.txt','build-id.txt']:
    overrides['release-evidence/'+name] = (out/name).read_bytes()
if args.release in ('native-bus-v2','native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'):
    for name in ('probePairStore.disasm','probePairLoad.disasm'):
        overrides['release-evidence/'+name] = (out/name).read_bytes()
    for name in ('hardware-v1-failure.txt','hardware-v1-observation.json'):
        data=(base/'native-bus-v2'/name).read_bytes()
        if args.release in ('native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'): (out/name).write_bytes(data)
        overrides['release-evidence/'+name] = data
if args.release in ('native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'):
    for name in ('hardware-v2-fail-and-pass.txt','hardware-v2-observation.json'):
        if args.release in ('native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'): shutil.copy2(base/'native-bus-v3'/name,out/name)
        overrides['release-evidence/'+name] = (out/name).read_bytes()

if args.release in ('native-bus-v5','native-bus-v6','native-bus-v7'):
    for name in ('hardware-v4-cold-timeout.txt','hardware-v4-observation.json'):
        if args.release in ('native-bus-v6','native-bus-v7'): shutil.copy2(base/'native-bus-v5'/name,out/name)
        overrides['release-evidence/'+name]=(out/name).read_bytes()
if args.release=='native-bus-v6':
    for name in ('hardware-v5-uart.txt','hardware-v5-observation.json'):
        overrides['release-evidence/'+name]=(out/name).read_bytes()
if args.release=='native-bus-v7':
    for name in ('hardware-v5-uart.txt','hardware-v5-observation.json'):
        shutil.copy2(base/'native-bus-v6'/name,out/name)
        overrides['release-evidence/'+name]=(out/name).read_bytes()
    for path in out.glob('ps_*.disasm'):
        overrides['release-evidence/'+path.name]=path.read_bytes()

source_path = out/('emu68-m5-'+args.release+'-source.tar.gz')
with tarfile.open(base/'diagrom-read/emu68-m5-diagrom-read-source.tar.gz') as source:
    with tarfile.open(source_path,'x:gz') as destination:
        written = set()
        for member in source:
            relative = member.name.removeprefix('emu68-m5/')
            if relative in overrides and member.isfile():
                data = overrides[relative]
                member.size = len(data)
                destination.addfile(member,io.BytesIO(data))
                written.add(relative)
            else:
                destination.addfile(member,source.extractfile(member) if member.isfile() else None)
        for name in sorted(overrides.keys()-written):
            member = tarfile.TarInfo('emu68-m5/'+name)
            member.size,member.mode = len(overrides[name]),0o644
            destination.addfile(member,io.BytesIO(overrides[name]))
with tarfile.open(source_path) as source:
    for name,data in overrides.items():
        assert source.extractfile('emu68-m5/'+name).read() == data, name
    assert not any('diagrom_16bit.bin' in m.name for m in source)

for path in (root/'docs/platforms').glob('bananapi_m5*'):
    if path.is_file():
        shutil.copy2(path,out/path.name)
metadata = {
    'purpose':'Native classic M5 transport, expanded installed A2000 validation, gated fitted-ROM execution',
    'ai_assisted':True,'new_profile_hardware_tested':False,
    'image_size':len(image),'image_sha256':sha(image),'build_id':build_id,
    'kernel_sha256':sha(kernel),'dtb_sha256':sha(dtb),'bootloader_sha256':sha(bootloader),
    'ROM':{'included':False,'default_normalized_crc32':'850209CD','size':524288,
           'identification':'DiagROM V1.2.1 16-Jul-20; prior sample match, full native CRC awaits hardware'},
    'setup':'Existing installed A2000, original68000 removed, matching-number direct40pin, user-managed power',
    'commands':{'t':'Full suite; complete PASS required before g','g':'Reset and start fitted ROM using existing68k CPU runtime',
                'a':'Assert reset and invalidate gate','r':'Status/raw input/cycles','h':'Help'},
    'scratch':'64KiB40000-4ffff plus sparse words2,4,...40000,7fffe; restored/readback on success; may remain changed after failure',
    'reset':'Firmware STATUS0 before READY; releases for tests and g; no physical jumper required. No guarantee during preceding FIP/U-Boot.',
    'failure':'No automatic retry. Finite best-effort reset assertion and input/clock cleanup, halt; power OFF before retry.',
    'clock':'Existing nominal200MHz MCLK1 route, no new physical frequency/timing claim',
    'memory_map':'M5FF peripherals translated toF2; no low VC4 map, no initrd, no fast-page-zero; real Amiga accesses fault to bus',
    'CPLD':'Classic longer hold, exact fitted binary unknown; protocol/firmware retained; JTAG INPUT; no loader symbols linked',
    'cores':'ExistingCPU0M68k/CPU2housekeeping; CPU1reserved/parked; CPU3PPCdisabled; no new roles',
    'host_validation':{'python_tests':137,'production_C_transport_model':'PASS normal and ASan/UBSan',
                       'CPU_identity':'PASS','fixed_register_ABI':'PASS disassembly',
                       'vector_entry_offsets_preserved':16,'Raspberry_Pi_shared_text':'Byte-identical for three modified shared units',
                       'image':'FAT fsck, independent extraction, script CRC/syntax, source hashes, deterministic regeneration, gzip round trip'},
    'prior_hardware':'One unique JIT and one unique interpreter ROM sample/two-byte RAM pass on older payload image; not native-kernel validation',
    'not_validated':['New kernel hardware boot','Full native hardware suite','Physical bus timing margins',
                     'Guest interrupt delivery','Fitted ROM execution','AmigaOS boot','External reset restart'],
    'not_implemented':['M5 HDMI/RTG','M5 SD/AmigaOS drivers','Fast RAM autoconfiguration/injected boot drivers on native target'],
    'licenses':'Existing signed U-Boot/FIP sources/licenses retained in build-m5/release',
    'source_sha256':{name:sha(data) for name,data in overrides.items()},
}
if args.release in ('native-bus-v2','native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'):
    metadata['v1_partial_hardware_result'] = json.loads((out/'hardware-v1-observation.json').read_text())
    metadata['v2_fix'] = 'Replace unsupported test SIMD Q memory access with handler-supported STP/LDP128; shared decoder and transport unchanged'
    metadata['host_validation']['paired_opcode_regression'] = 'Actual STP/LDP helper opcodes match existing handler; no Q memory instruction; vectors source identical to v1'
if args.release in ('native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'):
    metadata['v2_hardware_result']=json.loads((out/'hardware-v2-observation.json').read_text())
    metadata['v3_change']='Blitter DMA enable/disable readback, fresh-IRQ verification, dummy access, two-sample completion, memory guards and failure dumps; b repeats16blits, does not unlock g'
    metadata['commands']['b']='8 rounds/16blits, save/restore64KiB, assert reset; invalidates full-test gate'
    metadata['host_validation']['completion_guard']='PASS normal and ASan/UBSan: stale IRQ, fast completion, timeout, lost DMA, false-idle confirmation, busy-to-idle'
    metadata['v3_status']='Diagnostic hardening; intermittent v2 failure root cause not established; no hardware fix claimed'
if args.release in ('native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'):
    metadata['v4_change']='Bounded inherited-blitter idle drain before saving RAM/programming registers; omit redundant same-state GPIO writes; benchmark p; optional500ns packet profile f; opt-in high-ROM shadow G in reserved M5 BSS'
    metadata['commands']['p']='Physical ROM/Chip RAM/custom read timing; invalidates full-test gate'
    metadata['commands']['f']='Select candidate500ns data/WR packet guards; read/release guards remain2000ns; invalidates full-test gate'
    metadata['commands']['c']='Restore default2000ns packet guards; invalidates full-test gate'
    metadata['commands']['G']='After full PASS, CRC-copy fitted512KiB ROM to reserved RAM, map highROM read-only, verify mapped CRC then existing CPU runtime'
    metadata['ROM_shadow']='Only F80000-FFFFFF; no low overlay map or firmware physical RAM; low overlay and all Chip RAM/custom access remain real bus'
    metadata['cold_start_limit']='Draining an inherited operation may alter arbitrary Chip RAM before the test snapshot; pre-boot only; stops on bounded timeout without BLT register programming'
    metadata['performance_status']='No measured v4 speedup yet; same-state GPIO updates skip redundant write/readback, changed registers remain verified; default2000ns and opt-in500ns packet guards; read/release2000ns and clock unchanged; no Fast RAM board'
    metadata['host_validation']['packet_profiles']='Both profiles pass data/ordering/lane/IPL model; frozen fast-guard counter bounded with cleanup'
    metadata['host_validation']['cold_idle_guard']='Normal and sanitized: idle, pending drain, timeout, false initial idle/recheck; no BLT register programming'
    metadata['host_validation']['ROM_backing']='ELF BSS size512KiB/alignment4096 verified; runtime validates physical range/contiguity, source/mapped CRCs and first/last translations'
if args.release in ('native-bus-v5','native-bus-v6','native-bus-v7'):
    metadata['v4_hardware_result']=json.loads((out/'hardware-v4-observation.json').read_text())
    metadata['v5_change']='One-time DMA-off A-only one-word cold initialization before idle guard; D DMA disabled, fresh IRQ/two idle reads required; no retry or result bypass'
    metadata['commands']['p']='Independent CPU read benchmark with DMA disabled; no blitter initialization/start/BUSY wait; invalidates full-test gate'
    metadata['cold_start_limit']='Pre-guest initialization replaces unknown cold blitter state with a read-only A job; normal busy-register warning still applies to live software; not hardware validated'
    metadata['performance_status']='V4 timing profiles, GPIO transport and cached ROM path retained byte-for-byte; no measured speedup yet'
    metadata['host_validation']['cold_a_only_init']='Normal and sanitized: idle/cold busy, one start with DMA off, no D or CPU RAM writes, bounded pointers/size, fresh completion, stuck busy/missing IRQ/lost DMA/stale IRQ/DMA clear failure/invalid source'
if args.release=='native-bus-v6':
    metadata['v5_hardware_result']=json.loads((out/'hardware-v5-observation.json').read_text())
    metadata['v6_change']='Opt-in GPIO latch cache and direction retention between write packets; input before RD; actual packet input sampling, periodic latch audit every256 bus/status operations, explicit audit at full PASS/runtime entry; same timing and clock'
    metadata['commands']['o']='Enable sole-writer GPIO latch profile; invalidates full-test gate'
    metadata['commands']['v']='Restore per-write verified GPIO profile; invalidates full-test gate'
    metadata['performance_status']='V5 measured ROM4096 reads120097us default vs83061us at500ns; new GPIO profile speed not hardware measured'
    metadata['cold_start_limit']='V5 A-only initialization passed in one recorded hardware run, retained unchanged; repeat cold reliability not established'
    metadata['host_validation']['GPIO_profiles']='All four timing/latch combinations; data lanes/width/ordering, explicit/periodic audit faults, ignored output write, missing TXN, bounded timeout/frozen timer and cleanup; read/write operation counts reduced in model'
if args.release=='native-bus-v7':
    metadata['v5_hardware_result']=json.loads((out/'hardware-v5-observation.json').read_text())
    metadata['v7_change']='Forced-inline constant-MMIO transport; no fixed packet/read/post-TXN delays, per-access DSB, function-pointer IO, periodic audits or default failure branches; cached GPIO latches and data direction'
    for command in ('f','c','o','v'): metadata['commands'].pop(command,None)
    metadata['build_options']={'M5_BUS_CHECKS':0,'M5_BUS_STATS':0,'M5_BUS_STROBE_WRITES':1}
    metadata['failure']='Default TXN wait is unbounded, matching RPi polling style; hardware faults may hang or return corrupt data without transport diagnostics. Test comparisons and full-PASS boot gate remain active. CHECKS=ON adds pin/TXN checks and a65536-poll timeout.'
    metadata['cold_start_limit']='V5 A-only initialization retained; one prior hardware success, new transport timing and repeated cold reliability await hardware.'
    metadata['performance_status']='No v7 hardware benchmark yet. Default fixed wait budget is zero; actual pulse widths/access latency depend on MMIO fabric and are not claimed to be a measured number of nanoseconds.'
    metadata['host_validation']['native_matrix']='Checks0/1 x stats0/1 x strobe stores1/3; normal and ASan/UBSan; all byte values, lanes, odd/wide/wrap/IPL, diagnostic faults and cleanup'
    metadata['host_validation']['native_assembly']='Raw hot symbols have no BL/BLR, DSB or counter access; byte read/write have no stack access or multiply; original fixed guest GPRs preserved'
(out/'provenance.json').write_text(json.dumps(metadata,indent=2)+'\n')
startup_note=(
    'V5 initializes cold state once with DMA-off programming and a one-word A-only job; no destination DMA; no retry.\n'
    if args.release in ('native-bus-v5','native-bus-v6','native-bus-v7') else
    'V4 first drains inherited busy blitter before RAM snapshots/register programming; may alter other Chip RAM pre-boot.\n')
(out/'README.txt').write_text(
    'Emu68 M5 native classic '+args.release+'. AI-assisted; new kernel hardware results PENDING.\n'
    'Flash '+image_path.name+' (128MiB raw) with Win32DiskImager.\n'
    'Existing installed A2000/direct40pin setup; original68000 REMOVED. User-managed power.\n'
    'No manual reset jumper; firmware asserts STATUS0 before READY, earlier firmware interval not controlled.\n'
    't=full ROM/RAM/address/width/abort/DMA/IPL/CIA/video/reset tests. Allow several minutes.\n'
    'v3: b=focused8 rounds/16blits+RAM restore; send full BD audit. b does not unlock g; full t still required.\n'
    'v4: p=read timing (invalidates PASS); after full t use G=verified cached512KiB ROM, g=physical-ROM baseline.\n'
    + ('v7: no fixed waits; checks/statistics OFF; one WR-high store then one WR-low store.\n'
       'No f/c/o/v profiles: compile-time options only. Capture p, then b, then full t, then G.\n'
       'TXN polling remains mandatory and is unbounded by default; failed transport may hang/corrupt data.\n'
       if args.release=='native-bus-v7' else
       'f=500ns packet candidate, c=default2000ns; compare p results and require full t under selected profile.\n'
       'v6: o=cached GPIO latches, v=per-write verified; both invalidate PASS. Compare f,p,o,p then full t,G.\n')
    + startup_note +
    'Require NATIVE TESTS PASS and visually confirm red/green/blue/white/black on Amiga display.\n'
    'Then g=try fitted DiagROM through existing68k runtime on SAME image. JIT default; interpreter via U-Boot emu68_mode.\n'
    'After g, pre-boot UART commands end. Send full UART capture and screen observation.\n'
    'On FAIL/STOP, save log and power OFF; scratch may be changed and a stalled CPLD cycle may persist.\n'
    'M5 HDMI RTG/SD drivers/Fast RAM injection not implemented. Use native Amiga RGB/composite.\n'
    'CPLD unchanged; nominal200MHz; no new waveform or timing claims.\n'
    '137 Python tests and native C model/sanitizers/ABI/vector/RPi preservation/image/source checks passed.\n'
    'Read bananapi_m5_native_bus.md; reference DiagROM CRC850209CD; no ROM binary included.\n'
    'BuildID '+build_id+'\n'
    'U-Boot/FIP sources/licenses retained in ../release. Native source snapshot and recipes included.\n')
(out/'SHA256SUMS').write_text(''.join(sha(p.read_bytes())+'  '+p.name+'\n'
    for p in sorted(out.iterdir()) if p.is_file() and p.name!='SHA256SUMS'))
print('Native source snapshot verified. Build ID: '+build_id,flush=True)
print('Image SHA256: '+sha(image),flush=True)
