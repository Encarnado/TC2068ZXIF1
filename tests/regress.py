#!/usr/bin/env python3
"""Regression tests for the TC2068 Interface 1 ROM, run headless in Fuse.

    python3 tests/regress.py [name ...]

Each test boots a TC2068 with the IF1 (FUSE_IF1_DECODE=full, i.e. the IF1
port decoding fixed in the bus adaptor - see README), a fresh copy of
tests/blank.mdr in drive 1, types a script and checks the screen text.
Screens go to tests/out/<name>.png/.txt.
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'out')
# the ROM under test: $IF1ROM, else the build output, else the patched ROM
# that tools/apply_patch.py writes in the project folder
ROM = os.environ.get('IF1ROM') or next(
    (p for p in (os.path.join(ROOT, 'build', 'if1-tc2068.rom'),
                 os.path.join(ROOT, 'if1-tc2068.rom')) if os.path.exists(p)),
    os.path.join(ROOT, 'if1-tc2068.rom'))
FMT = 'e0|t"m";1;"TC2068"~|w1200|'

TESTS = [
    # name, quit frame, script, expected screen lines (substrings, in order)
    ('boot', 400, 'tp1+1~', ['2', '0 OK, 0:1']),
    ('format_cat', 2500, FMT + 'e9|t1~', ['TC2068', '126', '0 OK']),
    ('save_load_prog', 4600, FMT + 't10p"HELLO FROM MDR"~|w100|ts*"m";1;"prog"~|w500|'
     'ta~|w300|tj*"m";1;"prog"~|w500|tk~|w100|e9|t1~|w300',
     ['10 PRINT "HELLO FROM MDR"', 'TC2068', 'prog', '0 OK']),
    ('streams', 4200, FMT + 'e4|t4,"m";1;"data"~|w300|tp#4;"HELLO STREAM"~|w100|e5|t4~|w400|'
     'e4|t5,"m";1;"data"~|w300|ti#5;a$~|w200|tpa$~|w50|e5|t5~|w300|e9|t1~|w300',
     ['HELLO STREAM', 'TC2068', 'data', '0 OK']),
    ('code_screen_verify', 4000, FMT + 'tp"SCREEN TEST"~|w30|ts*"m";1;"scr"|ek|t~|w400|'
     'ts*"m";1;"rom"|xi|t0,1000~|w400|er|t*"m";1;"rom"|xi|t~|w600|e9|t1~|w400',
     ['SCREEN TEST', 'TC2068', 'rom', 'scr', '0 OK']),
    ('erase_notfound', 4300, FMT + 'tp"SCREEN TEST"~|w30|ts*"m";1;"rom"|xi|t0,1000~|w400|'
     'e7|t"m";1;"rom"~|w300|tj*"m";1;"rom"~|w600', ['File not found']),
    ('merge', 4600, FMT + 't10p"LINE A"~|w50|ts*"m";1;"a"~|w500|ta~|w300|t20p"LINE B"~|w50|'
     'et|t*"m";1;"a"~|w600|tk~|w100', ['10 PRINT "LINE A"', '20 PRINT "LINE B"', '0 OK']),
    ('autorun', 4400, FMT + 't10p"AUTORUN OK"~|w50|ts*"m";1;"run"|e3|t10~|w500|@reset|w400|tr~|w800',
     ['AUTORUN OK', '0 OK, 10:1']),
    ('move_clear', 4600, FMT + 'e4|t4,"m";1;"data"~|w300|tp#4;"LINE ONE"~|w60|tp#4;"LINE TWO"~|w60|'
     'e5|t4~|w400|tv~|w30|e6|t"m";1;"data"^#2~|w600|e4|t6,"m";1;"x"~|w300|tx#~|w200|tp#6;1~|w100',
     ['LINE ONE', 'LINE TWO', 'O Invalid stream']),
    ('program', 4400, FMT + 't10|e4|t4,"m";1;"f":|tp#4;"IN PROG":|e5|t4~|w50|t20|e9|t1:|tp"END"~|w50|tr~|w900',
     ['TC2068', 'f', 'END', '0 OK, 20:2']),
    ('tape_break', 600, 'tj""~|w200|kCS+ |w100', ['D BREAK - CONT repeats']),
    ('rs232_t', 1200, 'e4|t4,"t"~|w100|tp#4;"HELLO RS232"~|w200|e5|t4~|w100|tp"DONE"~', ['DONE', '0 OK']),
]


def run(name, quit_at, script, expect):
    mdr = os.path.join(OUT, name + '.mdr')
    shutil.copy(os.path.join(HERE, 'blank.mdr'), mdr)
    extra = ['--interface1', '--rom-interface-1', ROM, '--microdrive-file', mdr]
    if name == 'rs232_t':
        tx, rx = os.path.join(OUT, 'rs232_tx.bin'), os.path.join(OUT, 'rs232_rx.bin')
        open(tx, 'w').close(); open(rx, 'w').close()
        extra += ['--rs232-tx', tx, '--rs232-rx', rx]
    env = dict(os.environ, FUSE_IF1_DECODE='full')
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'run.py'),
                        os.path.join(OUT, name), str(quit_at), script] + extra,
                       capture_output=True, text=True, env=env, timeout=900)
    lines = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    pos = 0
    for e in expect:
        while pos < len(lines) and e not in lines[pos]:
            pos += 1
        if pos == len(lines):
            return False, lines
        pos += 1
    if name == 'rs232_t':
        data = open(os.path.join(OUT, 'rs232_tx.bin'), 'rb').read()
        if not data.startswith(b'HELLO RS232\r'):
            return False, [repr(data)]
    return True, lines


def main():
    os.makedirs(OUT, exist_ok=True)
    want = sys.argv[1:]
    fails = 0
    for t in TESTS:
        if want and t[0] not in want:
            continue
        ok, lines = run(*t)
        print(f'{"PASS" if ok else "FAIL"}  {t[0]}')
        if not ok:
            fails += 1
            print('      screen: ' + ' | '.join(lines[-8:]))
    print(f'{fails} failed' if fails else 'all passed')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
