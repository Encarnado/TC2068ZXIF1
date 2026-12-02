# TC2068ZXIF1 — ZX Interface 1 on a native TC2068

Can a stock Sinclair ZX Interface 1 (microdrives, ZX Net, RS-232) work on a
Timex TC2068 running its own ROM, with only a new IF1 ROM?

**Short answer.** The software half works. `if1-tc2068.rom` is an 8 KB IF1 ROM
for the TC2068 HOME ROM, made by patching your own v2 IF1 ROM (see "Getting
the ROM"). In Fuse it does FORMAT, CAT, SAVE/LOAD/VERIFY/MERGE
(programs, CODE, SCREEN$), ERASE, OPEN #/PRINT #/INPUT #/CLOSE #, MOVE,
CLS #/CLEAR #, RUN autoload, and RS-232 "t" output. Tape still works with it
attached.

The hardware half needs one change outside the ROM. The IF1 decodes only A3 and
A4, so it also answers on the TC2068's own ports F4h (HSR, bank switching) and
F5h/F6h (sound chip). When the TC2068 reads the HSR back, the IF1 drives bit 0
with its network line, and the ROM's bank switching breaks. In Fuse this stops
the TC2068 at boot, with the stock IF1 ROM or this one. No IF1 ROM can fix
it, because it happens while the IF1 is paged out. The fix is one gate in the
bus adaptor, which a TC2068 needs anyway to take a Spectrum peripheral (see
"Hardware" below).

## Getting the ROM

The Interface 1 ROM is Sinclair (now Amstrad) copyright, so this project does
not include it. It ships a **patch** instead. You supply the ROM, read from
your own Interface 1 or otherwise legally obtained, and the patch turns it into
the TC2068 version:

```bash
python3 tools/apply_patch.py if1-2.rom if1-tc2068.rom
```

- The input must be the **v2** Interface 1 ROM: 8192 bytes, CRC32 `bb66dd1e`,
  SHA-1 `5cfb6bca4177c45fefd571734576b55e3a127c08`. Version 1 or edited ROMs are
  refused.
- The output is checked too: CRC32 `2f624aa1`.
- `patch/if1-tc2068.ips` is a plain IPS patch, so any IPS tool (Flips, Lunar IPS
  ...) gives the same file; the script only adds the checks.
- The patch holds only the 888 changed bytes, none of the original ROM's code.

## Files

Published:

| Path | What |
|---|---|
| `patch/if1-tc2068.ips` | The patch (v2 → TC2068) |
| `patch/if1-tc2068.sha1` | SHA-1 of the input and output ROMs |
| `tools/apply_patch.py` | Applies the patch with checks |
| `tools/make_port.py` | Builds the port from the IF1 v2 disassembly (development; every change is written out there) |
| `tools/make_patch.py` | Makes the patch from `build/if1-v2.rom` and `build/if1-tc2068.rom` |
| `tools/romalign.py` | Finds TC2068 HOME ROM addresses of 48K ROM routines (by instruction pattern) |
| `tools/run.py` | Drives Fuse headless (types keys, dumps the screen as `.png` and text) |
| `fuse/fuse-1.10.1-if1-timex.patch` | Adds the IF1 (with the adaptor) to the TC2068/TS2068 in official Fuse 1.10.1 |
| `fuse/fuse-1.10.1-test-harness.patch` | Headless key/quit/dump harness for the tests (test use only) |
| `tests/regress.py` | 12 end-to-end tests in Fuse |
| `tests/blank.mdr` | Blank microdrive cartridge (254 sectors × 543 bytes + write-protect byte) |
| `LICENSE` | GNU GPL v3 |

Kept out by `.gitignore`, because it is not ours to publish:

| Path | What |
|---|---|
| `*.rom` | Any IF1 ROM, stock or patched |
| `src/if1-v2-original.asm` | Geoff Wearmouth's IF1 v2 disassembly; it reassembles to the genuine `if1-2.rom` |
| `docs/*.pdf`, `docs/*.webp` | The Sinclair service manuals and the issue 4 schematic |
| `build/` | Generated ROMs and listings |

Test (uses `$IF1ROM`, else `build/if1-tc2068.rom`, else `if1-tc2068.rom`;
`$FUSE` is a Fuse 1.10.1 built with both patches, see [Fuse](#fuse)):

```bash
FUSE=/path/to/fuse-1.10.1/fuse python3 tests/regress.py
```

Development build, which needs the disassembly in `src/`:

```bash
python3 tools/make_port.py
```

```bash
python3 tools/make_patch.py
```

`make_port.py --stock` reassembles the original v2 ROM to `build/if1-v2.rom`.
Every IF1 label `Lxxxx` stays at address `xxxx`. The script checks this and
pads automatically, so the port is a set of in-place edits plus new code in
free space. 888 bytes differ from v2, and 55 FF bytes are still free.

## Why the stock IF1 ROM fails on the TC2068

The TC2068 HOME ROM is the Spectrum ROM rearranged, plus new code. The IF1 ROM
assumes the 48K ROM almost everywhere:

1. **Main-ROM calls.** IF1 calls about 35 48K routines by absolute address
   (`RST 10h / DEFW addr`), and also uses fixed return addresses (CALL-SUB 15FEh,
   SET-STK, STMT-NEXT, STMT-R-1, the MAIN-4 report tail, ED-ERROR). On the
   TC2068 they are all elsewhere.
2. **The 1708h trap.** An M1 fetch at 1708h pages the IF1 in. That is CLOSE on
   the 48K, but on the TC2068 it is `CP 22h` in the statement-skip loop. That
   loop runs all the time (GO TO, IF, DATA ...).
3. **System variables.** IF1 creates 58 bytes at 5CB6h (FLAGS3 ... COPIES) with
   MAKE-ROOM, because CHANS starts there on a Spectrum. On the TS2068/TC2068,
   5CB6h–5CCBh are TS2068 variables (ERRLN, SYSCON, MSTBOT, VIDMOD, STRMN ...),
   and CHANS is at 6840h.
4. **Memory checks.** IF1 tests free room with `SBC HL,SP`. The TC2068 machine
   stack is *below* BASIC (MSTBOT 6200h), so this always reports
   "Out of memory".
5. **Channel area end.** IF1 adds channels at PROG−1, the channels end-marker on
   a Spectrum. TS2068 NEW sets DATADD to CHANS+15h and PROG to CHANS+16h, so
   there is an extra byte, and the end-marker is at PROG−2.
6. **CLOSE.** There is no trap point in the TC2068 CLOSE. Its CLOSE-2 looks the
   channel letter up in a K/S/P table with no end check. For M/N/T/B it ends up
   RETurning into the streams table (a crash).
7. **OPEN.** The TC2068 OPEN reports an unknown channel as J (Invalid I/O
   device, 12h), not F (0Eh), so IF1 never got to see it.
8. **MERGE.** The merge loop (ME-CONTRL) is in the EXROM on the TC2068, not in
   the HOME ROM.
9. **EXROM errors.** The EXROM (tape code) has its own error restart at 0008h,
   which also pages the IF1 in. With the IF1 paged in, the ROM cannot tell
   which bank raised the error.

## What the port changes

| # | Change |
|---|---|
| 1 | All CALBAS targets and fixed addresses remapped (table in `make_port.py`, found with `romalign.py` and checked against Anderson's TS2068 disassembly) |
| 2 | 1708h repeats the HOME ROM's `CP 22h` and returns to 170Ah through UNPAGE, with registers and flags intact |
| 3 | IF1 variables moved to **5D00h–5D39h**, inside 5CCCh–5EE9h, which the TS2068 reserves for new system variables and never uses. No MAKE-ROOM; CHANS stays put. Two tiny RAM routines sit just below, at 5CF7h |
| 4 | FLAGS3 is now out of IY reach. Each `BIT/SET/RES n,(IY+7Ch)` (4 bytes) became `CALL F3OP / DEFB op` (4 bytes), which runs `CB op` on FLAGS3 through a 3-byte RAM stub |
| 5 | Room checks compare STKEND+BC+80 with RAMTOP, like the TS2068 TEST-ROOM (`ROOMCHK`) |
| 6 | New channels go in at PROG−2 (`CHEND`) |
| 7 | CLOSE: every IF1 channel a stream can reach gets type byte CBh. The TC2068 lookup for CBh lands on `RST 8 / DEFB 0Eh` at 1470h, and `CLHOOK` recognises it (code 0Eh, error at 1471h, CLOSE's return 13A8h on the stack) and runs the IF1 CLOSE. The real channel type is read from the shadow-output address high byte (0Ch T, 0Dh B, 0Eh N, 12h M), so the code stays the same size. Temporary channels keep `'M'+80h`/`'N'+80h` |
| 8 | Report J joins F and O as "maybe an extended command" (`TSTCODE`) |
| 9 | MERGE: `MRGTR` sets BC=0713h (EXROM ME-CONTRL after loading) and calls the HOME ROM's own DOSAVE tail at 254Bh. That pushes the EXROM call and goes through CALL_BANK, whichever copy VIDMOD says is active. It is 13 bytes, placed in the never-used report-0Bh text ("er mismatch e") and built with no byte in 0Ch–17h, so the report lookup still works |
| 10 | Bank check: the error code is read by a RAM probe (`LD A,(HL) / LD DE,(0000h)`) run with the IF1 paged out, so it reads whichever bank raised the error. If chunk 0 does not start F3 AF (HOME), `DECLINE` gives that bank its own error routine back at 000Bh (EXROM tape BREAK and errors, DOCK cartridges) |

Given up for space: the v2 trick that reset the machine on BREAK while loading
"run".

## Test results (Fuse, TC2068, adaptor fix modelled)

`tests/regress.py`, all passing:

- boot, PRINT
- FORMAT + CAT
- SAVE *, NEW, LOAD *, LIST
- OPEN #, PRINT #, CLOSE #, re-OPEN, INPUT #
- SAVE SCREEN$, SAVE CODE, VERIFY CODE
- ERASE, then "File not found"
- MERGE *
- SAVE … LINE, reset, bare RUN autoloads "run"
- MOVE to #2, CLEAR #
- IF1 commands in a running multi-statement program
- tape LOAD "" + BREAK ("D BREAK - CONT repeats", through DECLINE)
- RS-232 "t" channel, including the CR on CLOSE

A tape SAVE with the IF1 attached also works (nested EXROM↔HOME bank calls).

Not tested: ZX Net (needs a second station), the "b" channel, hook codes,
and the TS2068's own ROM (the port is built against `tc2068-0.rom`).

## Hardware

### The port clash (needs the adaptor, not the ROM)

| Port | TC2068 | IF1 (decodes A3=0, A4=1) |
|---|---|---|
| F4h | HSR (chunk→bank), read and written by the bank-switch code | network/RS-232 port |
| F5h | AY register select | same |
| F6h | AY data, joysticks (STICK) | same |

This is confirmed by the IF1 circuit diagram (Sinclair service manual, Fig 1.2
"DSK 12860 issue 4", pages 13–15). Pages 14–15 are the RS-232/network drivers,
the microdrive and expansion connectors and the ROM, with no further I/O
decoding. The ROM IC2 is an EA8364/01, a 24-pin 2364-type 8K mask ROM with
only A0–A12 connected, so it is mirrored at 2000h–3FFFh. Its chip select is
the gate array's /ROM EN (pin 7). Fitting this ROM to a real IF1 therefore
needs a 2764 EPROM on a 24-to-28-pin adaptor (or a 2364-compatible
replacement); 16 KB is not possible without a wire. The decoding detail is on
page 13. A0, A1 and A2 go only to IC3 (74LS260), which decodes M1 fetches for ROM
paging. The gate array IC1 gets A3, A4, A8–A10, A12, A14, A15 and all of
D0–D7. So for I/O it can only look at A3 and A4. Whether it drives more than
bits 0 and 7 on a read of F7h is inside the chip and not shown.

- **Writes.** The IF1 latches bit 0 of every HSR and AY write as its network
  output. This is harmless for the TC2068, but it can upset a ZX Net in use.
- **Reads.** The IF1 drives bit 0 (network input) and bit 7 (RS-232 TXD). With
  the network idle, bit 0 reads 0, so reading the HSR while chunk 0 is on
  EXROM/DOCK gives the wrong value. The TC2068 restores that value and crashes.
  In Fuse, bit 7 alone is harmless and bit 0 alone already hangs the boot
  (`FUSE_IF1_DECODE=d0` / `d7`).

**Fix:** let the IF1 see IORQ only when A0 = A1 = 1. Its ports E7h/EFh/F7h all
have that; F4h/F5h/F6h do not. That is two gates in the Spectrum-bus adaptor:
the IF1's /IORQ = /IORQ OR NAND(A0, A1), i.e. one 74LS00 gate for
NAND(A0, A1) feeding one 74LS32 gate with the CPU's /IORQ. The adaptor also
has to page out the TC2068 ROM through its BE line, the way the Timex FDD
interface pages its ROM. BE (active low) is not a ROM-only disable: it
switches off all the TC2068's internal ROM and RAM, so with BE low the
machine takes nothing off the bus, at any address, display-file RAM
included.

The machine stack (61xxh) is in chunk 3, so this matters. The IF1's /ROMCS
stays asserted the whole time the IF1 is paged in, so wiring it straight to
BE would switch off the RAM as well (stack, system variables, screen) and
crash the machine. BE must be qualified by address:

    BE = /ROMCS(IF1) OR A15 OR A14 OR NOT /IORQ

The /IORQ term keeps BE high during I/O cycles, so a port access with
A15 = A14 = 0 in the high byte (e.g. `IN A,(FEh)` with A=00h) is never caught
by it. That is two
more 74LS32 gates and one spare 74LS00 gate as an inverter.

The TS-Pico card ([timex-sinclair-projects/tspico-hardware](https://github.com/timex-sinclair-projects/tspico-hardware))
replaces the 2068 ROMs by pulling /BE per cycle in the same way, and its bench
notes (`firmware/bringup/README.md`, `hardware/README.md`) give what this
adaptor must respect:

- /BE is finger A29 of the rear connector.
- **Early.** BE asserted about 133 ns into the cycle left the 2068's ROM
  driving the bus and crashed the boot; asserted from A15/A14 it works. The
  formula above is combinational from the address, so it is valid before
  /MREQ falls.
- **Fast release.** The 2068's own pull-up on /BE is weak. An open-drain
  driver let it rise too slowly, and the next RAM cycle lost its write or read
  a wrong opcode. A totem-pole 74LS32 output avoids this. If other cards may
  also pull /BE, use an open-collector gate (74LS03/7406) with a 2.2 kΩ
  pull-up to +5 V, as TS-Pico does.
- The SCLD bank registers survive /RESET, so a crash that leaves chunk 0 on
  the DOCK needs a power cycle. The IF1's own ROM chip is already
confined to 0000h–3FFFh: the gate array qualifies /ROM EN with A14/A15,
otherwise it would clash with RAM on a Spectrum too. Still to check against the
TC2068 schematic: that BE settles before /MREQ, and how refresh cycles to
0000h–3FFFh behave while the IF1 is paged in.

This is the requirement, not a build guide: the connector pinouts, power
(the IF1 takes +5 V, +9 V for the microdrives and +12 V for RS-232 from the
Spectrum bus) and the BE/ROMCS timing are not worked out here yet.

### Check on a real TC2068

Plug the IF1 in through the adaptor and switch on. If it does not boot, the
port clash is real on your hardware. If it does, type this to check the HSR
read-back directly:

```
10 FOR i=0 TO 15: READ b: POKE 40000+i,b: NEXT i
20 PRINT "HSR=";USR 40000
30 DATA 243,62,129,211,244,219,244,71,175,211,244,251,72,6,0,201
```

It switches chunks 0 and 7 to the DOCK with interrupts off, reads port F4h,
and switches back. **129** is correct, as on a TC2068 with nothing attached
(checked in Fuse). **128** means the IF1 cleared bit 0, so the adaptor needs
the gate.

Other notes:

- The Timex FDD interface also uses port EFh, so the two cannot share a bus.
- Software that POKEs IF1 variables at their Spectrum addresses (23734+) must
  use the new ones: base 5D00h = 23808. The Spectrum offset from FLAGS3 is
  unchanged, e.g. BAUD = 23808+13, IOBORD = 23808+16.
- This ROM does not work on a Spectrum.

## Fuse

Official Fuse 1.10.1 does not offer the Interface 1 on the TC2068/TS2068.
`fuse/fuse-1.10.1-if1-timex.patch` adds it, with the bus adaptor modelled:

- `machines/machines_periph.c`: Interface 1 offered on the TC2068/TS2068
  (the TC2048 already had it).
- `peripherals/if1.c`: on the TC2068/TS2068 the IF1 ignores I/O unless A0 and
  A1 are both high, as the adaptor gates its /IORQ. Other machines are
  unchanged.

Build (Fuse 1.10.1 needs libspectrum 1.8.0; the null UI is enough for the
tests, use your usual UI to play):

```bash
cd fuse-1.10.1
patch -p1 < /path/to/TC2068ZXIF1/fuse/fuse-1.10.1-if1-timex.patch
patch -p1 < /path/to/TC2068ZXIF1/fuse/fuse-1.10.1-test-harness.patch
./configure --with-null-ui && make
```

Run it by hand:

```bash
fuse --machine 2068 --interface1 --rom-interface-1 if1-tc2068.rom --microdrive-file tests/blank.mdr
```

All 12 tests pass on Fuse 1.10.1 with libspectrum 1.8.0 and these patches
(checked 2026-12-02). With the port gate taken out the TC2068 hangs at boot,
as the hardware analysis predicts.

The work was first done on a private Fuse fork, which also has a
`FUSE_IF1_DECODE=full|d0d7|d0|d7` switch for the port experiments described
under Hardware; those results come from it.

Fuse quirk: blank cartridges inserted from a file count as formatted, and
Fuse needs both `--rs232-tx` and `--rs232-rx` before it raises DTR.

## References

- `docs/ZX-Interface-1-2-Microdrive-Service-Manual.pdf`: Sinclair service
  manual (circuit diagram Fig 1.2 on pages 13–15), from
  [spectrumforeveryone.com](https://spectrumforeveryone.com/wp-content/uploads/2017/08/ZX-Interface-1-2-Microdrive-Service-Manual.pdf)
- `docs/ZX-Microdrive-IF1-IF2-Service-Manual-scan.pdf`: scan of the original
  Sinclair/Thorn EMI manual (October 1985). Circuit diagram on pages 13–15,
  parts list on pages 36–37: IC1 = GI LA15-302, IC2 = Motorola SCH9288 or
  TMS4764, IC3 = 74LS260
- `docs/IF1-schematic-issue4.webp`: clean redrawn issue 4 circuit diagram
  (IC1 LA15-302, IC2 TMS4764-35NL). It shows the same address wiring.

- Geoff Wearmouth, *Sinclair Interface 1 ROM v2 disassembly*
  (`Sinclair-Interface-1-v2.asm`), the source `tools/make_port.py` patches
- Don Anderson, *Timex Sinclair 2068 ROM Disassembly* (Spectrum routine
  names; system variables and the reserved 5CCCh–5EE9h area, Appendix A)
- [Sinclair Wiki: ZX Interface 1](https://sinclair.wiki.zxnet.co.uk/wiki/ZX_Interface_1),
  [emu198x IF1 crate docs](https://docs.rs/emu198x-peripheral-sinclair-zx-spectrum-interface1/latest/emu198x_peripheral_sinclair_zx_spectrum_interface1/)
  (port decoding)

## Licence

The tools, tests, the IPS patch and the Fuse patches are released under the
GNU General Public License, version 3 (see `LICENSE`). Fuse itself is
"GPL version 2 or later", so the Fuse patches can be used under version 3.
The ZX Interface 1 ROM, the TC2068 ROMs and the Sinclair documents are not
covered and are not included: you supply your own IF1 v2 ROM.
