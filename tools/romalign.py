#!/usr/bin/env python3
"""Find TC2068 home-ROM addresses that match 48K ROM entry points.
Usage: romalign.py ADDR [ADDR...]   (hex, 48K ROM addresses)
Needs z80dasm, the 48K ROM ($ROM48) and the TC2068 ROM 0 ($TC2068ROM).  Both
ship with Fuse: by default they are taken from the roms folder next to the
Fuse binary ($FUSE, else fuse on the PATH) or from its share/fuse folder.
Matches the instruction sequence starting at ADDR (N instructions) in both
z80dasm listings, with ROM-internal addresses and relative jumps wildcarded."""
import re, subprocess, sys, os
def listing(path):
    out = subprocess.run(['z80dasm', '-a', '-t', '-g', '0', path], capture_output=True, text=True).stdout
    ins = []
    for line in out.splitlines():
        m = re.match(r'\s+(.*?)\s*;([0-9a-f]{4})\s', line)
        if not m: continue
        op, addr = m.group(1).strip(), int(m.group(2), 16)
        def rep(mm):
            v = int(mm.group(1), 16)
            return '*' if v < 0x4000 and v > 0xff else mm.group(0)
        norm = re.sub(r'0?([0-9a-f]+)h', rep, op)
        norm = re.sub(r'\$[+-]\d+', '$*', norm)
        ins.append((addr, norm, op))
    return ins
def rom(env, name):
    if os.environ.get(env):
        return os.environ[env]
    import shutil
    exe = os.path.realpath(shutil.which(os.environ.get('FUSE', 'fuse')) or 'fuse')
    for d in (os.path.join(os.path.dirname(exe), 'roms'),
              os.path.join(os.path.dirname(os.path.dirname(exe)), 'share', 'fuse')):
        if os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    raise SystemExit(f'set {env} to {name} (it comes with Fuse)')
A = listing(rom('ROM48', '48.rom'))
B = listing(rom('TC2068ROM', 'tc2068-0.rom'))
idxA = {a: i for i, (a, _, _) in enumerate(A)}
N = int(os.environ.get('N', '6'))
for h in sys.argv[1:]:
    x = int(h, 16)
    if x not in idxA: print(f'{h}: not an instruction boundary'); continue
    i = idxA[x]; pat = [n for _, n, _ in A[i:i+N]]
    hits = [B[j][0] for j in range(len(B)-N) if [n for _, n, _ in B[j:j+N]] == pat]
    print(f'{x:04X} {"; ".join(o for _,_,o in A[i:i+3])[:60]:60s} -> {" ".join(f"{h:04X}" for h in hits) or "NONE"}')
