#!/usr/bin/env python3
"""Build the TC2068 port of the ZX Interface 1 v2 ROM.

Reads src/if1-v2-original.asm (Geoff Wearmouth's disassembly, assembles to
the genuine if1-2.rom, CRC32 bb66dd1e), applies the patches below and writes
build/if1-tc2068.asm and build/if1-tc2068.rom.

Every IF1 label Lxxxx is kept at address xxxx (checked after assembly), so the
port is a set of in-place changes plus new code in the ROM's free holes.
Padding before a fixed label is added automatically.

Usage: python3 tools/make_port.py [--stock]   (--stock: just reassemble v2)
"""
import os, re, subprocess, sys, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src', 'if1-v2-original.asm')
BUILD = os.path.join(ROOT, 'build')

# ---------------------------------------------------------------------------
# Memory layout on the TC2068
# ---------------------------------------------------------------------------
# The TS2068/TC2068 uses 5CB6h-5CCBh for its own system variables (ERRLN,
# SYSCON, MSTBOT, VIDMOD, STRMN ...) and leaves 5CCCh-5EE9h reserved and
# unused.  IF1's 58-byte block (FLAGS3 ... COPIES, 5CB6h-5CEFh on the
# Spectrum) moves to 5D00h-5D39h; no MAKE-ROOM, CHANS stays at 6840h.
# Below it sit two tiny RAM routines the port needs:
#   5CF7h PROBE  LD A,(HL) / LD DE,(0000h) / RET   (read a byte in whatever
#                bank raised the error, and chunk 0's signature)
#   5CFDh F3S    CB xx C9                          (BIT/SET/RES n,(HL))
SV_OLD, SV_NEW = 0x5CB6, 0x5D00
SV_END = 0x5CEF
RAMDEF = 0x5CF7
PROBE = 0x5CF7
F3S = 0x5CFD
FLAGS3 = 0x5D00

# ---------------------------------------------------------------------------
# 48K ROM -> TC2068 HOME ROM entry points (see docs/rom-map.md)
# ---------------------------------------------------------------------------
CALBAS_MAP = {
    0x0010: 0x0010,  # PRINT-A (JP PRINT-A-2 = 11EDh)
    0x0018: 0x0018,  # GET-CHAR
    0x0020: 0x0020,  # NEXT-CHAR
    0x0030: 0x0030,  # BC-SPACES
    0x007B: PROBE,   # TEMP-PTR3 'ld a,(hl): ret' -> RAM probe (see START-4)
    0x02BF: 0x02E1,  # KEYBOARD
    0x0C10: 0x0745,  # PO-TOKENS
    0x0D4D: 0x0888,  # TEMPS
    0x0D6B: 0x08A6,  # CLS
    0x0D6E: 0x08A9,  # CLS-LOWER
    0x0ECD: 0x0A23,  # COPY-BUFF
    0x0F85: 0x0AEB,  # ADD-CHRX (inside ADD-CHAR)
    0x15E6: 0x11E1,  # INPUT-AD
    0x1601: 0x1230,  # CHAN-OPEN
    0x1655: 0x12BB,  # MAKE-ROOM
    0x16B0: 0x133F,  # SET-MIN
    0x16BF: 0x134E,  # SET-WORK
    0x16EB: 0x13A8,  # CLOSEX (RESTORE-STREAM)
    0x1727: 0x141B,  # STR-DATA1
    0x19E5: 0x174D,  # RECLAIM-1
    0x19E8: 0x1750,  # RECLAIM-2
    0x19FB: 0x1768,  # E-LINE-NO
    0x1C82: 0x1BE5,  # EXPT-1NUM
    0x1C8C: 0x1BEF,  # EXPT-EXP
    0x1CE6: 0x1C51,  # USE-ZERO
    0x1E94: 0x1F1E,  # FIND-INT1
    0x1E99: 0x1F23,  # FIND-INT2
    0x1F05: 0x1FBB,  # TEST-ROOM
    0x28B2: 0x2C70,  # LOOK-VARS
    0x2BF1: 0x2FAF,  # STK-FETCH
    0x2C8D: 0x304B,  # ALPHA
    0x2D28: 0x30E6,  # STACK-A
    0x2DE3: 0x31A1,  # PRINT-FP
}
# Other main-ROM addresses that appear as immediate operands
IMM_MAP = {
    0x15FE: 0x1202,  # CALL-SUB return address (after CALL CALL-JUMP)
    0x16C5: 0x1354,  # SET-STK
    0x1349: 0x0F19,  # MAIN-4: print ", line:stmt" and finish the report
    0x1BF4: 0x1B4A,  # STMT-NEXT
    0x1B7D: 0x1AC0,  # STMT-R-1
    0x107F: 0x0BE5,  # ED-ERROR (INPUT detection)
}

