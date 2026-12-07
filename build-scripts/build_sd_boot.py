"""Build the private M5 pure68k SD candidate using existing tools only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from m5_sd_prepare import prepare

root=Path(__file__).resolve().parents[1]
out=root/'build-m5/sd-boot-v2'
tools=root/'build-m5/deps/tools/usr'


def build(hdf,kick):
    report=prepare(hdf,kick,out)
    env=dict(os.environ,PATH=str(tools/'bin')+':/usr/bin:/bin',
             LD_LIBRARY_PATH=str(tools/'lib/x86_64-linux-gnu'))
    def run(args):
        subprocess.run(args,cwd=out,env=env,check=True)
    run(['m68k-linux-gnu-as','-m68040','-o','m5-sd.o',str(root/'drivers/m5_sd/m5_sd.s')])
    run(['m68k-linux-gnu-ld','-Ttext=0','-e','rom_start','-o','m5-sd.elf','m5-sd.o'])
    run(['m68k-linux-gnu-objcopy','-O','binary','m5-sd.elf','m5-sd.rom'])
    (out/'driver-source-sha256.txt').write_text(hashlib.sha256((root/'drivers/m5_sd/m5_sd.s').read_bytes()).hexdigest()+'\n')
    if (out/'m5-sd.rom').stat().st_size!=0x10000:
        raise ValueError('SD ROM exceeds its64KiB first-version slot')
    with (out/'m5-sd.disasm').open('w') as log:
        subprocess.run(['m68k-linux-gnu-objdump','-dr',str(out/'m5-sd.elf')],env=env,stdout=log,check=True)
    (out/'m5_sd_files.h').write_text(
        '#define M5_SD_ROM_FILE '+json.dumps(str(out/'m5-sd.rom'))+'\n'+
        '#define M5_KICK_FILE '+json.dumps(str(out/'kick-normalized.bin'))+'\n')
    subprocess.run([sys.executable,str(root/'build-scripts/build_native_bus.py'),
                    '--release','sd-boot-v2'],check=True)
    print('Private SD kernel built; hardware boot remains pending.',flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hdf',type=Path,required=True)
    parser.add_argument('--kick',type=Path,required=True)
    args=parser.parse_args()
    build(args.hdf,args.kick)
