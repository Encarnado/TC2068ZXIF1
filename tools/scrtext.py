# scrtext.py SCR ROM  -> prints the screen as text, matching the 8x8 cells
# against the ROM character set (TC2068 home ROM font at 3D00h).
import sys
d = open(sys.argv[1], 'rb').read()
rom = open(sys.argv[2], 'rb').read()
font = {bytes(rom[0x3d00 + i*8: 0x3d08 + i*8]): chr(32+i) for i in range(96)}
for row in range(24):
    s = ''
    for col in range(32):
        cell = bytes(d[((row & 0x18) << 8) | (row & 7) << 5 | col | (l << 8)] for l in range(8))
        c = font.get(cell)
        if c is None:
            inv = bytes(255 - b for b in cell); c = font.get(inv)
            c = c.lower() if c and c.isalpha() else (c or '?')
        s += c
    print(s.rstrip())