def h(v):
    return '$%04X' % v


def mechanical(lines):
    out = []
    for ln in lines:
        code, sep, comment = ln.partition(';')
        # 1. relocate the IF1 system variables
        def sv(m):
            v = int(m.group(1), 16)
            if SV_OLD <= v <= SV_END:
                return h(v - SV_OLD + SV_NEW)
            return m.group(0)
        code = re.sub(r'\$(5C[0-9A-F]{2})\b', sv, code)
        # 2. FLAGS3 bit operations: FD CB 7C op  ->  CALL F3OP / DEFB op
        m = re.match(r'^(L[0-9A-F]{4}:)?(\s*)(BIT|SET|RES)\s+(\d),\(IY\+\$7C\)\s*$', code)
        if m:
            base = {'BIT': 0x46, 'RES': 0x86, 'SET': 0xC6}[m.group(3)]
            op = base + 8 * int(m.group(4))
            lab = m.group(1) or ''
            out.append(f'{lab}{m.group(2) or "        "}CALL    F3OP            ; TC2068: {m.group(3)} {m.group(4)},(FLAGS3)')
            out.append(f'        DEFB    ${op:02X}             ; {sep}{comment}'.rstrip())
            continue
        # 3. main-ROM routine addresses after RST 10H (CALBAS)
        m = re.match(r'^(\s*DEFW\s+)\$([0-9A-F]{4})(\s*)$', code)
        if m and 'main' in comment:
            v = int(m.group(2), 16)
            if v in CALBAS_MAP and CALBAS_MAP[v] != v:
                code = f'{m.group(1)}{h(CALBAS_MAP[v])}{m.group(3)}'
                comment = f' TC2068 (was ${v:04X}){comment}'
        # 4. other main-ROM addresses
        m = re.search(r'\$([0-9A-F]{4})\b', code)
        if m and re.match(r'^\s*(L[0-9A-F]{4}:)?\s*LD\s+(HL|DE),', code):
            v = int(m.group(1), 16)
            if v in IMM_MAP:
                code = code.replace(m.group(0), h(IMM_MAP[v]))
                comment = f' TC2068 (was ${v:04X}){comment}'
        out.append(code + (sep + comment if sep else ''))
    return out


class Src:
    def __init__(self, text):
        self.lines = text.split('\n')

    def find(self, pattern, start=0):
        r = re.compile(pattern)
        hits = [i for i in range(start, len(self.lines)) if r.search(self.lines[i])]
        return hits

    def one(self, pattern, start=0):
        hits = self.find(pattern, start)
        if len(hits) != 1 and start == 0:
            raise SystemExit(f'pattern {pattern!r}: {len(hits)} hits')
        if not hits:
            raise SystemExit(f'pattern {pattern!r}: no hits after {start}')
        return hits[0]

    def replace_range(self, first, last, new):
        """replace lines first..last inclusive with new (list or str)"""
        if isinstance(new, str):
            new = new.strip('\n').split('\n')
        self.lines[first:last + 1] = new

    def replace_line(self, pattern, new, start=0):
        i = self.one(pattern, start)
        self.replace_range(i, i, new)
        return i

    def text(self):
        return '\n'.join(self.lines)


def ff_hole(src, label_after):
    """index range of the DEFB $FF run that ends just before label_after"""
    j = src.one(r'^' + label_after + r':')
    i = j - 1
    while i > 0 and not re.match(r'^\s*DEFB\s+\$FF', src.lines[i]):
        i -= 1
    last = i
    while re.match(r'^\s*DEFB\s+\$FF', src.lines[i - 1]) or re.match(r'^\s*(;.*)?$', src.lines[i - 1]):
        i -= 1
    while not re.match(r'^\s*DEFB\s+\$FF', src.lines[i]):
        i += 1
    return i, last


