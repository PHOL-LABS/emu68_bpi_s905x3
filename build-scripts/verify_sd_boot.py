"""Check actual SD candidate binaries, provenance and unchanged v7 CPU/bus code.

This verifies assembly/layout/inputs; it does not simulate the SD hardware.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tarfile

root=Path(__file__).resolve().parents[1]
out=root/'build-m5/sd-boot-v2'
v7=root/'build-m5/native-bus-v7'
tools=root/'build-m5/deps/tools/usr'
env=dict(os.environ,PATH=str(tools/'bin')+':/usr/bin:/bin',LD_LIBRARY_PATH=str(tools/'lib/x86_64-linux-gnu'))


def run(args):return subprocess.check_output(args,env=env,text=True)


def verify():
    assert hashlib.sha256((root/'drivers/m5_sd/m5_sd.s').read_bytes()).hexdigest()==(out/'driver-source-sha256.txt').read_text().strip()
    names=json.loads((v7/'build-source-files.json').read_text())
    with tarfile.open(v7/'emu68-m5-native-bus-v7-source.tar.gz') as archive:
        for name in names:
            if name not in {'CMakeLists.txt','src/bananapi/m5_bus_validation.c'}:
                assert (root/name).read_bytes()==archive.extractfile('emu68-m5/'+name).read(),name
    assert 'All native host checks passed;' in (v7/'native-host-checks.txt').read_text()
    report={'passed':False,'v7_transport_sources_unchanged':True,
            'CPU_MMU_exception_core_sources_unchanged':True,
            'v7_native_model_sanitizer_results_reused_for_identical_transport':True,
            'SD_hardware_execution':'NOT TESTED','hot_assembly':{}}
    for symbol in ('ps_read_8_int','ps_read_16_int','ps_read_32_int','ps_write_8_int',
                   'ps_write_16_int','ps_write_32_int','ps_read_64','ps_read_128','ps_read_status_reg'):
        code=run(['aarch64-linux-gnu-objdump','-d','--disassemble='+symbol,str(out/'Emu68.elf')])
        assert not re.search(r'\b(?:bl|blr|dsb|mrs)\s',code),symbol
        if symbol in ('ps_read_8_int','ps_write_8_int'):assert '[sp' not in code,symbol
        report['hot_assembly'][symbol]={'calls':0,'DSB_counter_accesses':0,'stack_accesses':code.count('[sp')}
    commands=json.loads((out/'compile_commands.json').read_text())
    for unit in ('m5_classic_bus.c','ps_m5_protocol.c'):
        entry=next(c for c in commands if c['file'].endswith('/'+unit))
        args=shlex.split(entry['command'])
        for reg in range(12,30):assert '-ffixed-x'+str(reg) in args
        path=Path(entry['directory'])/args[args.index('-o')+1]
        code=run(['aarch64-linux-gnu-objdump','-d',str(path)])
        assert not re.search(r'\b[wx](?:1[3-9]|2[0-9])\b',code),unit
    def symbols(path,tool='aarch64-linux-gnu-nm'):
        data=run([tool,'--defined-only',str(path)])
        return {parts[2]:int(parts[0],16) for line in data.splitlines() if len(parts:=line.split())==3}
    before=symbols(v7/'Emu68.elf');after=symbols(out/'Emu68.elf')
    vectors=[name for name in before if name.startswith(('curr_el_','lower_el_'))]
    assert len(vectors)==16
    for name in vectors:assert after[name]-after['__vectors_start']==before[name]-before['__vectors_start']
    kernel=(out/'Emu68.img').read_bytes()
    for first,last,file in (('m5_sd_rom','m5_sd_rom_end','m5-sd.rom'),('m5_kick','m5_kick_end','kick-normalized.bin')):
        offset=after[first]-0xffffff8000080000
        assert kernel[offset:offset+after[last]-after[first]]==(out/file).read_bytes()
    rom=(out/'m5-sd.rom').read_bytes()
    syms=symbols(out/'m5-sd.elf','m68k-linux-gnu-nm')
    assert len(rom)==65536 and syms['diag_start']==128
    assert rom[128]==0x90 and syms['ramcopy_end']-128<0x8000
    assert run(['m68k-linux-gnu-readelf','-r',str(out/'m5-sd.elf')]).strip().endswith('There are no relocations in this file.')
    # Regression: v1 called ReleaseConfigBinding (-126), causing the
    # AN_SemCorrupt alert and leaving the bootable partition without a
    # ConfigDev. Check the linked instruction bytes, not just source text.
    # Amiga NDK Function.offs: GetCurrentBinding(a0,d0)=-138, release=-126.
    init=rom[syms['rom_init']:syms['device_vectors']]
    assert init.count(bytes.fromhex('4eaeff76'))==1, 'GetCurrentBinding ABI'
    assert bytes.fromhex('4eaeff82') not in init, 'Unexpected ReleaseConfigBinding'
    assert syms['LVO_GET_CURRENT_BINDING']==0xffffff76
    # Entry points must contain ordinary68k instructions, not ARM code.
    code=run(['m68k-linux-gnu-objdump','-d','--disassemble=card_init',str(out/'m5-sd.elf')])
    assert '<card_init>:' in code and 'f2e05000' in code and 'bsr' in code
    report.update(passed=True,vector_offsets_preserved=16,
                  private_ROM_Kick_bytes_match_linked_image=True,
                  m68k_rom_size=len(rom),m68k_rom_all_relocations_resolved=True,
                  GetCurrentBinding_vector=-138,ReleaseConfigBinding_not_called=True)
    (out/'sd-host-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print('SD candidate source/ABI/vector/layout/embedded bytes checks PASS; SD hardware pending.',flush=True)


if __name__=='__main__':verify()
