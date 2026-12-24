# SPDX-License-Identifier: MIT
# Behaviour informed by MAME's src/devices/video/huc6270.cpp and huc6260.cpp, BSD-3-Clause,
# copyright Wilbert Pol (notice in NOTICE.md): read, not transcribed. Written for the clean
# rewrite of 2026-11-19 (docs/restart.md) without the withdrawn module or any GPL source.
# docs/restart.md here and below is pcengine-python's, where this module was written.
"""The HuC6270's line machine: the horizontal and vertical periods on the board's master clock.

Sources, in the order they decide a question:
    [mfr] Hudson, HuC6270 CMOS Video Display Controller Manual: registers HSR, HDR, VPR, VDW, VCR,
          RCR, BXR, BYR, CR (SB/BB, burst mode), MWR, the status bits, Fig. 2-2-1, 2.4.1 (6).
    [hw]  Charles MacDonald, pcetech.txt sections 5.1, 5.4 and 7 (tested on hardware).
    [emu] MAME huc6270.cpp / huc6260.cpp (BSD-3-Clause): an emulator, used where the two
          documents say nothing, and named where it is used.
    [fit] Covell's CPU-test photographs (tier 1) through `vblank_lead`.

**The line** (the board's frame: a line starts when the VCE's horizontal sync falls):

    0 ........ hsync_clocks ......... display start .......... display end .... line_clocks
    |  sync    | HDS+1 characters       | HDW+1 characters       | HDE+1, HSW+1 ...  |

- The VCE drives /HSYN and /VSYN [doc: wiki VDC pinout, "the VDC synchronizes its video output"];
  the sync is low for the first `hsync_clocks` master clocks of a line, and a line lasts
  `line_clocks`: the board's values, given to `Vdc` (the PC Engine's VCE: 237 and 1365 [emu: MAME
  huc6260.cpp "HSync is low for 237 and high for 1128 master cycles"]; chip.py's defaults).
- **Line step**, at the end of the sync (the sync's rising edge) [emu: MAME: the VDC's line
  begins there; mfr: HDS is counted "from the rising edge of a horizontal sync signal"]: the
  vertical period counts one line, the raster counter counts one, and on a display line the
  sprites of this line are fetched (2.4.1 (6): fetched during the horizontal blanking that
  precedes the line's display).
- **Display start** (HDS+1) characters of 8 dots after the line step [mfr: HSR, Fig. 2-2-1];
  each field is read at the start of its own period [mfr: HSR/HDR "valid at the beginning of
  each period"]. The display lasts HDW+1 characters, cut at the next line step if longer [emu:
  MAME: the sync's end restarts the horizontal periods]. The line is drawn at the display start
  (chip.py `render_line`).
- **The scroll is taken once a line**, `SCROLL_LATCH_DOTS` = 34 dots before the display start:
  the vertical scroll counter counts there, and BXR and CR's SB/BB are taken with it [mfr: BXR,
  BYR, CR "valid with the next scanning line"]. With HDS below 4 that is before the line step.
  OBSERVED (pcengine-python docs/raster-line.md, a probe card on Mesen2 b9fa69d and Beetle PCE
  b96c11e): one moment for all three, tied to the display start in dots at every dot clock; a BYR
  write shows as BYR + 1 whenever it lands. The 34 is Mesen2's (Beetle's is 21 to 24): FITTED.
- **Raster compare** as the display width ends, `RASTER_COMPARE_DOTS` = 15 dots before the end
  that HDS and HDW give, against the counter as this line's step left it: the flag for a line
  rises in the line before it. OBSERVED (the same probe): both detectors tie it to the display's
  end, and neither to the sync, HSW or HDE. The 15 is Mesen2's (Beetle's is 4): FITTED, the two
  differing by the delay each has between a VDC event and the picture. A width that runs past the
  next line step, or a display that never starts, is compared at that step (a choice). The counter
  is set to $40 at the step of the line before the display period [mfr: RCR "set to '64' at the
  previous scanning line of start timing of display period and is incremented for each scan"], so
  RCR $40 interrupts for the first display line [hw: pcetech 5.1, $40 = line 25, $146 = line 24 of
  the next frame]. Where in the line no document says.

**The frame.** The vertical periods follow the manual's encodings, counted in line steps from the
line on which the vertical sync falls (the board calls `vsync` as line `frame_lines - 3` begins):
VSW+1 lines of sync, VDS+2 lines to the display, VDW+1 display lines [mfr: VPR, VDW], then the
front porch: VCR+3 lines [hw: pcetech 7: "3 blanked lines ... for as many lines as are specified
in VCR"; the manual's "VCR should be N" disagrees by the three lines: C-entry, pcetech taken].
After the front porch the VDC starts its own sync (VSW) without waiting for the VCE [hw: pcetech
7, "the display counter resets"]; the VCE's vertical sync restarts VSW wherever it lands. Each
field is read when its period begins [mfr: VPR "at the beginning of each period", VDW "at the
beginning of a vertical display period", VCR "at the beginning of a vertical front porch"].

- **Vertical blanking** begins on the first line after the display period [hw: pcetech 5, status
  bit 5], `vblank_lead` dots before the display start that this line's HDS gives (24 by default;
  0 is the display start itself [emu: MAME's comment "VBlank IRQ happens at the beginning of HDW
  period after VDW ends"]). That it hangs from the display start and not from the sync, in dots at
  every dot clock: OBSERVED on two detectors (pcengine-python docs/raster-line.md). The 24: FITTED
  to Covell's photographs (tier 1, U19), all of them with HDS 0 at 5 MHz; 26 fits them best. A
  display that would start past the next line step has it at this step (a choice). Then: the VD
  flag, the VRAM -> SAT transfer [mfr: "at the beginning of a vertical blanking period"] and the
  MWR fields that change only then [mfr: MWR VM/SM/SCREEN].
- A display period that the VCE's vertical sync cuts short has its vertical blanking on the next
  line [hw: pcetech 5: with more than 261 display lines "the interrupt will always occur on line
  261", the line after the sync begins on line 260].
- **Burst mode** is taken when the VDC's frame begins (its VSW): SB = BB = 0 then holds the frame
  in burst mode [mfr: CR "burst mode will start with the next frame ... cleared in next frame";
  hw: pcetech 5.1, "if bits 7 and 6 are cleared by the time the next frame starts", with his
  note that it may be the display start instead: provisional].

Power-on (U7-like, a choice): the registers are zero and the vertical counter runs from VSW, so
the VDC free-runs on its own short frames until the first vertical sync arrives.
"""

