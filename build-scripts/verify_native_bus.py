"""Verify native transport, ABI constraints, DT and untouched Raspberry Pi paths."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tarfile

root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--release',choices=('native-bus','native-bus-v2','native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'),default='native-bus')
args=parser.parse_args()
release=args.release
out=root/'build-m5'/release
native=Path((out/'native-path.txt').read_text().strip())
project=native/'emu68-m5'
tools=root/'build-m5/deps/tools/usr'
env=dict(os.environ,PATH=str(tools/'bin')+':'+str(tools/'sbin')+':/usr/bin:/bin',
         LD_LIBRARY_PATH=str(tools/'lib/x86_64-linux-gnu'))
commands=json.loads((out/'compile_commands.json').read_text())
with (out/'native-host-checks.txt').open('w') as log:
    def run(args,**kwargs):
        value=subprocess.check_output(args,env=env,stderr=subprocess.STDOUT,text=True,**kwargs)
        log.write(value)
        log.flush()
        return value

    for sanitized in (False,True):
        executable=out/('test-native-model-sanitized' if sanitized else 'test-native-model')
        args=['cc','-std=c2x','-Wall','-Wextra','-Werror','-I'+str(root/'include'),
              str(root/'src/bananapi/m5_classic_bus.c'),str(root/'tests/test_m5_native_bus.c'),'-o',str(executable)]
        if sanitized: args+=['-fsanitize=address,undefined','-fno-omit-frame-pointer']
        run(args)
        run([str(executable)])
        log.write('Sanitizers enabled: '+str(sanitized)+'\n')
        guard=out/('test-blitter-wait-sanitized' if sanitized else 'test-blitter-wait')
        guard_args=['cc','-std=c2x','-Wall','-Wextra','-Werror','-I'+str(root/'include'),
                    str(root/'tests/test_m5_blitter_wait.c'),'-o',str(guard)]
        if sanitized: guard_args+=['-fsanitize=address,undefined','-fno-omit-frame-pointer']
        run(guard_args)
        run([str(guard)])
        if release=='native-bus-v7':
            for checks in (0,1):
                for stats in (0,1):
                    for strobes in (1,3):
                        target=out/f'native-inline-{checks}-{stats}-{strobes}-{int(sanitized)}'
                        native_args=['cc','-std=c2x','-O2','-Wall','-Wextra','-Werror',
                                     '-DM5_BUS_HOST_NATIVE=1',f'-DM5_BUS_CHECKS={checks}',
                                     f'-DM5_BUS_STATS={stats}',f'-DM5_BUS_STROBE_WRITES={strobes}',
                                     '-I'+str(root/'include'),str(root/'src/bananapi/m5_classic_bus.c'),
                                     str(root/'tests/test_m5_native_inline.c'),'-o',str(target)]
                        if sanitized: native_args+=['-fsanitize=address,undefined','-fno-omit-frame-pointer']
                        run(native_args)
                        run([str(target)])
    run(['cc','-std=c2x','-Wall','-Wextra','-Werror','-I'+str(root/'include'),
         str(root/'tests/test_m5_cpu_identity.c'),'-o',str(out/'test-cpu-identity')])
    run([str(out/'test-cpu-identity')])

    for name in ('m5_classic_bus.c','ps_m5_protocol.c'):
        entry=next(c for c in commands if c['file'].endswith('/bananapi/'+name))
        args=shlex.split(entry['command'])
        for reg in range(12,30): assert '-ffixed-x'+str(reg) in args,(name,reg)
        assert '-fno-optimize-sibling-calls' in args
        obj=Path(entry['directory'])/args[args.index('-o')+1]
        disasm=run(['aarch64-linux-gnu-objdump','-d',str(obj)])
        (out/(name+'.disasm')).write_text(disasm)
        # All live emulated integer registers remain absent from these objects.
        assert not re.search(r'\b[wx](?:1[3-9]|2[0-9])\b',disasm),name
    process_irq=run(['aarch64-linux-gnu-objdump','-d','--disassemble=ProcessIRQ',str(out/'Emu68.elf')])
    assert '<ps_read_status_reg>' in process_irq
    (out/'ProcessIRQ.disasm').write_text(process_irq)
    log.write('New transport/callbacks preserve all existing fixed GPRs; ProcessIRQ calls native STATUS reader.\n')
    if release=='native-bus-v7':
        for symbol in ('ps_read_8_int','ps_read_16_int','ps_read_32_int','ps_write_8_int',
                       'ps_write_16_int','ps_write_32_int','ps_read_64','ps_read_128','ps_read_status_reg'):
            code=run(['aarch64-linux-gnu-objdump','-d','--disassemble='+symbol,str(out/'Emu68.elf')])
            (out/(symbol+'.disasm')).write_text(code)
            assert not re.search(r'\b(?:bl|blr)\s',code),symbol+' has a call'
            assert not re.search(r'\b(?:dsb|mrs)\s',code),symbol+' retains DSB/counter read'
            if symbol in ('ps_write_8_int','ps_read_8_int'):
                assert '[sp' not in code,symbol+' spills to stack'
                assert not re.search(r'\b(?:mul|madd|umulh)\s',code),symbol+' multiplies'
        log.write('V7 native hot symbols: no BL/BLR, DSB or counter access; byte read/write have no stack access or multiply.\n')

    def symbols(path):
        data=run(['aarch64-linux-gnu-nm','--defined-only',str(path)])
        return {parts[2]:int(parts[0],16) for line in data.splitlines() if len(parts:=line.split())==3}

    new=symbols(out/'Emu68.elf')
    old=symbols(root/'build-m5/cpu-affinity/Emu68.elf')
    entries=[name for name in old if name.startswith(('curr_el_','lower_el_'))]
    assert len(entries)==16
    for name in entries: assert new[name]-new['__vectors_start']==old[name]-old['__vectors_start'],name
    assert 'ps_cpld_load' not in new and 'ps_efinix_load' not in new
    log.write('All16 vector entry offsets preserved; no CPLD/FPGA firmware programming symbols linked.\n')
    notes=run(['aarch64-linux-gnu-readelf','-n',str(out/'Emu68.elf')])
    (out/'build-id.txt').write_text(notes)
    header=run(['aarch64-linux-gnu-readelf','-h',str(out/'Emu68.elf')])
    assert 'big endian' in header and 'AArch64' in header
    if release in ('native-bus-v2','native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'):
        # Regression for the reported STR Q0,[X22] fault. Exercise only the
        # already-supported 64-bit integer-pair forms, not arbitrary Q loads.
        for symbol,mnemonic,encoding in (('probePairStore','stp',0x29000000),
                                         ('probePairLoad','ldp',0x29400000)):
            code=run(['aarch64-linux-gnu-objdump','-d','--disassemble='+symbol,str(out/'Emu68.elf')])
            (out/(symbol+'.disasm')).write_text(code)
            matches=re.findall(r'^\s*[0-9a-f]+:\s+([0-9a-f]{8})\s+'+mnemonic+r'\s+x\d+, x\d+, \[x\d+\]',code,re.M)
            assert len(matches)==1,(symbol,code)
            opcode=int(matches[0],16)
            assert opcode & 0x7fc00000 == encoding and opcode & 0x80000000,(symbol,opcode)
            assert not re.search(r'\b(?:ldr|str)\s+q\d+',code),symbol
        with tarfile.open(root/'build-m5/native-bus/emu68-m5-native-bus-source.tar.gz') as archive:
            assert (root/'src/aarch64/vectors.c').read_bytes()==archive.extractfile('emu68-m5/src/aarch64/vectors.c').read()
        log.write('Regression: probePairStore/Load emit handler-supported 64-bit STP/LDP, no Q memory access; vectors source unchanged from v1.\n')
    if release=='native-bus-v3':
        with tarfile.open(root/'build-m5/native-bus-v2/emu68-m5-native-bus-v2-source.tar.gz') as archive:
            for name in json.loads((root/'build-m5/native-bus-v2/build-source-files.json').read_text()):
                if name!='src/bananapi/m5_bus_validation.c':
                    assert (root/name).read_bytes()==archive.extractfile('emu68-m5/'+name).read(),name
        log.write('V3 retains all v2 kernel sources except the pre-boot validation suite; new completion guard is test-only.\n')
    if release in ('native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7'):
        size_symbols=run(['aarch64-linux-gnu-nm','-S','--defined-only',str(out/'Emu68.elf')])
        match=re.search(r'^([0-9a-f]+)\s+([0-9a-f]+)\s+[bB]\s+rom_shadow$',size_symbols,re.M)
        assert match and int(match[1],16)%4096==0 and int(match[2],16)==0x80000
        permitted={'src/bananapi/m5_bus_validation.c','src/bananapi/start_m5.c',
                   'src/bananapi/m5_classic_bus.c','include/platform/m5_classic_bus.h',
                   'include/platform/m5_pistorm.h','include/platform/m5_blitter_wait.h'}
        with tarfile.open(root/'build-m5/native-bus-v3/emu68-m5-native-bus-v3-source.tar.gz') as archive:
            for name in json.loads((root/'build-m5/native-bus-v3/build-source-files.json').read_text()):
                if release=='native-bus-v7': permitted.update({'CMakeLists.txt','src/bananapi/ps_m5_protocol.c'})
                if name not in permitted:
                    assert (root/name).read_bytes()==archive.extractfile('emu68-m5/'+name).read(),name
        log.write('V4: aligned512KiB BSS ROM backing; same-state GPIO writes omitted; default2000ns/optional500ns packet guards tested; read/release guards, clock and CPU/exception/MMU implementations retained.\n')
    if release in ('native-bus-v5','native-bus-v6','native-bus-v7'):
        with tarfile.open(root/'build-m5/native-bus-v4/emu68-m5-native-bus-v4-source.tar.gz') as archive:
            for name in json.loads((root/'build-m5/native-bus-v4/build-source-files.json').read_text()):
                allowed={'src/bananapi/m5_bus_validation.c','include/platform/m5_blitter_wait.h'}
                if release=='native-bus-v6': allowed.update({'src/bananapi/m5_classic_bus.c','include/platform/m5_classic_bus.h'})
                if release=='native-bus-v7': allowed.update({'CMakeLists.txt','src/bananapi/m5_classic_bus.c',
                    'src/bananapi/ps_m5_protocol.c','include/platform/m5_classic_bus.h','include/platform/m5_pistorm.h'})
                if name not in allowed:
                    assert (root/name).read_bytes()==archive.extractfile('emu68-m5/'+name).read(),name
        log.write('V5/V6 retain v4 CPU, MMU and CPLD code; changes limited to pre-boot validation, cold blitter helper and v6 GPIO transport.\n')
    if release=='native-bus-v6':
        with tarfile.open(root/'build-m5/native-bus-v5/emu68-m5-native-bus-v5-source.tar.gz') as archive:
            for name in json.loads((root/'build-m5/native-bus-v5/build-source-files.json').read_text()):
                if name not in {'src/bananapi/m5_bus_validation.c','src/bananapi/m5_classic_bus.c','include/platform/m5_classic_bus.h'}:
                    assert (root/name).read_bytes()==archive.extractfile('emu68-m5/'+name).read(),name
        log.write('V6 preserves v5 cold initialization/CPU/MMU/CPLD sources; GPIO optimization is opt-in.\n')
    if release=='native-bus-v7':
        with tarfile.open(root/'build-m5/native-bus-v6/emu68-m5-native-bus-v6-source.tar.gz') as archive:
            allowed={'CMakeLists.txt','src/bananapi/m5_bus_validation.c','src/bananapi/m5_classic_bus.c',
                     'src/bananapi/ps_m5_protocol.c','include/platform/m5_classic_bus.h','include/platform/m5_pistorm.h'}
            for name in json.loads((root/'build-m5/native-bus-v6/build-source-files.json').read_text()):
                if name not in allowed:
                    assert (root/name).read_bytes()==archive.extractfile('emu68-m5/'+name).read(),name
        log.write('V7 preserves v6 CPU/exception/MMU/core roles and cold blitter initialization; native bus specialization and build switches only.\n')
    assert run(['fdtget','-tx',str(out/'emu68-bananapi-m5.dtb'),'/soc@0','ranges']).strip()=='ff000000 f2000000 1000000'
    props=run(['fdtget','-p',str(out/'emu68-bananapi-m5.dtb'),'/emu68'])
    assert 'vc4-mem' not in props and 'disable-zorro' in props
    defaults=run(['fdtget','-p',str(out/'emu68-bananapi-m5.dtb'),'/emu68/defaults'])
    assert 'enable-interpreter' not in defaults and 'fast-page-zero' not in defaults
    log.write('Native DT: MMIO translated toF2, no low VC4 map, no fast-page-zero, no injected boards, default JIT.\n')

    # Compile both versions with the same Raspberry Pi classic flags/headers.
    # Compare object code in .text rather than trusting preprocessor intent.
    originals=native/'original-source'
    originals.mkdir(exist_ok=True)
    with tarfile.open(root/'build-m5/cpu-affinity/emu68-m5-cpu-affinity-source.tar.gz') as archive:
        for unit in ('src/ExecutionLoop.c','src/M68k_LINE4.c','src/aarch64/start.c'):
            old_path=originals/Path(unit).name
            old_path.write_bytes(archive.extractfile('emu68-m5/'+unit).read())
            entry=next(c for c in commands if c['file'].endswith('/'+unit))
            args=shlex.split(entry['command'])
            args.remove('-DBANANAPI_M5')
            args+=['-DRASPI','-I'+str(project/'src')]
            texts=[]
            for label,source in (('original',old_path),('updated',project/unit)):
                obj=out/(label+'-'+Path(unit).stem+'.o')
                compiled=args.copy()
                compiled[compiled.index('-o')+1]=str(obj)
                compiled[compiled.index('-c')+1]=str(source)
                run(compiled,cwd=entry['directory'])
                binary=obj.with_suffix('.text.bin')
                run(['aarch64-linux-gnu-objcopy','-O','binary','--only-section=.text',str(obj),str(binary)])
                texts.append(binary.read_bytes())
            assert texts[0]==texts[1],unit
            log.write('Raspberry Pi classic .text byte-identical: '+unit+'\n')
    log.write('All native host checks passed; no new-profile hardware pass claimed.\n')
print('Native host model/sanitizers, fixed-register ABI, vector layout, DT and Raspberry Pi object-code preservation passed.',flush=True)
