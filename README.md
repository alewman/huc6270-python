<!-- SPDX-License-Identifier: MIT -->
# huc6270-python

> **Lineage:** **huc6270-python** → huc6270-rust → huc6270-rust-fast · pinned by
> pcengine-python (and through it supergrafx-python, pcenginecd-python) and pcfx-python ·
> fixes start in huc6270-python and flow down by merges ·
> [family charter](https://github.com/alewman/emulator-lineage/blob/main/docs/charter.md)

The Hudson HuC6270 is the video chip of NEC's PC Engine (1987, the TurboGrafx-16 abroad): the
SuperGrafx has two of them, and so does the PC-FX. It owns the video memory, draws a scrolling
background of 8x8 tiles and the sprites over it, and tells the processor when things happen on
the screen. This repository is that chip in plain Python, written to be read: each rule in the
code names the document it comes from. It is the specification the family's PC Engine and PC-FX
emulators use for this chip.

**Choose this repository** to learn how the chip works or to build a machine in Python. It is
one chip, not a console: it produces rows of numbers, not a picture, and it needs a host to
give it its timing. To run a game, use
[pcengine-python](https://github.com/alewman/pcengine-python), which is built on it. For a Rust
program use [huc6270-rust](https://github.com/alewman/huc6270-rust).

## What the chip does in a PC Engine

The processor reaches the chip through four addresses: one selects a register, two carry a
16-bit value a byte at a time. Through them a game fills the chip's own memory (32,768 16-bit
words in a PC Engine) with tile pictures, a map of which tile goes where, and sprite pictures,
and sets the scroll position and the size and place of the picture. Video memory can only be
reached at certain moments of each line, so the chip makes the processor wait when it asks at
the wrong one. A table of 64 sprites is copied from video memory into the chip when vertical
blanking begins, on request or every frame.

For every dot of every line the chip puts out nine bits: a colour number and whether it came
from a sprite. A second chip, the HuC6260 colour encoder (not in this repository), holds the
palette, turns those bits into colour, and supplies the dot clock and the sync pulses that
drive this chip's line counter. The chip raises one interrupt line to the processor for the
events a game enables: the start of vertical blanking, a chosen scan line (how games split the
screen), a collision with sprite 0, too many sprites on a line, and the end of either of the
two block copies it can make within its own memory by itself ("DMA").

## What works, and what does not

**Works.** The register file and the processor's port, the access moments and the wait signal,
the line and frame timing from the programmed periods, the background with scrolling, the
sprites with their priority, collision and overflow, both DMAs, burst mode (a frame with both
layers switched off), and the status and interrupt flags. Three options for the PC-FX: a 16-bit port, the display
pin as a tenth output bit, and 65,536 words of video memory.

**Not here.** Colours, sync generation and the picture itself (the HuC6260, in pcengine-python);
the SuperGrafx's priority chip that combines two of these; the processor. The host calls the
chip at the start of each line and collects each line's row; `tests/raster.py` is the smallest
such host.

**Not known.** Nothing here was run on a real console. The rules rest on Hudson's manual and
Charles MacDonald's hardware notes, on MAME's permissively licensed source read as a
description where both are silent, and in a few places on values fitted to make named tests
pass: the dot at which vertical blanking is flagged (`vblank_lead`) is FITTED to photographs
of a test program on a real console, judged by eye, and the dots at which the raster counter is
compared and the scroll is taken are FITTED to another emulator's behaviour. The processor's wait
while sprites are fetched has one emulator (Mesen2) and Hudson's table for it, and another emulator
(Beetle PCE) against it; no console has judged it. Exactly when in a
line the processor's accesses are served, and what the chip draws on the line where the display
starts, are open (docs/status.md, "Open"). The three PC-FX options are each a HYPOTHESIS: no document gives the
PC-FX's video memory size, and no PC-FX measurement was available. Version 0.1.0, not on PyPI.

## A short example

Python 3.11 or newer (CPython or PyPy), no dependencies.

```console
git clone https://github.com/alewman/huc6270-python
cd huc6270-python
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
```

```python
from huc6270_python import Vdc
from huc6270_python import regs as r


def register(vdc, number, value):  # what a game does: select, low byte, high byte
    vdc.write(0, number, 0)  # the last argument is the time, in master-clock ticks
    vdc.write(2, value & 0xFF, 0)
    vdc.write(3, value >> 8, 0)


vdc = Vdc()  # the PC Engine's defaults
register(vdc, r.MAWR, 0x0100)  # the video-memory address to write at
register(vdc, r.VRW, 0x1234)  # the word; it is stored when its high byte arrives
assert vdc.vram[0x100] == 0x1234
assert vdc.regs.value[r.MAWR] == 0x0101  # and the address has stepped on by one
```

To get a picture, a host calls `hsync(mclk, divider)` as each line starts and `vsync()` on the
line where the vertical sync falls, runs the chip with `catch_up(mclk)` and `next_event()`, and
takes each line with `pixel_row(dots)`. `Vdc(hold=..., serve=...)` receives the processor's
waits; [docs/board.md](docs/board.md) lists every constructor argument.

## How it is tested, and what each test proves

| Test | Its answers came from | Passing shows | It cannot show |
| --- | --- | --- | --- |
| 55 unit tests of the wait while sprites are fetched | Hudson's table for the dots a pattern takes (DOC), Mesen2 run as a closed box for the rest (OBSERVED), worked out by hand | the code does what the table says and what was observed on that one emulator | that a console waits at all: Beetle PCE does not. In the game that shows the wait best, 19 of 21 changed frames came nearer to Mesen2: that is agreement with the rule's own source, not a second witness |
| 104 other unit tests: the port (18), timing (43), pictures (25), the host's options (18) | Hudson's HuC6270 manual and MacDonald's notes (DOC; MacDonald says he tested on a console), worked out by hand; where in a line the raster and blanking flags rise and the scroll is taken, from two other emulators run as closed boxes (OBSERVED) | the code does what those documents say, and what was observed | that the documents or the emulators are complete or right; real timing |
| 100 faults put into the code on purpose, one at a time (`scripts/seeded_faults.py`) | this repository | 100 of 100 are caught by a unit test: the tests can fail | anything about the chip |
| huc6270-rust's 80 generated cases | this code | the Rust version does what this one does | anything about the chip |
| Whole-machine checks in pcengine-python: test programs, pictures, comparisons with other emulators | named there, each with its judge | how the chip behaves inside a console | see that repository; an emulator is a detector of disagreement, not the hardware |

The first two rows pass on CPython 3.14 and PyPy 3.11. The others are run and recorded in their own repositories.
[docs/status.md](docs/status.md) has each command, count and date.

```console
.venv/bin/python -m pytest -q                            # about 3 s
.venv/bin/python -I scripts/seeded_faults.py --jobs 2    # about a minute; copies go under $TMPDIR
scripts/gate.sh                                          # lint, both, and PyPy (.venv-pypy)
```

## Where it sits in the family

This is one of a family of emulators that keeps three versions of each part. The Python one
(this) is the specification, where hardware behaviour is defined and corrected;
[huc6270-rust](https://github.com/alewman/huc6270-rust) transcribes it line by line and must
match it on every value and every row;
[huc6270-rust-fast](https://github.com/alewman/huc6270-rust-fast) makes that faster without
changing a result. A bug found in a Rust version is reported here, fixed here, and carried
down. The chip was written inside pcengine-python and broken out, with its history, on
2026-12-07, when a second machine needed it.
[pcengine-python](https://github.com/alewman/pcengine-python) depends on it at commit
`a7170c4`, and supergrafx-python and pcenginecd-python are built on that board; pcfx-python
depends on the same commit. huc6270-rust follows the earlier commit `bd8ac38`: the 65,536-word
option has not been carried to Rust.

## More to read

- [docs/board.md](docs/board.md): what a host supplies, argument by argument, and the three
  PC-FX options.
- [docs/status.md](docs/status.md): the checks, with commands, counts and dates; what is open.
- [docs/provenance.md](docs/provenance.md): where the code came from and what informed it.
- [NOTICE.md](NOTICE.md), [CHANGELOG.md](CHANGELOG.md).
- The chip explained at length, with its open questions: pcengine-python's `docs/vdc.md`.

## Licence and credits

MIT ([LICENSE](LICENSE)). Notices for what informed it: [NOTICE.md](NOTICE.md); provenance:
[docs/provenance.md](docs/provenance.md).

The behaviour comes from Hudson Soft's HuC6270 manual, Charles MacDonald's pcetech.txt, the
PCEdev wiki, and MAME's `huc6270.cpp` and `huc6260.cpp` (BSD-3-Clause, copyright Wilbert Pol), read as a
description where the first two are silent: no code was transcribed, and the notice is in
NOTICE.md. The PC-FX options were written from PC-FX_Info's HuC6270 pinout (MIT) and trap15's
PC-FX pages, as pcfx-python cites them. The package was written in pcengine-python's clean
rewrite of 2026-11-19 and contains no code from the GPL and LGPL emulators those documents cite
(Mednafen, Beetle PCE, Mesen2, Geargrafx, the MiSTer core, MAME's GPL files): they were run as
closed boxes only, never read.
