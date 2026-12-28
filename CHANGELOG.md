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
- **The vertical blanking flag hangs from the display start** (2026-12-23, behaviour): it rises 24
  dots before the display start that the line's own HDS gives (it was: 16 dots before the line step,
  whatever HDS held). With HDS 0, the setting of the photographs it was fitted to, nothing moves; with
  HDS 2 it comes 16 dots later. OBSERVED on two detectors at three dot clocks; the 24 is FITTED:
  pcengine-python docs/raster-line.md. 15 more tests, 4 more faults (71). Interface: the parameter
  `vblank_dots` is now `vblank_lead` (dots before the display start; 0 is what `None` was).
- **The first display line's scroll with HDS 39 or more at 5 MHz** (2026-12-23, behaviour; found
  by review): its taking point is past the next line's sync, and the display started at BYR + 1.
  It starts at BYR at every HDS now. No known game sets it. `Sequencer._stepped` is gone; a scroll
  taken before the line step is the event "early latch". One test, one fault (72).
- **UNDER TRIAL, on branch `farther-2026-12-27` only: a CPU access to VRAM takes time** (behaviour). It
  is done 6 dots after it is made, at the next dot and slot, and not in the first 8 dots of the VDC's
  horizontal sync; it was done at once in the blanking and at the next slot in the display. TEST ROM
  (Covell's photographs) for the 6 dots and that there is a stop, the numbers FITTED; the stop's place
  OBSERVED on Mesen2: pcengine-python docs/vram-access.md. Two of that board's five control cards lose
  a frame each. No saved field changes.
- **UNDER TRIAL, on branch `sprite-fetch-2026-12-23` only: the CPU waits while sprites are fetched**
  (2026-12-23, behaviour), in two halves. (1) From the end
  of the display width the VRAM is taken for 4 dots a pattern of the line to come (8 at SM 2, 16 at SM
  3), up to two characters before the display. (2) While an access is pending, a write to either byte
  of VWR, MAWR or MARR holds the CPU (it was: the high byte of VWR and MARR). DOC for the slots taken
  from the CPU (MWR table (b), 2.4.1 (6)); OBSERVED on Mesen2 for the wait, its start and the bytes
  held. **Beetle PCE shows no such wait**: two detectors disagree, and no console has judged it.
  pcengine-python docs/sprite-fetch.md. 55 tests, 28 faults (100). No saved field changes; a state
  taken before runs on with the new waits. (17 of the tests, nine of the faults and one mend came from
  its review: with a display width that runs to the next line's step, a word waiting for its end was
  given the sprites of the line just shown.)
- **Saved states:** since `a7170c4` the chip's saved fields are `_bg_y_counter`, `_rcr_compared` and
  `vblank_dots` out, `_byr_written`, `_compare_owed` and `vblank_lead` in, and the events "latch" and
  "early latch". A machine that saves the chip must raise its own format number.
