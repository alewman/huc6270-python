<!-- SPDX-License-Identifier: MIT -->
# Status

Every check, its command, its count, and the commit and date it was measured. This repository
is the Python specification of the HuC6270. Nothing here ran on a real console; the hardware
evidence is tagged in the modules, and the machines that depend on the core judge it again
(below).

**Branch `farther-2026-12-27`, on top of the next: a second rule UNDER TRIAL** (a CPU access to VRAM takes
6 dots, and none is done in the first 8 dots of the sync; CHANGELOG.md, pcengine-python
docs/vram-access.md). 177 unit tests pass on CPython. 116 of 116 seeded faults are caught, but not in one
run: 111 in the full one, then the five missed ones with new tests, after a small rewrite of the
stop's place; 12 were run again on it. PyPy's unit tests were not run.

**Branch `sprite-fetch-2026-12-23`: a rule UNDER TRIAL** (the CPU waits while sprites are fetched;
CHANGELOG.md). Measured on it, 2026-12-23:

- 159 unit tests (104 and 55 new) pass on CPython 3.14.4 and on PyPy 7.3.20, at `d2bb35e`.
- Seeded faults: **100 of 100 caught** at `d2bb35e`, in five runs of 20 (`--only`), each with its own
  check that the unfaulted copy passes.
- A reviewer's own model of the rule: 0 of 10,101 writes differ in his 26 general cases, and 0 of 13,195
  in the seven with a display as long as the line, no CPU slot in it, or the first and last lines (166
  differed at `1d10266`: a word waiting for a display that runs to the next line's step was given the
  sprites of the line just shown). His scripts, rerun on `d2bb35e`; they are not in this repository.
- Games, at `4f4be67`, before that mend: 24 cards, frames 1 to 600, against Mesen2 (OBSERVED). 19 do not change. Air Zonk is one frame
  nearer throughout. Of the 24 other changed frames (three Barbarian cards, After Burner II) 21 are
  nearer and **3 farther**: two by a write that the game's timer makes late, the third (Barbarian, Amiga
  500, frame 215) without a cause found (pcengine-python docs/sprite-fetch.md, "What it did").
  The whole library has not been run.

The table below is the branch's parent, without the rule.

## Checks

| Check | Command | Count | Measured |
| --- | --- | --- | --- |
| Lint | `.venv/bin/ruff check . && .venv/bin/ruff format --check .` (ruff 0.16.8) | clean | `adadbe0`, 2026-12-23 |
| Unit tests, CPython 3.14.4 | `nice .venv/bin/pytest -q` | 104 passed | `adadbe0`, 2026-12-23 |
| Unit tests, PyPy 3.11 (7.3.20) | `PYPY_GC_NURSERY=1M nice .venv-pypy/bin/pytest -q` | 104 passed | `adadbe0`, 2026-12-23 |
| Seeded faults | `TMPDIR=<a folder with room> nice .venv/bin/python -I scripts/seeded_faults.py --jobs 1` | **72/72 caught**, no equivalent mutants | `adadbe0`, 2026-12-23 |
| The whole gate | `TMPDIR=<a folder with room> nice scripts/gate.sh` | all of the above | 2026-12-08; on 2026-12-22 and 2026-12-23 its four parts were run one by one |
| Whole-machine pictures with the rules of `ee7c482` and of `adadbe0` | pcengine-python's docs/raster-line.md, the two "What games do with it" | there | 2026-12-23 |

`adadbe0` is the last commit that changed the code. Before it, at `ee7c482`: 88 tests on both
interpreters and 67 of 67 faults (2026-12-23); at `a7170c4`: 68 and 49 of 49 (2026-12-08 and
2026-12-22).

