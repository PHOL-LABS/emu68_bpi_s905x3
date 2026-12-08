"""Check actual automatic/diagnostic M5 binaries; does not execute hardware.

Uses the retained workspace SD-v2 build as the source/payload baseline.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

root=Path(__file__).resolve().parents[1]


def verify(out,diagnostics=False,sd_boot=False):
    tools=root/'build-m5/deps/tools/usr'
    env=dict(os.environ)
    if tools.exists():
        env['PATH']=str(tools/'bin')+os.pathsep+env.get('PATH','')
        env['LD_LIBRARY_PATH']=str(tools/'lib/x86_64-linux-gnu')+os.pathsep+env.get('LD_LIBRARY_PATH','')
    def run(*args):return subprocess.check_output(args,env=env,text=True)
    elf=out/'Emu68.elf'
    syms={p[2]:int(p[0],16) for line in run('aarch64-linux-gnu-nm','--defined-only',str(elf)).splitlines()
          if len(p:=line.split())==3}
    commands=json.loads((out/'compile_commands.json').read_text())
    compiled=[Path(c['file']).name for c in commands]
    assert ('m5_bus_validation.c' in compiled)==diagnostics
    assert ('m5BusValidationConsole' in syms)==diagnostics
    for symbol in ('saved_ram','rom_shadow','probePairStore','probePairLoad','runTests'):
        if not diagnostics:assert symbol not in syms,symbol
    assert ('m5_sd_boot.c' in compiled)==sd_boot
    assert ('m5_sd_rom' in syms)==sd_boot
    assert 'm5BusEnsureBlitterIdle' in syms
    boot=run('aarch64-linux-gnu-objdump','-d','--disassemble=platform_post_init',str(elf))
    (out/'platform-boot.disasm').write_text(boot)
    assert ('<m5BusValidationConsole>' in boot)==diagnostics
    assert '<ps_pulse_reset>' in boot
    kernel=(out/'Emu68.img').read_bytes()
    if not diagnostics:
        marker=b'Automatic boot: embedded Kickstart' if sd_boot else b'Automatic boot: fitted Amiga ROM'
        assert marker in kernel
        for marker in (b'NATIVE TESTS BEGIN',b'RAM64K pattern',b'READY (t/b/p'):
            assert marker not in kernel,marker
    v2=root/'build-m5/sd-boot-v2'
    previous=Path((v2/'native-path.txt').read_text().strip())/'emu68-m5'
    unchanged=('src/aarch64/start.c','src/aarch64/vectors.c','src/aarch64/mmu.c',
               'src/ExecutionLoop.c','src/bananapi/ps_m5_protocol.c',
               'src/bananapi/m5_classic_bus.c','include/platform/m5_bus_native.h')
    for name in unchanged:assert (root/name).read_bytes()==(previous/name).read_bytes(),name
    before={p[2]:int(p[0],16) for line in run('aarch64-linux-gnu-nm','--defined-only',str(v2/'Emu68.elf')).splitlines()
            if len(p:=line.split())==3}
    vectors=[n for n in before if n.startswith(('curr_el_','lower_el_'))]
    assert len(vectors)==16
    for n in vectors:assert syms[n]-syms['__vectors_start']==before[n]-before['__vectors_start']
    for symbol in ('ps_read_8_int','ps_read_16_int','ps_read_32_int','ps_write_8_int',
                   'ps_write_16_int','ps_write_32_int','ps_read_64','ps_read_128','ps_read_status_reg'):
        code=run('aarch64-linux-gnu-objdump','-d','--disassemble='+symbol,str(elf))
        assert not re.search(r'\b(?:bl|blr|dsb|mrs)\s',code),symbol
        if symbol in ('ps_read_8_int','ps_write_8_int'):assert '[sp' not in code,symbol
    if sd_boot:
        for first,last,file in (('m5_sd_rom','m5_sd_rom_end','m5-sd.rom'),('m5_kick','m5_kick_end','kick-normalized.bin')):
            at=syms[first]-0xffffff8000080000
            data=(out/file).read_bytes()
            assert kernel[at:at+syms[last]-syms[first]]==data
            assert data==(v2/file).read_bytes(),file
    note=syms['g_note_build_id']-0xffffff8000080000
    report=dict(passed=True,diagnostics=diagnostics,sd_boot=sd_boot,
                build_id=kernel[note+16:note+36].hex(),kernel_sha256=hashlib.sha256(kernel).hexdigest(),
                unchanged_CPU_MMU_bus_sources=list(unchanged),vector_offsets_preserved=16,
                real_time_assembly_checks=True,SD_payload_unchanged=sd_boot,
                hardware_validation='PENDING: new automatic/diagnostic boot selection')
    (out/'release-host-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--diagnostics',action='store_true')
    parser.add_argument('--sd-boot',action='store_true')
    args=parser.parse_args()
    verify(args.output,args.diagnostics,args.sd_boot)
