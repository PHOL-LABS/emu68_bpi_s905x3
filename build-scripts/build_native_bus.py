"""Build M5 native classic target using the existing GCC15 toolchains."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

root=Path(__file__).resolve().parents[1]
base=root/'build-m5'
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--release',choices=('native-bus','native-bus-v2','native-bus-v3','native-bus-v4','native-bus-v5','native-bus-v6','native-bus-v7','sd-boot-v1','sd-boot-v2','native-release','native-diagnostics','sd-release','sd-diagnostics'),default='native-release')
parser.add_argument('--diagnostics',action='store_true',help='Compile the interactive hardware-test console (default OFF)')
args=parser.parse_args()
out=base/args.release
out.mkdir(exist_ok=True)
path_record=out/'native-path.txt'
native=Path(path_record.read_text().strip()) if path_record.exists() else Path(tempfile.mkdtemp(prefix='emu68-m5-native-'))
path_record.write_text(str(native))
project=native/'emu68-m5'
if not project.exists():
    with tarfile.open(base/'cpu-affinity/emu68-m5-cpu-affinity-source.tar.gz') as archive:
        archive.extractall(native,filter='data')
names={
    'CMakeLists.txt','AGENTS.md','src/aarch64/start.c','src/aarch64/vectors.c',
    'src/ExecutionLoop.c','src/M68k_LINE4.c',
}
names.update(str(p.relative_to(root)) for p in (root/'src/bananapi').glob('*') if p.is_file())
names.update(str(p.relative_to(root)) for p in (root/'include/platform').glob('*m5*.h'))
names.add('include/platform/m5_classic_bus.h')
names.add('include/platform/m5_pistorm.h')
sd_boot=args.release.startswith(('sd-boot-','sd-release','sd-diagnostics'))
if sd_boot: names.add('src/boards/68040.library.h')
for name in sorted(names):
    (project/name).parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(root/name,project/name)
(project/'.git').write_text('gitdir: '+str(root/'.git')+'\n')
cached=Path((base/'cpu-affinity/native-path.txt').read_text().strip())/'tools/usr'
tools=cached if (cached/'bin/aarch64-linux-gnu-gcc-15').exists() else base/'deps/tools/usr'
# Same freestanding big-endian header compatibility used by first-boot builds.
stub=tools/'aarch64-linux-gnu/include/gnu/stubs-lp64.h'
if not stub.with_name('stubs-lp64_be.h').exists():
    shutil.copy2(stub,stub.with_name('stubs-lp64_be.h'))
env=dict(os.environ,PATH=str(tools/'bin')+':'+str(tools/'sbin')+':/usr/local/bin:/usr/bin:/bin',
         LD_LIBRARY_PATH=str(tools/'lib/x86_64-linux-gnu'))
build=native/'build'
with (out/'build.txt').open('w') as log:
    for args in (
        ['cmake','-S',str(project),'-B',str(build),'-G','Ninja',
         '-DCMAKE_TOOLCHAIN_FILE='+str(project/'toolchains/aarch64-linux-gnu.cmake'),
         '-DTARGET=bananapi-m5','-DVARIANT=pistorm-classic','-DCMAKE_EXPORT_COMPILE_COMMANDS=ON',
         '-DM5_SD_BOOT='+('ON' if sd_boot else 'OFF'),
         '-DM5_DIAGNOSTICS='+('ON' if args.diagnostics else 'OFF'),
         '-DM5_SD_DATA_DIR='+str(out)],
        ['cmake','--build',str(build),'-j6']):
        result=subprocess.run(args,env=env,stdout=log,stderr=subprocess.STDOUT)
        if result.returncode:
            log.flush()
            print((out/'build.txt').read_text()[-9000:],flush=True)
            raise SystemExit(result.returncode)
for name in ('Emu68.img','Emu68.img.gz','Emu68.elf','Emu68.map','emu68-bananapi-m5.dtb','compile_commands.json'):
    shutil.copy2(build/name,out/name)
(out/'build-source-files.json').write_text(json.dumps(sorted(names),indent=2)+'\n')
print('Native classic target built with existing toolchain; outputs in '+str(out),flush=True)
