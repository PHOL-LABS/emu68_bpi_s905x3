"""Prepare private SD boot inputs using the existing toolchain.

Use --prepare-only followed by ordinary CMake on a clean source checkout.
Only existing GNU binutils/toolchains and Python's standard library are used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from m5_sd_prepare import prepare

root=Path(__file__).resolve().parents[1]


def build(hdf,kick,diagnostics=False,prepare_only=False,tools_dir=None):
    release='sd-diagnostics' if diagnostics else 'sd-release'
    out=root/'build-m5'/release
    out.mkdir(parents=True,exist_ok=True)
    if (out/('emu68-bananapi-m5-'+release+'.img')).exists():
        raise ValueError('Published output exists; use a fresh checkout/output directory')
    report=prepare(hdf,kick,out)
    tools=tools_dir or root/'build-m5/deps/tools/usr'
    env=dict(os.environ)
    if tools.exists():
        env['PATH']=str(tools/'bin')+os.pathsep+env.get('PATH','')
        env['LD_LIBRARY_PATH']=str(tools/'lib/x86_64-linux-gnu')+os.pathsep+env.get('LD_LIBRARY_PATH','')
    def run(args):
        subprocess.run(args,cwd=out,env=env,check=True)
    run(['m68k-linux-gnu-as','-m68040','-o','m5-sd.o',str(root/'drivers/m5_sd/m5_sd.s')])
    run(['m68k-linux-gnu-ld','-Ttext=0','-e','rom_start','-o','m5-sd.elf','m5-sd.o'])
    run(['m68k-linux-gnu-objcopy','-O','binary','m5-sd.elf','m5-sd.rom'])
    (out/'driver-source-sha256.txt').write_text(hashlib.sha256((root/'drivers/m5_sd/m5_sd.s').read_bytes()).hexdigest()+'\n')
    if (out/'m5-sd.rom').stat().st_size!=0x10000:
        raise ValueError('SD ROM exceeds its64KiB slot')
    with (out/'m5-sd.disasm').open('w') as log:
        subprocess.run(['m68k-linux-gnu-objdump','-dr',str(out/'m5-sd.elf')],env=env,stdout=log,check=True)
    (out/'m5_sd_files.h').write_text(
        '#define M5_SD_ROM_FILE '+json.dumps(str(out/'m5-sd.rom'))+'\n'+
        '#define M5_KICK_FILE '+json.dumps(str(out/'kick-normalized.bin'))+'\n')
    if not prepare_only:
        command=[sys.executable,str(root/'build-scripts/build_native_bus.py'),'--release',release]
        if diagnostics: command.append('--diagnostics')
        subprocess.run(command,check=True)
    print('Private SD inputs prepared in '+str(out)+
          ('; configure CMake with M5_SD_BOOT=ON and M5_SD_DATA_DIR here.' if prepare_only
           else '; automatic/diagnostic boot hardware validation pending.'),flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hdf',type=Path,required=True)
    parser.add_argument('--kick',type=Path,required=True)
    parser.add_argument('--diagnostics',action='store_true')
    parser.add_argument('--prepare-only',action='store_true',help='Prepare blobs using m68k binutils on PATH; no local source archive needed')
    parser.add_argument('--tools-dir',type=Path,help='Optional directory containing bin/ with existing cross tools')
    args=parser.parse_args()
    build(args.hdf,args.kick,args.diagnostics,args.prepare_only,args.tools_dir)