CHEND_SRC = '''
; TC2068: HL := address of the channels end-marker.  The TS2068 keeps
; DATADD's terminator byte between the marker and PROG (NEW sets DATADD to
; CHANS+15h, PROG to CHANS+16h), so the marker is at PROG-2, not PROG-1.
CHEND:  LD      HL,($5C53)      ; PROG
        DEC     HL              ;
        DEC     HL              ;
        RET                     ;
'''.strip('\n').split('\n')

TSTCODE_SRC = '''
; TC2068: TEST-CODE continued.  Z for 'Invalid file name' (0Eh), 'Invalid
; I/O device' (12h - TS2068 OPEN of a channel it does not know) and
; 'Invalid stream' (17h).  A = code - 1Bh.
TSTCODE: CP     $F3             ;
        JP      Z,CLHOOK        ; 0Eh: maybe a TS2068 CLOSE of an IF1 stream
        CP      $F7             ;
        RET     Z               ;
        CP      $FC             ;
        RET                     ;
'''.strip('\n').split('\n')


def asm_len(lines):
    n = {'CP': 2, 'RET': 1, 'LD': 3, 'DEC': 1, 'JP': 3}
    return sum(n[l.split()[1] if l.split()[0].endswith(':') else l.split()[0]] for l in lines
               if l.strip() and not l.strip().startswith(';'))


