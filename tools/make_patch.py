#!/usr/bin/env python3
"""Make patch/if1-tc2068.ips from the genuine IF1 v2 ROM and the port.

    python3 tools/make_patch.py [ORIGINAL.rom [PORTED.rom]]

Defaults: build/if1-v2.rom (from make_port.py --stock) and
build/if1-tc2068.rom.  Also writes patch/if1-tc2068.sha1 with the checksums
apply_patch.py checks.  Each IPS record holds only changed bytes, so the patch carries
none of the original ROM's bytes.
"""
import hashlib, os, sys, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2_CRC = 0xBB66DD1E


def ips(src, dst):
    assert len(src) == len(dst)
    out = bytearray(b'PATCH')
    i = 0
    while i < len(src):
        if src[i] == dst[i]:
            i += 1
            continue
        j = i
        k = i
        while j < len(src) and j - k < 1:
            if src[j] != dst[j]:
                k = j
            j += 1
        end = k + 1
        while end > i:
            chunk = dst[i:end][:0xFFFF]
            if i == 0x454F46:          # 'EOF' offset can't be a record
                raise SystemExit('record at offset EOF')
            out += i.to_bytes(3, 'big') + len(chunk).to_bytes(2, 'big') + chunk
            i += len(chunk)
        i = end
    out += b'EOF'
    return bytes(out)


def main():
    a = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'if1-v2.rom')
    b = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'build', 'if1-tc2068.rom')
    src, dst = open(a, 'rb').read(), open(b, 'rb').read()
    if zlib.crc32(src) != V2_CRC:
        raise SystemExit(f'{a} is not the IF1 v2 ROM (CRC32 {zlib.crc32(src):08x})')
    p = ips(src, dst)
    os.makedirs(os.path.join(ROOT, 'patch'), exist_ok=True)
    out = os.path.join(ROOT, 'patch', 'if1-tc2068.ips')
    open(out, 'wb').write(p)
    with open(os.path.join(ROOT, 'patch', 'if1-tc2068.sha1'), 'w') as f:
        f.write(f'{hashlib.sha1(src).hexdigest()}  if1-2.rom (input, CRC32 {zlib.crc32(src):08x})\n')
        f.write(f'{hashlib.sha1(dst).hexdigest()}  if1-tc2068.rom (output, CRC32 {zlib.crc32(dst):08x})\n')
    changed = sum(x != y for x, y in zip(src, dst))
    print(f'{out}: {len(p)} bytes, {changed} bytes changed')


if __name__ == '__main__':
    main()
