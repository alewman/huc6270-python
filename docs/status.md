<!-- SPDX-License-Identifier: MIT -->
# Status

Every rung, its command, its count, and the commit and date it was measured. Tier: `x-python`,
the specification of the HuC6270. Nothing here ran on a real console; the hardware evidence is
tagged in the modules, and the boards that pin the core judge it again (below).

## Rungs

| Rung | Command | Count | Measured |
| --- | --- | --- | --- |
| Lint | `.venv/bin/ruff check . && .venv/bin/ruff format --check .` (ruff 0.16.8) | clean | the extraction commit, 2026-12-07 |
| Unit tests, CPython 3.14.4 | `nice .venv/bin/pytest -q` | 64 passed | the extraction commit, 2026-12-07 |
| Unit tests, PyPy 7.3.23 (3.11) | `PYPY_GC_NURSERY=1M nice .venv-pypy/bin/pytest -q` | 64 passed | the extraction commit, 2026-12-07 |
| Seeded faults | `TMPDIR=<on /data> nice .venv/bin/python -I scripts/seeded_faults.py --jobs 2` | **46/46 caught**, no equivalent mutants | the extraction commit, 2026-12-07 |
| The whole gate | `TMPDIR=<on /data> nice scripts/gate.sh` | all of the above | the extraction commit, 2026-12-07 |

The tests: `test_port.py` (18, moved from pcengine-python: the bus port, the VRAM port, the read
buffer, the slot wait), `test_timing.py` (16: the frame, the vertical blanking flag and its
position, the raster compare, the periods, the display start and width, burst mode, the cropped
row), `test_pictures.py` (16: background, BXR/BYR, layer enables, sprite priority, order,
collision and overflow, both DMAs, the CPU slot), `test_board_options.py` (14: the line geometry
parameters, the 16-bit port with the word/byte-pair property, raw pixels).

### `vram_words` (2026-12-08)

| Rung | Command | Count | Measured |
| --- | --- | --- | --- |
| Lint | `.venv/bin/ruff check . && .venv/bin/ruff format --check .` | clean | 2026-12-08 |
| Unit tests, CPython 3.14 and PyPy 3.11 | `pytest -q` | **68 passed** each (three new: the parameter, the upper half as memory or mirror, tiles, sprites and the SAT DMA from above $8000) | 2026-12-08 |
| Seeded faults | `scripts/seeded_faults.py --jobs 2` | **49/49 caught** (three new) | 2026-12-08 |

The default (0x8000) leaves every PC Engine path as it was.

## Downstream: the boards' gates on this core

pcengine-python (and supergrafx-python, pcenginecd-python through it) repinned to this core on
2026-12-07 with every gate unchanged: their docs/status.md. The Rust transcription is
huc6270-rust (its own docs/status.md: 80 generated lockstep cases against this core, identical,
all at `bd8ac38`), with its fast fork huc6270-rust-fast.

## Open

- U21 (the PC-FX's 16-bit port and its `8/16` pin level), DISP's exact timing: HYPOTHESIS until a
  PC-FX measurement or a document shows them.
- The rules carried from pcengine-python keep their own open items (U1 slot phase, U3 the line
  drawn at the display start, U19 the vertical blanking's place, C7, C30): see the modules.