from __future__ import annotations

import enum
from typing import TYPE_CHECKING

from huc6270_python import regs as r

if TYPE_CHECKING:
    from huc6270_python.chip import Vdc

CHARACTER_DOTS = 8  # [mfr: Fig. 2-2-1] the horizontal fields count characters of 8 dots
FRONT_PORCH_EXTRA_LINES = 3  # [hw: pcetech 7] the front porch is VCR + 3 lines
# Dots before the display width's end at which the raster counter is compared, and before the
# display start at which the scroll is taken. OBSERVED for what they hang from, FITTED for the
# numbers (Mesen2's, one pair: pcengine-python docs/raster-line.md).
RASTER_COMPARE_DOTS = 15
SCROLL_LATCH_DOTS = 34


class VPhase(enum.IntEnum):
    """The vertical periods, in the manual's order [mfr: Fig. 2-2-1]."""

    VSW = 0  # vertical sync
    VDS = 1  # to the display ("vertical back porch")
    VDW = 2  # the display period
    VCR = 3  # the front porch


class Sequencer:
    def __init__(self, chip: Vdc, vblank_lead: int = 24) -> None:
        self.chip = chip
        self.vblank_lead = vblank_lead  # dots from the vertical blanking flag to the display start
        self.divider = 4  # master clocks per dot on this line (the VCE's, read at the line start)
        self.origin = 0  # master-clock time at which this line's sync fell
        self.vphase = VPhase.VSW
        self.lines_left = 1  # line steps left in the vertical period (power-on: VSW = 0 + 1)
        self._vsync_this_line = False  # the period began at this line's start: its step counts it
        self.rcr_count = 0x3FF  # raster counter - $40; out of range until the first display period
        self._compare_owed = False  # this line's raster compare has not been made yet
        self.display_count = -1  # display lines begun in this display period, less one
        self.burst_mode = False
        self.cr_cache = 0  # CR as this line took it, with the scroll
        self.display_line = False  # this line draws (display period, not burst mode)
        self.active_display = False  # alias kept for the slot model: the display fetches VRAM
        self.active_start = 0  # this line's display, in master clocks
        self.active_end = 0
        self._vblank_owed = False  # the vertical sync cut a display period short
        self._events: list[tuple[int, int, str]] = []  # (time, order, name), sorted
        self._order = 0

    # -- the scheduler ------------------------------------------------------------------------

    def schedule(self, when: int, name: str) -> None:
        self._order += 1
        self._events.append((when, self._order, name))
        self._events.sort()

    def _drop(self, name: str) -> None:
        self._events = [e for e in self._events if e[2] != name]

    def next_event(self) -> int | None:
        return self._events[0][0] if self._events else None

    def run_to(self, t: int) -> None:
        """Handle every event due at or before master-clock time `t`."""
        chip = self.chip
        while self._events and self._events[0][0] <= t:
            when, _, name = self._events.pop(0)
            chip.now = when
            if name == "step":
                self._step(when)
            elif name == "early latch":
                # Before the line's step, which will enter the display period (a vertical sync on
                # this line has already left VDS by then).
                self._latch(self.vphase == VPhase.VDS and self.lines_left <= 0)
            elif name == "latch":
                # After it. With HDS near the line's length this is past the next line's sync, and
                # still before the next step, so it is this line that is asked about.
                self._latch(self.vphase == VPhase.VDW and self.display_count == 0)
            elif name == "display":
                self._display_start(when)
            elif name == "raster":
                self._compare()
            elif name == "vblank":
                chip.vblank_begins()
            elif name == "collision":
                chip.collision_hit()

    # -- the VCE's syncs ----------------------------------------------------------------------

    def hsync(self, mclk: int, divider: int) -> None:
        """The horizontal sync falls: a line begins (the board calls this at each line start)."""
        chip = self.chip
        chip.now = mclk
        self.origin = mclk
        self.divider = divider
        self._vsync_this_line = False
        step_at = mclk + chip.hsync_clocks
        self.schedule(step_at, "step")
        # The scroll, once a line. It can come before the step, so it is placed here, with the HDS
        # of this moment; a display that would start past the next step has it at this step.
        start = step_at + (chip.regs.hds + 1) * CHARACTER_DOTS * divider
        starts = start < step_at + chip.line_clocks
        latch_at = max(mclk, start - SCROLL_LATCH_DOTS * divider) if starts else step_at
        self.schedule(latch_at, "latch" if latch_at >= step_at else "early latch")
        # The vertical blanking of the line after the display period (or the line after a cut).
        if self._vblank_owed or (self.vphase == VPhase.VDW and self.lines_left == 0):
            self._vblank_owed = False
            when = max(mclk, start - self.vblank_lead * divider) if starts else step_at
            self.schedule(when, "vblank")

    def vsync(self) -> None:
        """The vertical sync falls (the board calls this after `hsync` of the line it falls on)."""
        if self.vphase == VPhase.VDW and not any(e[2] == "vblank" for e in self._events):
            self._vblank_owed = True  # cut short: the vertical blanking comes on the next line
        self._enter(VPhase.VSW)
        self._vsync_this_line = True

    # -- the line step ------------------------------------------------------------------------

    def _step(self, now: int) -> None:
        chip = self.chip
        # [emu: MAME] the end of the sync restarts the horizontal periods: a display that ran on
        # from the last line ends here, and one that never started is dropped.
        self._drop("display")
        if self.active_end > now:
            self.active_end = now
        if self._compare_owed:  # the last line's display ran on to here, or never started
            self._drop("raster")
            self._compare()
        self._compare_owed = True
        chip.line_begins()
        self.rcr_count += 1
        if self._vsync_this_line:
            self._vsync_this_line = False  # the vertical sync's first line: no period change
        elif self.lines_left <= 0:
            self._enter(self._following(self.vphase))
        self.lines_left -= 1
        if self.vphase == VPhase.VDS and self.lines_left == 0:
            self.rcr_count = 0  # [mfr: RCR] 64 on the line before the display period
        self.display_line = self.vphase == VPhase.VDW and not self.burst_mode
        self.active_display = self.display_line
        if self.vphase == VPhase.VDW:
            self.display_count += 1
            if self.display_line:
                chip.fetch_sprites(self.display_count)
        start = now + (chip.regs.hds + 1) * CHARACTER_DOTS * self.divider
        if start < self.origin + chip.line_clocks + chip.hsync_clocks:
            self.schedule(start, "display")

    def _latch(self, first_line: bool) -> None:
        self.cr_cache = self.chip.regs.cr  # [mfr: CR SB/BB "valid from the next horizontal ..."]
        self.chip.latch_scroll(first_line)

    def _compare(self) -> None:
        self._compare_owed = False
        self.chip.raster_test(self.rcr_count)

    @staticmethod
    def _following(phase: VPhase) -> VPhase:
        return VPhase((phase + 1) % 4)

    def _enter(self, phase: VPhase) -> None:
        chip = self.chip
        regs = chip.regs
        self.vphase = phase
        if phase == VPhase.VSW:
            self.lines_left = regs.vsw + 1  # [mfr: VPR "N-1"]
            # [mfr: CR] the VDC's frame begins: SB = BB = 0 now holds the frame in burst mode
            burst = not regs.cr & (r.CR_SPRITES | r.CR_BACKGROUND)
            began = burst and not self.burst_mode
            self.burst_mode = burst
            if began:
                chip.burst_began()
        elif phase == VPhase.VDS:
            self.lines_left = regs.vds + 2  # [mfr: VPR "N-2"]
        elif phase == VPhase.VDW:
            self.lines_left = regs.vdw + 1  # [mfr: VDW "N-1"]
            self.display_count = -1
            chip.display_period_starts()
        else:
            self.lines_left = regs.vcr + FRONT_PORCH_EXTRA_LINES

    def line_to_come(self) -> tuple[int | None, int]:
        """For the blanking after the display width now running, or after the last one: the display
        line that the next width will show (None if it shows none) and the time of that line's step.

        Whether this line's step has run is asked of the events, not of a clock: a display width
        that lasts until the next step ends at that step's own time, and a word that waits for its
        end asks before the step, one written at that time after it."""
        step = self.origin + self.chip.hsync_clocks
        if not any(name == "step" for _, _, name in self._events):  # this line's has run
            if self.active_end <= step:  # and its display has not begun: it is the line to come
                return (self.display_count if self.display_line else None), step
            step += self.chip.line_clocks  # the next line's, whose sync has not fallen
        if self.burst_mode:
            return None, step
        if self.vphase == VPhase.VDW and self.lines_left > 0:
            return self.display_count + 1, step
        if self.vphase == VPhase.VDS and self.lines_left <= 0:
            return 0, step
        return None, step

    # -- the display width --------------------------------------------------------------------

    def _display_start(self, now: int) -> None:
        chip = self.chip
        self.active_start = now
        width = (chip.regs.hdw + 1) * CHARACTER_DOTS * self.divider  # [mfr: HDR "N-1"]
        self.active_end = min(now + width, self.origin + chip.line_clocks + chip.hsync_clocks)
        # On every line, in blanking and burst mode too (docs/raster-line.md); a time past the next
        # step is met by that step first.
        self.schedule(max(now, now + width - RASTER_COMPARE_DOTS * self.divider), "raster")
        chip.render_line()
