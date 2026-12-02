#!/usr/bin/env python3
"""Drive Fuse headless: python3 tools/run.py OUTNAME QUITFRAME SCRIPT [fuse args...]
SCRIPT is a list of steps separated by '|':
  w<n>        wait n frames
  t<text>     type text (one key per char; '~' = ENTER)
  k<a+b>      press chord, e.g. kCS+SS (E mode), kSS+9
  e<key>      E-mode SYMBOL SHIFT keyword: e9 CAT, e0 FORMAT, e4 OPEN #,
              e5 CLOSE #, e6 MOVE, e7 ERASE, et MERGE, er VERIFY
  @x=y        harness UI action
Writes OUTNAME.scr / .png / .txt."""
import os, sys, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# FUSE: the Fuse binary (default: fuse on the PATH); TC2068ROM: the TC2068
# ROM 0 image scrtext.py uses to read the screen font
FUSE = os.environ.get('FUSE', 'fuse')
def _rom():
    if os.environ.get('TC2068ROM'):
        return os.environ['TC2068ROM']
    import shutil   # next to the Fuse binary (a build tree) or in its share dir
    exe = os.path.realpath(shutil.which(FUSE) or FUSE)
    for d in (os.path.join(os.path.dirname(exe), 'roms'),
              os.path.join(os.path.dirname(os.path.dirname(exe)), 'share', 'fuse')):
        if os.path.exists(os.path.join(d, 'tc2068-0.rom')):
            return os.path.join(d, 'tc2068-0.rom')
    raise SystemExit('set TC2068ROM to the TC2068 ROM 0 (tc2068-0.rom from Fuse)')
TC2068ROM = _rom()
out, quit_at, script = sys.argv[1], int(sys.argv[2]), sys.argv[3]
extra = sys.argv[4:]
f = 150; keys = []
# '^' types the TO keyword (SYMBOL SHIFT + F)
SHIFTED = {'"': ['SS', 'p'], '^': ['SS', 'f'], ',': ['SS', 'n'], ';': ['SS', 'o'], ':': ['SS', 'z'],
           '*': ['SS', 'b'], '#': ['SS', '3'], '=': ['SS', 'l'], '$': ['SS', '4'],
           '(': ['SS', '8'], ')': ['SS', '9'], '+': ['SS', 'k'], '-': ['SS', 'j'],
           '<': ['SS', 'r'], '>': ['SS', 't'], '/': ['SS', 'v'], '.': ['SS', 'm']}
for step in script.split('|'):
    if not step: continue
    if step[0] == 'w': f += int(step[1:])
    elif step[0] == '@': keys.append(f'{f}:{step}'); f += 5
    elif step[0] == 'e':   # E-mode keyword: CS+SS then SS+<key>
        keys += [f'{f}:CS', f'{f}:SS']; f += 10
        keys += [f'{f}:SS', f'{f}:{step[1:]}']; f += 10
    elif step[0] == 'x':   # E-mode unshifted keyword: CS+SS then <key> (xi CODE)
        keys += [f'{f}:CS', f'{f}:SS']; f += 10
        keys.append(f'{f}:{step[1:]}'); f += 10
    elif step[0] == 'k':
        for k in step[1:].split('+'): keys.append(f'{f}:{k}')
        f += 10
    elif step[0] == 't':
        for ch in step[1:]:
            if ch == '~': keys.append(f'{f}:CR'); f += 25; continue
            if ch in SHIFTED:
                for k in SHIFTED[ch]: keys.append(f'{f}:{k}')
            elif ch.isupper(): keys += [f'{f}:CS', f'{f}:{ch.lower()}']
            elif ch == ' ': keys.append(f'{f}: ')
            else: keys.append(f'{f}:{ch}')
            f += 10
env = dict(os.environ)
env.setdefault('FUSE_IF1_DECODE', 'full')
env.update(FUSE_AUTOKEY=','.join(keys), FUSE_AUTOQUIT=str(quit_at),
           FUSE_AUTODUMP=f'4000:1b00:{out}.scr')
cmd = [FUSE, '--machine', os.environ.get('MACHINE', '2068'), '--no-sound', '--speed', os.environ.get('SPEED', '3000')] + extra
r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
sys.stderr.write(r.stderr[-2000:])
subprocess.run([sys.executable, os.path.join(HERE, 'scr2png.py'), out + '.scr', out + '.png'])
txt = subprocess.run([sys.executable, os.path.join(HERE, 'scrtext.py'), out + '.scr',
                      TC2068ROM], capture_output=True, text=True).stdout
open(out + '.txt', 'w').write(txt); print(txt)
