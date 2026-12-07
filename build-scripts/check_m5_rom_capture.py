#!/usr/bin/env python3
"""Compare physical M5 ROM probe captures with a local 512 KiB ROM file."""

import argparse
import hashlib
import json
from pathlib import Path
import re

from m5_cpld_status import ROM_READ_ADDRESSES


def compare_capture(capture, rom):
    if len(rom) != 512 * 1024:
        raise ValueError("This probe expects a 512 KiB physical ROM reference")
    swapped = bytearray(rom)
    swapped[0::2], swapped[1::2] = rom[1::2], rom[0::2]
    capture = capture.replace("\r", "")
    blocks = re.findall(r'\[RR\] SAMPLE 1 BEGIN\n(.*?)\[RR\] SAMPLE COMPLETE[^\n]*', capture, re.S)
    result = {"rom_sha256":hashlib.sha256(rom).hexdigest(), "runs":[], "pass":False}
    for block in blocks:
        phases = re.findall(r'\[RR\] SAMPLE ([12]) BEGIN\n(.*?)\[RR\] SAMPLE \1 END',
                            "[RR] SAMPLE 1 BEGIN\n" + block, re.S)
        actual = []
        for phase, body in phases:
            pairs = re.findall(r'\[RR\] READ=([0-9A-F]{8})\s+\[RR\] DATA=([0-9A-F]{8})', body)
            actual.append([(int(a,16),int(v,16)) for a,v in pairs])
        addresses_ok = (len(phases) == 2 and [p for p,_ in phases] == ["1","2"] and
                        all([a for a,_ in sample] == list(ROM_READ_ADDRESSES) for sample in actual))
        stable = addresses_ok and actual[0] == actual[1]
        matches = []
        for name, reference in (("file byte order",rom), ("swapped bytes in each word",swapped)):
            expected = [(a,int.from_bytes(reference[(a & 0x7ffff):(a & 0x7ffff)+2],"big"))
                        for a in ROM_READ_ADDRESSES]
            if stable and actual[0] == expected:
                matches.append(name)
        run = {"addresses_ok":addresses_ok, "stable":stable, "matching_formats":matches,
               "words_per_sample":len(actual[0]) if actual else 0,
               "pass":bool(matches)}
        if stable:
            words = dict(actual[0])
            run["reset_vectors"] = {"initial_SP":f"{words[0]<<16 | words[2]:08X}",
                                     "initial_PC":f"{words[4]<<16 | words[6]:08X}"}
        result["runs"].append(run)
    result["complete_runs"] = len(blocks)
    result["incomplete_runs"] = capture.count("[RR] SAMPLE 1 BEGIN") - len(blocks)
    result["pass"] = bool(blocks) and not result["incomplete_runs"] and all(r["pass"] for r in result["runs"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom",type=Path,required=True)
    parser.add_argument("--uart",type=Path,required=True)
    args = parser.parse_args()
    result = compare_capture(args.uart.read_text(encoding="utf-8-sig"),args.rom.read_bytes())
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["pass"] else 1)


if __name__ == "__main__":
    main()