def patch(src):
    # --- RST 00 / MAIN-ROM: FLAGS3 := 0 without IY (HL is free here) -------
    i = src.one(r'^L0000:')
    assert 'LD      (IY+$7C),$00' in src.lines[i + 1]
    src.replace_range(i + 1, i + 1, [
        f'        LD      HL,{h(FLAGS3)}       ; TC2068: FLAGS3 is beyond IY+127,',
        '        LD      (HL),L          ; and its low byte is zero.'])

    # --- REP-MSG: same --------------------------------------------------------
    i = src.one(r'^L0260:\s+LD\s+\(IY\+\$7C\),\$00')
    src.replace_range(i, i, [
        f'L0260:  LD      HL,{h(FLAGS3)}       ; TC2068: clear FLAGS3 (HL is free)',
        '        LD      (HL),L          ;'])

    # --- START-4: read the code with the RAM probe, decline foreign banks -----
    i = src.one(r'DEFW\s+\$5CF7\s')          # the remapped TEMP-PTR3 call
    j = src.one(r'LD\s+\(\$5C3A\),A', i)
    src.replace_range(j, j, [
        '        CALL    CHKBANK         ; TC2068: ERR_NR := A unless the RST 8',
        '                                ; came from the EXROM or a cartridge.'])

    # --- TEST-CODE: also take report J (TS2068 OPEN of an unknown channel) ---
    i = src.one(r'^\s+CP\s+\$F3\s+; was it \$0D')
    assert 'JR      Z,L00FB' in src.lines[i + 1]
    k = src.one(r'^\s+CP\s+\$FC\s+; was it \$17', i)
    assert 'JP      NZ,L0028' in src.lines[k + 1]
    src.replace_range(i, k + 1, [
        '        CALL    TSTCODE         ; TC2068: Z if F, J or O report',
        '        JR      Z,L00FB         ; forward, if so, to COPYCHADD',
        '        JP      L0028           ; else to ROMERR',
        '        DEFB    $FF'])

    # --- CRT-VARS: fixed block in the TS2068 reserved area --------------------
    i = src.one(r'^L01F7:')
    j = src.one(r'^L0242:')
    new = f'''
L01F7:  PUSH    AF              ; TC2068: the IF1 variables live at 5D00h,
        LD      A,({h(SV_NEW + 3)})    ; in the area the TS2068 reserves for
        CP      $21             ; new system variables. SBRT starts with
        JR      Z,VAREXIST      ; LD HL,nn (21h) once they exist.
        PUSH    BC              ;
        PUSH    DE              ;
        LD      HL,RAMDEF       ; RAM routines + default values
        LD      DE,{h(RAMDEF)}       ;
        LD      BC,SVDEFLEN     ;
        LDIR                    ;
        LD      A,$01           ;
        LD      ({h(SV_END - SV_OLD + SV_NEW)}),A       ; COPIES := 1
        LD      (IY+$77),$50    ; set NMI_ADD_hi to eighty.
        LD      (IY+$76),$00    ; set NMI_ADD_lo to zero.
        POP     DE              ;
        POP     BC              ;
        POP     AF              ;
        RET                     ;

;; VAR-EXIST
VAREXIST: POP    AF              ;
        CALL    F3OP            ; RES 1,(FLAGS3)
        DEFB    $8E             ;
        RET                     ;

;; RAMDEF
RAMDEF: LD      A,(HL)          ; PROBE ({h(PROBE)}): the byte at HL and the
        LD      DE,($0000)      ; first two bytes of chunk 0, in the bank
        RET                     ; that is paged when called via CALBAS.
        DEFB    $CB,$00,$C9     ; F3S ({h(F3S)}): CB op / RET
'''
    src.replace_range(i, j - 1, new)
    # length of RAMDEF + SV-DEFS; the table follows RAMDEF wherever it lands
    i = src.one(r'^L0242:')
    src.lines[i] = src.lines[i].replace('L0242:', 'SVDEFS:')
    src.lines.insert(i, 'SVDEFLEN: EQU   $0013 + 9')

    # --- 1708h: the TC2068 ROM has CP 22h here (EACH-STMT, statement skip) ---
    #     The trap must be transparent: do that CP and go back to 170Ah.
    i = src.one(r'^L1708:')
    j = src.one(r'^L1718:')
    src.replace_range(i, j - 1, '''
L1708:  CP      $22             ; TC2068: same instruction as the HOME ROM
        PUSH    HL              ; (EACH-STMT) - the M1 fetch here paged this
        LD      HL,$170A        ; ROM in.  Resume at 170Ah in the HOME ROM,
        EX      (SP),HL         ; flags and registers intact.
        JP      L0700           ;
''')

    # --- free-memory checks: the TS2068 stack is BELOW the BASIC area -------
    #     (MSTBOT 6200h, CHANS 6840h), so 'SBC HL,SP' always says no room.
    #     Compare against RAMTOP, as the TS2068 TEST-ROOM does.
    for out in ('L0F9E', 'L119A'):
        i = src.one(r'JP\s+NC,' + out)          # the SBC HL,SP / JP NC pair
        assert any('SBC     HL,SP' in l for l in src.lines[i - 4:i])
        first = i
        while 'LD      HL,($5C65)' not in src.lines[first]:   # LD HL,(STKEND)
            first -= 1
        hole = {'L0F9E': TSTCODE_SRC, 'L119A': CHEND_SRC}[out]
        hole = hole + ['        DEFB    $FF'] * (11 - asm_len(hole))
        src.replace_range(first, i, [
            '        CALL    ROOMCHK         ; TC2068: room below RAMTOP ?',
            f'        JP      C,{out}         ; jump, if not, to OUTMEM',
            f'        JR      RC_{out}        ; (11 bytes freed here)'] + hole +
            [f'RC_{out}:'])

    # --- new channels go before the channels end-marker at PROG-2 -----------
    for lab in ('L0B17', 'L0F52', 'L10F1'):
        i = src.one(r'^' + lab + r':\s+LD\s+HL,\(\$5C53\)')
        j = i + 1
        while not re.match(r'^\s+DEC\s+HL', src.lines[j]):
            j += 1
        src.replace_range(i, j, [
            f'{lab}:  CALL    CHEND           ; TC2068: HL = channels end-marker',
            '        NOP                     ; (PROG-2 on the TS2068)'])
    # --- CLOSE # on the TC2068 ------------------------------------------------
    # The TC2068 ROM has no 1708h trap point in CLOSE.  Its CLOSE-2 looks the
    # channel's type byte (chan+4) up in a K/S/P table with no end check, and
    # for 'M','N','T','B' runs on into code that RETs into the streams table.
    # With type byte CBh the lookup lands on RST 8 / DEFB 0Eh at 1470h, which
    # pages this ROM in: CLHOOK finishes the CLOSE.  So every IF1 channel a
    # stream can reach carries CBh; the real type is told by the high byte of
    # the shadow output address (chan+6): 0Ch T, 0Dh B, 0Eh N, 12h M.
    # Temporary channels keep 'M'+80h / 'N'+80h for RCL-T-CH.
    i = src.one(r'^L0B6B:')                  # TCHAN-DAT
    k = src.one(r'DEFB\s+\$54\s', i)
    src.replace_line(r'DEFB\s+\$54\s', '        DEFB    $CB             ; TC2068: type byte (was "T")', i)
    src.replace_line(r'LD\s+\(HL\),\$42', '        LD      (HL),$CB        ; TC2068: type byte (was "B")')
    i = src.one(r'^L0FA3:')                  # NCHAN_DAT
    src.replace_line(r'DEFB\s+\$4E\s', '        DEFB    $CB             ; TC2068: type byte (was "N")', i)
    i = src.one(r'^L0F46:')                  # OP-TEMP-N
    src.replace_line(r'SET\s+7,\(IX\+\$04\)', '        LD      (IX+$04),$CE    ; TC2068: temporary "N"', i)
    src.replace_line(r'^L1AE9:\s+RES\s+7,\(IX\+\$04\)',
                     'L1AE9:  LD      (IX+$04),$CB    ; TC2068: permanent M: type CBh')
    # "is it an M channel" scans: test the shadow output address instead
    for lab in ('L10B3', 'L11D0', 'L1482'):
        i = src.one(r'^' + lab + r':')
        j = src.one(r'LD\s+A,\(IX\+\$04\)', i)
        assert 'AND     $7F' in src.lines[j + 1] and 'CP      $4D' in src.lines[j + 2]
        src.replace_range(j, j + 2, [
            '        LD      A,(IX+$06)      ; TC2068: high byte of the shadow',
            '        NOP                     ; output address: 12h for any',
            '        NOP                     ; "M" channel, temporary or not',
            '        CP      $12             ;'])
    # CLOSE dispatch
    i = src.one(r'^L1741:')
    a = i
    while 'LD      ($5C51),HL' not in src.lines[a]:
        a -= 1
    b = src.one(r'ADD\s+HL,DE', i)
    src.replace_range(a + 1, b, [
        '        LD      DE,$0006        ; TC2068: the type is the high byte',
        '        ADD     HL,DE           ; of the shadow output address',
        '        LD      A,(HL)          ;',
        'L1741:  INC     HL              ;',
        '        INC     HL              ;',
        '        INC     HL              ; HL -> length, as before',
        '        NOP                     ;',
        '        NOP                     ;',
        '        NOP                     ;'])
    src.replace_line(r'CP\s+\$54\s+; compare to "T"', '        CP      $0C             ; TC2068: "T" channel ?')
    src.replace_line(r'^L175C:\s+CP\s+\$4E', 'L175C:  CP      $0E             ; TC2068: "N" channel ?')
    src.replace_line(r'^L176B:\s+CP\s+\$4D', 'L176B:  CP      $12             ; TC2068: "M" channel ?')
    # RMERR-2: drop the 'run' anti-BREAK reset, put CLHOOK there
    i = src.one(r'^L0040:')
    j = src.one(r'CALL\s+L17B7', i)
    k = src.one(r'^L0066:')
    src.replace_range(j + 1, k - 1, [
        '        JR      L0068           ; TC2068: to ST-ERROR (the v2 trick that',
        '                                ; reset on BREAK while loading "run"',
        '                                ; made room for CLHOOK)',
        '',
        '; TC2068: report 0Eh with HL -> 1471h and CLOSE\'s return 13A8h on the',
        '; stack: the TC2068 CLOSE-2 met an IF1 channel (type byte CBh).',
        '; Stack: TSTCODE return, AF, stream pointer, 13A8h.',
        'CLHOOK: LD      A,H             ;',
        '        CP      $14             ;',
        '        JR      NZ,NOCL         ;',
        '        LD      HL,$0006        ;',
        '        ADD     HL,SP           ;',
        '        LD      A,(HL)          ;',
        '        CP      $A8             ;',
        '        JR      NZ,NOCL         ;',
        '        LD      A,($5CCB)       ; TS2068 STRMN: stream being closed',
        '        CALL    F3OP            ; RES 1,(FLAGS3): signal CLOSE',
        '        DEFB    $8E             ;',
        '        CALL    L1718           ; routine CLOSE',
        '        JP      L05C1           ; END1: next statement'])
    i = src.one(r'^L0030:')
    j = i + 1
    while not re.match(r'^\s+DEFB\s+\$FF', src.lines[j]):
        j += 1
    src.replace_range(j, j + 1, ['NOCL:   XOR     A               ; TC2068: not a CLOSE - Z: let',
                                 '        RET                     ; COPYCHADD have it'])

    # --- MERGE: ME-CTRLX is in the EXROM on the TC2068 (not yet) -------------
    i = src.one(r'DEFW\s+\$08CE')
    assert 'RST     10H' in src.lines[i - 1]
    src.replace_range(i - 1, i, [
        '        CALL    MRGTR           ; TC2068: merge loop is in the EXROM'])
    # MRGTR lives in the 13 bytes of the never-used report 0Bh text
    # ("er mismatch e").  REP-MSG finds report n by CPIR for byte n in this
    # table, so the code must hold no byte 0Ch-17h (reports after 0Bh).
    i = src.one(r'DEFM\s+"er mismatch e"')
    src.replace_range(i, i, '''
; TC2068: MERGE.  Run the EXROM ME-CONTRL loop from 0713h (LD DE,(PROG))
; with HL -> the loaded data.  The HOME ROM's DOSAVE tail at 254Bh pushes
; BC as the EXROM address and calls CALL_BANK (either dispatcher copy,
; per VIDMOD).  CALL_BANK uses IX.
MRGTR:  PUSH    IX              ;
        LD      BC,$0726        ; 0713h without a byte 0Ch-17h:
        SRL     C               ; C = 13h
        RST     10H             ; CALBAS
        DEFW    $254B           ; DOSAVE + 4: PUSH BC, FEFEh ... CALL_BANK
        POP     IX              ;
        RET                     ;''')

    # --- new code in the hole before UNPAGE (06DFh..06FFh) -------------------
    a, b = ff_hole(src, 'L0700')
    src.replace_range(a, b, f'''
; TC2068: FLAGS3 is out of IY reach.  CALL F3OP / DEFB op does op (the second
; byte of a CB xx (HL) instruction) on FLAGS3, keeping all registers and
; giving the flags BIT/SET/RES would.  4 bytes, like FD CB 7C op.
F3OP:   EX      (SP),HL         ; HL -> op byte
        PUSH    AF              ;
        LD      A,(HL)          ;
        LD      ({h(F3S + 1)}),A       ;
        INC     HL              ;
        POP     AF              ;
        EX      (SP),HL         ; continue after the op byte
        PUSH    HL              ;
        LD      HL,{h(FLAGS3)}       ;
        CALL    {h(F3S)}           ; CB op / RET in RAM
        POP     HL              ;
        RET                     ;

; TC2068: CHKBANK found the RST 8 was not in the HOME ROM.  Give that bank its
; own error routine back: resume at 000Bh, after the LD HL,(CH_ADD) that every
; bank has at 0008h, with the stack and AF as they were.
DECLINE: POP    AF              ; drop CHKBANK's AF
        POP     AF              ; drop return into START-4
        EX      (SP),HL         ; stack: error address, HL = saved AF
        PUSH    HL              ;
        POP     AF              ;
        LD      HL,$000B        ;
        PUSH    HL              ;
        LD      HL,($5C5D)      ; as LD HL,(CH_ADD) at 0008h left it
                                ; and fall into UNPAGE: RET to 000Bh
''')
    # pad DECLINE so it ends exactly at 0700h
    j = src.one(r'^DECLINE:')
    src.lines[j:j] = ['DECLPAD:']

    # --- CHKBANK in the hole before 1708h ---------------------------------------
    a, b = ff_hole(src, 'L1708')
    src.replace_range(a, b, '''
; TC2068: called from START-4 with A = error/hook code, DE = chunk 0 signature
; from PROBE.  The HOME ROM starts DI / XOR A (F3 AF); the EXROM F3 18.
CHKBANK: LD     ($5C3A),A       ; ERR_NR
        PUSH    AF              ;
        LD      A,D             ;
        CP      $AF             ;
        JP      NZ,DECLINE      ;
        POP     AF              ;
        RET                     ;
''')

    # --- new code in the freed CRT-VARS space ----------------------------------
    i = src.one(r'^;; RAMDEF')
    src.lines[i:i] = '''
; TC2068: room for BC more bytes?  Carry set if not.  STKEND + BC + 80
; must stay below RAMTOP (the stack is not above free memory on a TS2068).
ROOMCHK: LD     HL,($5C65)      ; STKEND
        ADD     HL,BC           ;
        RET     C               ;
        LD      BC,$0050        ;
        ADD     HL,BC           ;
        RET     C               ;
        LD      BC,($5CB2)      ; RAMTOP
        SBC     HL,BC           ; carry if below RAMTOP
        CCF                     ;
        RET                     ;

'''.strip('\n').split('\n')
    return src


