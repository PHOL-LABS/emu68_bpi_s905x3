"""Read an RDB HDF and prepare private data for the pure-68k M5 SD ROM.

No input file or physical device is written. Only Python's standard library
and the already provisioned GNU assemblers/linkers are used by the build.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

SECTOR = 512
HDF_START = 128 * 1024 * 1024 // SECTOR


def sha(data):
    return hashlib.sha256(data).hexdigest()


def u32(data, offset):
    return struct.unpack_from('>I', data, offset)[0]


def normalize_kick(data):
    if len(data) != 512 * 1024:
        raise ValueError('This first SD boot supports a 512KiB Kickstart')
    if data[2:4] == b'\xf9\x4e':
        data = bytes(v for pair in zip(data[1::2], data[::2]) for v in pair)
    if data[2:4] != b'\x4e\xf9' or not 0xf80000 <= u32(data, 4) < 0x1000000:
        raise ValueError('Unrecognized Kickstart byte ordering/reset vector')
    total = 0
    for (word,) in struct.iter_unpack('>I', data):
        total += word
        total = (total & 0xffffffff) + (total >> 32)
    if total != 0xffffffff:
        raise ValueError('Kickstart end-around-carry checksum failed')
    return data


def read_rdb(path):
    size = path.stat().st_size
    if size % SECTOR or not 0 < size < 0x100000000:
        raise ValueError('Expected a sector-aligned RDB image below4GiB')
    with path.open('rb') as stream:
        def block(lba, magic):
            if not 0 <= lba < size // SECTOR:
                raise ValueError('RDB pointer outside HDF')
            stream.seek(lba * SECTOR)
            data = stream.read(SECTOR)
            count = u32(data, 4)
            if data[:4] != magic or not 5 <= count <= 128:
                raise ValueError('Bad RDB block header')
            if sum(struct.unpack_from('>' + 'I' * count, data)) & 0xffffffff:
                raise ValueError('RDB block checksum failed')
            return data

        def chain(lba, magic):
            seen = set()
            while lba != 0xffffffff:
                if lba in seen or len(seen) >= 4096:
                    raise ValueError('Cyclic/oversized RDB chain')
                seen.add(lba)
                data = block(lba, magic)
                yield data
                lba = u32(data, 16)

        rdb = None
        for lba in range(min(16, size // SECTOR)):
            stream.seek(lba * SECTOR)
            if stream.read(4) == b'RDSK':
                rdb = block(lba, b'RDSK')
                break
        if rdb is None or u32(rdb, 16) != SECTOR:
            raise ValueError('No valid512-byte RDB found')
        partitions = []
        for part in chain(u32(rdb, 28), b'PART'):
            name_len = part[36]
            if not 0 < name_len <= 31:
                raise ValueError('Invalid partition name')
            env = list(struct.unpack_from('>20I', part, 128))
            if env[0] != 16 or env[1] != 128 or env[2] != 0 or env[4] != 1:
                raise ValueError('Unsupported first-boot partition geometry')
            start = env[9] * env[3] * env[5]
            end = (env[10] + 1) * env[3] * env[5]
            if not 0 <= start < end <= size // SECTOR:
                raise ValueError('Partition outside HDF')
            partitions.append(dict(name=part[37:37+name_len].decode('ascii'),
                                   flags=u32(part, 20), env=env))
        wanted = {p['env'][16] for p in partitions}
        filesystems = {}
        for fs in chain(u32(rdb, 32), b'FSHD'):
            dostype = u32(fs, 32)
            if dostype not in wanted:
                continue
            data = b''.join(seg[20:] for seg in chain(u32(fs, 72), b'LSEG'))
            filesystems[dostype] = dict(data=data, version=u32(fs, 36))
        if set(filesystems) != wanted:
            raise ValueError('An installed partition filesystem is absent from RDB')
    return rdb, partitions, filesystems


def flatten_hunk(data):
    """Produce ordinary DOS seglists and relocations for RAM loading by68k.

    Never patches executable instructions or creates an ARM-call interface.
    Each hunk has its normal size/next-BPTR prefix, CODE/DATA and cleared BSS.
    """
    pos = 0

    def word():
        nonlocal pos
        if pos + 4 > len(data):
            raise ValueError('Truncated filesystem hunk')
        value = u32(data, pos)
        pos += 4
        return value

    if word() != 1011 or word() != 0:
        raise ValueError('Expected a HUNK_HEADER without resident names')
    count, first, last = word(), word(), word()
    if first != 0 or count != last + 1 or not 1 <= count <= 64:
        raise ValueError('Unsupported hunk table')
    sizes = [word() for _ in range(count)]
    if any(v & 0xc0000000 or v > (1 << 20) for v in sizes):
        raise ValueError('Unsupported filesystem allocation requirements')
    offsets, template = [], bytearray()
    for length in sizes:
        offsets.append(len(template))
        template += struct.pack('>II', length + 2, 0) + bytes(length * 4)
    links = []
    for i in range(count - 1):
        at = offsets[i] + 4
        struct.pack_into('>I', template, at, (offsets[i+1] + 4) // 4)
        links.append(at)
    relocs = []
    for current in range(count):
        kind, length = word(), word()
        if kind not in (1001, 1002, 1003) or length > sizes[current]:
            raise ValueError('Unsupported filesystem hunk payload')
        if kind != 1003:
            end = pos + length * 4
            if end > len(data):
                raise ValueError('Truncated hunk payload')
            template[offsets[current]+8:offsets[current]+8+length*4] = data[pos:end]
            pos = end
        while True:
            kind = word()
            if kind == 1010:
                break
            if kind == 1004:
                while True:
                    n = word()
                    if not n:
                        break
                    target = word()
                    if target >= count or n > len(template) // 4:
                        raise ValueError('Bad hunk relocation table')
                    for _ in range(n):
                        offset = word()
                        if offset & 1 or offset + 4 > sizes[current] * 4:
                            raise ValueError('Bad hunk relocation offset')
                        at = offsets[current] + 8 + offset
                        struct.pack_into('>I', template, at,
                                         (u32(template, at) + offsets[target] + 8) & 0xffffffff)
                        relocs.append(at)
            elif kind in (1008, 1009):
                if kind == 1009:
                    while True:
                        n = word()
                        if not n:
                            break
                        pos += n * 4
                        word()
                else:
                    pos += word() * 4
                if pos > len(data):
                    raise ValueError('Truncated hunk metadata')
            else:
                raise ValueError(f'Unsupported hunk record {kind}')
    return bytes(template), links, relocs


def prepare(hdf, kick, out):
    out.mkdir(parents=True, exist_ok=True)
    rdb, parts, filesystems = read_rdb(hdf)
    normalized = normalize_kick(kick.read_bytes())
    (out/'kick-normalized.bin').write_bytes(normalized)
    if len(filesystems) != 1:
        raise ValueError('First SD boot supports a shared filesystem for all partitions')
    dostype, fs = next(iter(filesystems.items()))
    flat, links, relocs = flatten_hunk(fs['data'])
    (out/'filesystem.bin').write_bytes(flat)
    config = [f'.equ HDF_START, {HDF_START}', f'.equ HDF_SECTORS, {hdf.stat().st_size // SECTOR}',
              f'.equ RDB_CRC32, {zlib.crc32(rdb)}',
              f'.equ FS_SIZE, {len(flat)}', f'.equ FS_VERSION, {fs["version"]}',
              f'.equ FS_DOSTYPE, {dostype}', f'.equ PART_COUNT, {len(parts)}']
    (out/'m5_sd_config.inc').write_text('\n'.join(config)+'\n')
    mount = ['.balign 4', 'fs_links:', '.long '+','.join(map(str, links+[-1])),
             'fs_relocs:', '.long '+','.join(map(str, relocs+[-1])), '.balign 4', 'partitions:']
    for part in parts:
        name = part['name']
        if not name.isalnum():
            raise ValueError('Partition name must be alphanumeric for ROM mount table')
        mount += [f'.long name_{name} - rom_start', f'.long {part["flags"]}',
                  '.long '+','.join(str(v) for v in part['env'])]
    for part in parts:
        mount += [f'name_{part["name"]}: .asciz "{part["name"]}"', '.balign 4']
    (out/'mounts.inc').write_text('\n'.join(mount)+'\n')
    report = dict(hdf=str(hdf), hdf_size=hdf.stat().st_size, rdb_sha256=sha(rdb),
                  kick_source=str(kick), kick_source_sha256=sha(kick.read_bytes()),
                  kick_normalized_sha256=sha(normalized), kick_normalized=normalized != kick.read_bytes(),
                  hdf_start_lba=HDF_START, partitions=parts,
                  filesystem_dostype=f'{dostype:08x}', filesystem_version=fs['version'],
                  filesystem_template_bytes=len(flat), relocations=len(relocs), seglist_links=len(links),
                  bootable_on_hardware=False, hardware_validation='PENDING')
    (out/'input-report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hdf',type=Path,required=True)
    parser.add_argument('--kick',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.hdf,args.kick,args.out),indent=2))