The tests: `test_port.py` (18, moved from pcengine-python: the bus port, the VRAM port, the read
buffer, the slot wait), `test_timing.py` (43: the frame, the vertical blanking flag and its
place, the raster compare and its place, the periods, the display start and width, burst mode,
the cropped row), `test_pictures.py` (25: background, BXR/BYR and the scroll's place, layer
enables, sprite priority, order, collision and overflow, both DMAs, the CPU slot),
`test_board_options.py` (18: the line geometry parameters, the 16-bit port with the word/byte-pair
property, raw pixels, `vram_words`). Their expected values come from Hudson's manual and
MacDonald's pcetech (DOC), as each module cites; the places of the two flags and the scroll come from two emulators run as closed boxes (OBSERVED). None
comes from a capture of a chip.

The README's example (a word written to video memory through the port) was extracted and run on
2026-12-22 at `a7170c4`.

### The record before `vram_words` (the extraction commit `bd8ac38`, 2026-12-07)

64 unit tests passed on CPython 3.14.4 and PyPy 7.3.23 (`test_board_options.py` was 14), and
46 of 46 seeded faults were caught. `a7170c4` (2026-12-08) added the parameter, three tests
(four cases: the parameter, the upper half as memory or mirror, tiles, sprites and the SAT DMA
from above $8000) and three faults. The default (0x8000) leaves every PC Engine path as it was.

## Downstream (2026-12-22)

- **pcengine-python** (and supergrafx-python, pcenginecd-python through it) moved to this core
  on 2026-12-07 with every result unchanged (their docs/status.md) and depends on `a7170c4`
  (its `pyproject.toml`). **pcfx-python** depends on `a7170c4` too.
- **huc6270-rust**, the Rust transcription, follows `bd8ac38` (its `scripts/fetch_reference.sh`):
  80 generated cases against this core, identical (its docs/status.md). **Waiting to travel:**
  `a7170c4`'s `vram_words`. Neither huc6270-rust nor huc6270-rust-fast has the parameter (no
  such name in their `src/`, 2026-12-22). The PC Engine machines use the default and are not
  affected; a Rust PC-FX would need the carry first.
- **Waiting to travel since 2026-12-23:** `ee7c482` (the raster compare and the scroll's place) and
  `adadbe0` (the blanking flag's place, the first line's scroll at large HDS), which change what every
  machine does and what it saves: each must raise its save-state number. Only pcengine-python was run
  with them. supergrafx-python, pcenginecd-python and pcfx-python still pin `a7170c4` and need their
  own gates; the list for the Rust versions is in pcengine-python's docs/raster-line.md.

There is no upstream core.

## Branches

`main` equals the public repository's `main` (`a7170c4`). Two local branches, `author-respect`
(at `66c4284`) and `next-due` (at `bba2fa3`), point at ancestors of `main` and hold nothing
`main` lacks. `docs-2026-12-22` is local and not pushed.

## Open

- U21 (the PC-FX's 16-bit port and its `8/16` pin level), DISP's exact timing: HYPOTHESIS until a
  PC-FX measurement or a document shows them.
- The compare's 15 dots and the scroll's 34 are one emulator's numbers. The other one has 4 and 21
  to 24. A timed palette write after a raster interrupt, photographed on a console, would settle it.
- The vertical blanking flag hangs from the display start on two emulators, and so it does here. The
  photographs that place it have one setting, HDS 0 at 5 MHz, and cannot say what it hangs from.
- **The wait while sprites are fetched** (`Vdc.sprite_fetch_end`) rests on Hudson's table and one
  emulator, Mesen2; Beetle PCE has no such wait. A program that times a VRAM write in the horizontal
  blanking, with and without sprites on the line, on a console, would settle it. Two parts are
  HYPOTHESIS: SB is read as the access comes, and the patterns are still read at the line step, so a
  word stored between the fetch's end and that step shows in the line.
- A line's scroll is placed when the sync falls and its display start at the line step, each with HDS
  as it stands then: an HDS write between the two moves one and not the other. Not studied.
- Lines whose programmed characters fall far short of the board's line: both emulators run lines
  of the programmed length; here every line restarts at the sync.
- The rules carried from pcengine-python keep their own open items (U1 slot phase, U3 the line
  drawn at the display start, U19 the vertical blanking's place, C7, C30): see the modules.
- No continuous integration is set up in this repository; the gate is run by hand.
