# scr2png.py IN.scr OUT.png  (6912-byte Spectrum screen; PPM then sips)
import sys, subprocess, os
d = open(sys.argv[1], 'rb').read()
pal = [(0,0,0),(0,0,205),(205,0,0),(205,0,205),(0,205,0),(0,205,205),(205,205,0),(205,205,205),
       (0,0,0),(0,0,255),(255,0,0),(255,0,255),(0,255,0),(0,255,255),(255,255,0),(255,255,255)]
px = bytearray()
for y in range(192):
    for xb in range(32):
        b = d[((y & 0xc0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | xb]
        at = d[6144 + (y >> 3) * 32 + xb]; br = 8 if at & 64 else 0
        ink, pap = pal[(at & 7) + br], pal[((at >> 3) & 7) + br]
        for bit in range(7, -1, -1):
            px += bytes(ink if b >> bit & 1 else pap)
ppm = sys.argv[2] + '.ppm'
open(ppm, 'wb').write(b'P6 256 192 255\n' + px)
subprocess.run(['sips', '-s', 'format', 'png', ppm, '--out', sys.argv[2]], capture_output=True)
os.remove(ppm)