def assemble(text, name):
    asm = os.path.join(BUILD, name + '.asm')
    rom = os.path.join(BUILD, name + '.rom')
    # z80asm wants 'L0000:' labels and no TASM #defines / .end
    t = re.sub(r'(?m)^#define.*$', '', text)
    t = re.sub(r'(?m)^(L[0-9A-F]{4})([ \t])', r'\1:\2', t)
    t = re.sub(r'(?m)^\.end', ';.end', t)
    t = re.sub(r'(?m)^(L[0-9A-F]{4})::', r'\1:', t)
    open(asm, 'w').write(t)
    r = subprocess.run(['z80asm', '-i', asm, '-o', rom, '-L'], capture_output=True, text=True)
    labels = {}
    errors = []
    for ln in r.stderr.splitlines():
        m = re.match(r'^(\w+):\s+equ \$([0-9a-f]+)', ln)
        if m:
            labels[m.group(1)] = int(m.group(2), 16)
        elif ln.strip():
            errors.append(ln)
    if errors or r.returncode:
        print('\n'.join(errors[:40]))
        raise SystemExit('assembly failed')
    return rom, labels, t


def build(stock=False):
    os.makedirs(BUILD, exist_ok=True)
    text = open(SRC).read()
    if stock:
        rom, labels, _ = assemble(text, 'if1-v2')
        d = open(rom, 'rb').read()
        print(f'{rom}: {len(d)} bytes, CRC32 {zlib.crc32(d):08x}')
        return
    src = Src(text)
    src.lines = mechanical(src.lines)
    patch(src)
    # pad so every Lxxxx label stays at xxxx
    for _ in range(50):
        rom, labels, _ = assemble(src.text(), 'if1-tc2068')
        bad = sorted((v, k) for k, v in labels.items()
                     if re.match(r'^L[0-9A-F]{4}$', k) and v != int(k[1:], 16))
        if not bad:
            break
        v, k = bad[0]
        want = int(k[1:], 16)
        if v > want:
            raise SystemExit(f'{k} at {v:04X}: {v - want} bytes too many before it')
        # code that falls through into a fixed label gets padded before it
        anchor = {'L0700': 'DECLPAD'}.get(k, k)
        i = src.one(r'^' + anchor + r'[:\s]')
        src.lines[i:i] = ['        DEFB    $FF             ; TC2068 padding'] * (want - v)
    else:
        raise SystemExit('padding did not converge')
    d = open(rom, 'rb').read()
    if len(d) != 0x2000:
        raise SystemExit(f'ROM is {len(d)} bytes')
    free = sum(1 for _ in re.finditer(rb'\xff', d))
    print(f'{rom}: CRC32 {zlib.crc32(d):08x}, FF bytes {free}')
    for k in ('F3OP', 'CHKBANK', 'TSTCODE', 'RAMDEF'):
        print(f'  {k} = {labels[k]:04X}')


if __name__ == '__main__':
    build(stock='--stock' in sys.argv)
