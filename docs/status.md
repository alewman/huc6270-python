<!-- SPDX-License-Identifier: MIT -->
# Status

Every check, its command, its count, and the commit and date it was measured. This repository
is the Python specification of the HuC6270. Nothing here ran on a real console; the hardware
evidence is tagged in the modules, and the machines that depend on the core judge it again
(below).

## Checks

| Check | Command | Count | Measured |
| --- | --- | --- | --- |
| Lint | `.venv/bin/ruff check . && .venv/bin/ruff format --check .` (ruff 0.16.8) | clean | `a7170c4`, 2026-12-22 |
| Unit tests, CPython 3.14.4 | `nice .venv/bin/pytest -q` | 68 passed | `a7170c4`, 2026-12-22 (and 2026-12-08) |
| Unit tests, PyPy 3.11 (7.3.23) | `PYPY_GC_NURSERY=1M nice .venv-pypy/bin/pytest -q` | 68 passed | `a7170c4`, 2026-12-22 (and 2026-12-08) |
| Seeded faults | `TMPDIR=<a folder with room> nice .venv/bin/python -I scripts/seeded_faults.py --jobs 2` | **49/49 caught**, no equivalent mutants (62 s) | `a7170c4`, 2026-12-22 (and 2026-12-08) |
| The whole gate | `TMPDIR=<a folder with room> nice scripts/gate.sh` | all of the above | 2026-12-08; on 2026-12-22 its four parts were run one by one, in a new clone |

`a7170c4` is the head of `main`, so every row is measured on the current code.

The tests: `test_port.py` (18, moved from pcengine-python: the bus port, the VRAM port, the read
buffer, the slot wait), `test_timing.py` (16: the frame, the vertical blanking flag and its
position, the raster compare, the periods, the display start and width, burst mode, the cropped
row), `test_pictures.py` (16: background, BXR/BYR, layer enables, sprite priority, order,
collision and overflow, both DMAs, the CPU slot), `test_board_options.py` (18: the line geometry
parameters, the 16-bit port with the word/byte-pair property, raw pixels, `vram_words`). Their
expected values come from Hudson's manual and MacDonald's pcetech (DOC), as each module cites;
none comes from a capture of a chip.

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

There is no upstream core.

## Branches

`main` equals the public repository's `main` (`a7170c4`). Two local branches, `author-respect`
(at `66c4284`) and `next-due` (at `bba2fa3`), point at ancestors of `main` and hold nothing
`main` lacks. `docs-2026-12-22` is local and not pushed.

## Open

- U21 (the PC-FX's 16-bit port and its `8/16` pin level), DISP's exact timing: HYPOTHESIS until a
  PC-FX measurement or a document shows them.
- The rules carried from pcengine-python keep their own open items (U1 slot phase, U3 the line
  drawn at the display start, U19 the vertical blanking's place, C7, C30): see the modules.
- No continuous integration is set up in this repository; the gate is run by hand.
