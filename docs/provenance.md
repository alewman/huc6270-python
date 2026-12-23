<!-- SPDX-License-Identifier: MIT -->
# Provenance

**Where the code came from.** Every line of `src/huc6270_python/` was pcengine-python's
`src/pcengine_python/vdc/` until 2026-12-07, moved here with its history by `git filter-repo`
(the two commits that touched those paths: `66c4284`, the clean tree of pcengine-python's
history reset, and `bba2fa3`, its SPDX headers; then this repository's own commits). That package
was rewritten clean on 2026-11-19 and audited (pcengine-python docs/provenance.md, the rows for
`vdc/sequencer.py`, `vdc/chip.py`, `vdc/dma.py`, `vdc/sprites.py`, `vdc/background.py`,
`vdc/regs.py`: all **clean**). `tests/test_port.py` is pcengine-python's `tests/test_vdc_port.py`,
moved the same way. The other tests were written here, several restating pcengine-python's
board-level VDC tests on a minimal sync generator (`tests/raster.py`).

**What changed in the move:** the imports; `LINE_CLOCKS` and `HSYNC_CLOCKS` (from pcengine-python's
`machine.py`) became the construction parameters `line_clocks` and `hsync_clocks`, with those
values as the defaults (the 1365 literal in `render_line` too); the SAT transfer's three lines
are `3 * line_clocks`; and two PC-FX additions (`port_width=16`, `raw_pixels`), written from
PC-FX_Info's HuC6270 pinout (MIT, facts) and trap15's PC-FX pages (facts), as pcfx-python cites
them. No emulator source was open while writing them.

Note of 2026-12-22: a third PC-FX addition, `vram_words` (`a7170c4`, 2026-12-08), came after
this was written. Its stated evidence is pcfx-python's observation of where one disc puts its
sprite table (OBSERVED), and it is a HYPOTHESIS for the hardware (CHANGELOG.md,
[board.md](board.md)); the commit names no other source.

**Sources and their licences**: NOTICE.md. Closed boxes (Mednafen, Beetle PCE, Mesen2) were run by
pcengine-python as detectors, never read (charter, licences point 3).

## Author respect

Kept apart from licence (charter, licences point 8). pcengine-python's audit of 2026-11-26 found no
fact from a set-aside lineage in the VDC (its one finding is outside `vdc/`). The PC-FX sources
used here (PC-FX_Info, trap15's pages) are recorded in emulator-lineage's sources.md with no
objection found.
