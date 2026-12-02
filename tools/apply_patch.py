#!/usr/bin/env python3
"""Make the TC2068 Interface 1 ROM from your own IF1 v2 ROM.

    python3 tools/apply_patch.py if1-2.rom [if1-tc2068.rom]

The input must be the 8 KB ZX Interface 1 ROM, version 2 (CRC32 bb66dd1e),
read from your own Interface 1 or otherwise legally obtained.  Any other
ROM (version 1, an edited v2) is refused.  The result is checked against the expected checksum
before it is written.  patch/if1-tc2068.ips is a plain IPS patch, so any IPS
tool gives the same result; this script only adds the checks.
"""
import hashlib, os, sys, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH = os.path.join(ROOT, 'patch', 'if1-tc2068.ips')
SUMS = os.path.join(ROOT, 'patch', 'if1-tc2068.sha1')


def apply_ips(data, patch):
    if patch[:5] != b'PATCH':
        raise SystemExit('not an IPS patch')
    out = bytearray(data)
    i = 5
    while patch[i:i + 3] != b'EOF':
        off = int.from_bytes(patch[i:i + 3], 'big')
        size = int.from_bytes(patch[i + 3:i + 5], 'big')
        i += 5
        if size:
            chunk = patch[i:i + size]
            i += size
        else:                                   # RLE record
            run = int.from_bytes(patch[i:i + 2], 'big')
            chunk = patch[i + 2:i + 3] * run
            i += 3
        if off + len(chunk) > len(out):
            raise SystemExit('patch writes past the end of the ROM')
        out[off:off + len(chunk)] = chunk
    return bytes(out)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    src_path = sys.argv[1]
    dst_path = sys.argv[2] if len(sys.argv) > 2 else 'if1-tc2068.rom'
    sums = [l.split()[0] for l in open(SUMS)]
    src = open(src_path, 'rb').read()
    crc = zlib.crc32(src)
    if len(src) != 8192:
        raise SystemExit(f'{src_path}: {len(src)} bytes, expected 8192')
    if hashlib.sha1(src).hexdigest() != sums[0]:
        raise SystemExit(f'{src_path} is not the Interface 1 v2 ROM (CRC32 {crc:08x}); '
                         'the patch needs v2 (CRC32 bb66dd1e)')
    out = apply_ips(src, open(PATCH, 'rb').read())
    if hashlib.sha1(out).hexdigest() != sums[1]:
        raise SystemExit('patched ROM has the wrong checksum - patch file damaged?')
    open(dst_path, 'wb').write(out)
    print(f'wrote {dst_path} (CRC32 {zlib.crc32(out):08x})')


if __name__ == '__main__':
    main()
