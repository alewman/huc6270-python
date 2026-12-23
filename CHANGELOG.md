<!-- SPDX-License-Identifier: MIT -->
# Changelog

## 0.1.0 (not tagged; the repository is public and machines depend on it by commit)

- Broken out of pcengine-python's `vdc/` package with its history (2026-12-07).
- The line geometry is the board's: `line_clocks`, `hsync_clocks` (defaults 1365, 237).
- PC-FX additions, defaulting to the PC Engine's behaviour: `port_width=16` (`read16`,
  `write16`) and `raw_pixels` (the DISP pin in bit 9).
- Its own ladder: unit tests (the moved port tests, the chip on a minimal sync generator, the
  board options) and 46 seeded faults.
- `vram_words` (2026-12-08): 0x8000 (the PC Engine, the default) or 0x10000, the chip's whole
  64K-word space, for the PC-FX (pcfx-python: a disc keeps its sprite table at $FF00; OBSERVED,
  HYPOTHESIS for the hardware). Three tests, three faults (49).
- **The raster compare and the scroll's place in the line** (2026-12-23, behaviour): the raster
  counter is compared 15 dots before the display width ends (it was: as the horizontal sync
  falls). The vertical scroll counts where it is taken, once a line, 34 dots before the display
  start, together with BXR and CR's layer bits (it was: counted at the line step, taken 16 dots
  before the display start, CR at the display start). OBSERVED on two detectors, the numbers
  FITTED: pcengine-python docs/raster-line.md. 20 tests, 18 faults (67). Interface:
  `sequencer.RASTER_COMPARE_CLOCKS` is gone, `RASTER_COMPARE_DOTS` is new, `Vdc.latch_scroll`
  takes `first_line`; `Vdc._bg_y_counter` is gone from saved states.
