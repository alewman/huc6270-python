<!-- SPDX-License-Identifier: MIT -->
# huc6270-python

> **Lineage:** **huc6270-python** → huc6270-rust → huc6270-rust-fast · pinned by
> pcengine-python (and through it supergrafx-python, pcenginecd-python) and pcfx-python ·
> fixes start in huc6270-python and flow down by merges ·
> [family charter](https://github.com/alewman/emulator-lineage/blob/main/docs/charter.md)

A readable, pure-Python model of Hudson's **HuC6270** video display controller (the "7up"): the
register file and CPU port, the VRAM access slots and `/BUSY` wait, the line machine (horizontal
and vertical periods on the board's master clock), the background and sprite layers, the two DMAs,
burst mode and the four interrupt flags. Tier `x-python`: the specification.

It was written inside pcengine-python (its `vdc/` package, behind import-boundary tests) and
**broken out with its history on 2026-12-07**, when the second board that needs it arrived:
pcfx-python, whose PC-FX has two HuC6270s on the HuC6261 (Aubrey: "extract the HuC6270"; the
family rule that a chip a second project needs becomes its own core). The model's behaviour is
unchanged by the move: pcengine-python's gates read the same before and after (its docs/status.md).

## What a board supplies

```python
from huc6270_python import Vdc

vdc = Vdc(
    hold=...,  # callable(clocks): the CPU is held (/BUSY on RDY or READY)
    serve=...,  # callable(vdc) -> time: the board runs until a pending access is served
    power_on=None,  # random.Random for random VRAM at power-on (U7), else zeros
    vblank_dots=-16,  # U19, FITTED to Covell's photographs (pcengine-python)
    dma_resumes=True,  # C7
    line_clocks=1365,  # the sync generator's line, in master clocks
    hsync_clocks=237,  # the horizontal sync's width at the start of each line
    port_width=8,  # the 8/16 pin: 8 = byte ports read/write, 16 = word ports read16/write16
    raw_pixels=False,  # pixel_row with the DISP pin as bit 9
    vram_words=0x8000,  # the VRAM fitted: 32K words (PC Engine) or the whole 64K space
)
```

The board calls `hsync(mclk, divider)` as each line starts, `vsync()` after it on the line its
vertical sync falls, runs the chip with `catch_up(mclk)` / `next_event()`, and takes each line's
pixels with `pixel_row(dots)`: one entry per dot from the end of the horizontal sync, VD0-VD7 in
bits 7-0 and SP8G in bit 8 (the PC Engine's VCE indexes its 512 colours with them), and with
`raw_pixels` DISP in bit 9. `tests/raster.py` is a minimal board written for the tests.

The defaults are the PC Engine's. The three PC-FX additions, each HYPOTHESIS until a PC-FX
measurement says otherwise (pcfx-python's U21):

- **16-bit port** (`port_width=16`): two ports by A1, status/select and the data word. A word
  access acts as the byte pair LSB then MSB at the same time (pcfx-python decision 8); a property
  test checks word and byte-pair runs equal in VRAM, registers, values read and CPU hold.
- **Raw pixels** (`raw_pixels=True`): DISP (pin 27 of PC-FX_Info's pinout) over the display width
  of a display line, so the HuC6261 can tell the VDC's backdrop from its border.
- **64K words of VRAM** (`vram_words=0x10000`): the chip's whole address space as memory (the PC
  Engine fits 32K, the upper half a mirror whose writes are lost). pcfx-python's evidence: Ginga
  Ojousama Densetsu Yuna FX writes its sprite table to $FF00 and points SATB there (OBSERVED);
  no document gives the PC-FX's VRAM size.

## How it is proven

`TMPDIR=<a folder on /data> nice scripts/gate.sh`: ruff, the unit tests on CPython and PyPy, and
the seeded faults (49 one-line faults, each caught). The counts and the commit they were measured
at are in [docs/status.md](docs/status.md). The chip is judged again by every board that pins it:
pcengine-python's picture tests and its referee runs, the SuperGrafx and CD add-ons, and the Rust
lockstep gates (pcengine-rust and its forks against pcengine-python). Nothing here ran on a real
console: the evidence for each rule is tagged where it is written (pcetech, Hudson's manual,
MAME's BSD-3 files read as descriptions, closed-box fits), and "matches the boards' referees" is
not "matches the hardware".

## Licence

MIT (LICENSE). Notices for what informed it: [NOTICE.md](NOTICE.md); provenance:
[docs/provenance.md](docs/provenance.md).
