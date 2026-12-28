# SPDX-License-Identifier: MIT
"""The frame layout, the vertical blanking flag and the raster compare, the chip on its own.

Moved from pcengine-python's tests/test_vdc_timing.py (which runs the same rules through the
board), driven here by tests/raster.py. Judges: pcetech section 7 (standard VDS $17 + VSW $02 puts
the first display line at line 25), section 5 (status bit 5 on the first line after the display;
RCR counts from $40 at the first display line), section 5.1 ($146 = line 24 of the next frame).
The sub-line position of each event is provisional emulator tier (U19).
"""

import pytest
from raster import Raster, reg, standard_display

from huc6270_python import HSYNC_CLOCKS, LINE_CLOCKS, Vdc
from huc6270_python import regs as r


def make(cr=0x00C8 | 0x0004, **kw):
    vdc = Vdc(**kw)
    standard_display(vdc, cr=cr)
    return vdc, Raster(vdc)


def test_vblank_flag_rises_on_the_first_line_after_the_display():
    vdc, raster = make()
    raster.run_frames(1)  # the vertical registers are taken from the first vertical sync on
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.VD)
    line, offset = raster.line_and_offset(when)
    assert line == 25 + 0xDF + 1
    assert abs(offset - (237 + (24 - 24) * 4)) <= 4  # U19: 24 dots before the display start


def vblank_at(hds, divider=4, **options):
    """(line, clocks from the sync's fall) of the vertical blanking flag."""
    vdc = Vdc(**options)
    standard_display(vdc, cr=0x00C8)
    reg(vdc, r.HSR, hds << 8 | 2)
    raster = Raster(vdc, divider=divider)
    raster.run_frames(1)
    vdc.status = 0
    return raster.line_and_offset(raster.step_until(lambda: vdc.status & r.VD, step=1))


@pytest.mark.parametrize("divider", [4, 3, 2])
@pytest.mark.parametrize("hds", [0, 1, 2, 5, 11])
def test_the_blanking_flag_rises_24_dots_before_the_display_start(hds, divider):
    """What it hangs from is OBSERVED on two detectors; the 24 is FITTED to Covell's photographs,
    which have HDS 0 at divider 4: 173 clocks after the sync falls (pcengine-python
    docs/raster-line.md)."""
    at = HSYNC_CLOCKS + ((hds + 1) * 8 - 24) * divider
    assert vblank_at(hds, divider) == (25 + 0xDF + 1, at)
    if (hds, divider) == (0, 4):
        assert at == 173


def test_vblank_lead_counts_dots_back_from_the_display_start():
    for lead in (0, 1, 26):
        assert vblank_at(2, vblank_lead=lead) == (249, HSYNC_CLOCKS + (24 - lead) * 4)


def test_a_display_that_never_starts_still_has_its_blanking_on_its_line():
    """A choice, as for the scroll: at the line step."""
    vdc, raster = make()
    raster.run_to((263 + 249) * LINE_CLOCKS - 300)
    vdc.status = 0
    reg(vdc, r.HSR, 0x7F02, raster.mclk)
    when = raster.step_until(lambda: vdc.status & r.VD, step=1)
    assert when == (263 + 249) * LINE_CLOCKS + HSYNC_CLOCKS


def test_vblank_flag_needs_its_enable_bit_and_the_status_read_clears_it():
    vdc, raster = make(cr=0x00C0 | 0x0004)
    raster.run_frames(2)
    assert not vdc.status & r.VD
    vdc, raster = make()
    raster.step_until(lambda: vdc.irq1)
    assert vdc.read(0, raster.mclk) & r.VD
    assert not vdc.irq1


@pytest.mark.parametrize("offset", [0, 1, 10, 100])
def test_raster_compare_counts_from_40_at_the_first_display_line(offset):
    vdc, raster = make(cr=0x00C0 | 0x0004)
    reg(vdc, r.RCR, 0x40 + offset)
    raster.run_frames(1)
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.RR)
    # The flag for line 25 rises as the display width of line 24 ends: 68 clocks before the sync
    # that begins line 25 (pcengine-python docs/raster-line.md).
    line, at = raster.line_and_offset(when)
    assert line == 25 + offset - 1
    assert abs(at - DISPLAY_END + 15 * 4) <= 4


DISPLAY_END = HSYNC_CLOCKS + (3 + 32) * 8 * 4  # HDS 2, HDW $1F at 4 clocks a dot


def flag_at(hsr, hdr, divider, cr=0x00C4, rcr=0x50):
    """Clocks from the start of a line to the raster flag, for the line it is raised in."""
    vdc = Vdc()
    standard_display(vdc, cr=cr)
    reg(vdc, r.HSR, hsr)
    reg(vdc, r.HDR, hdr)
    reg(vdc, r.RCR, rcr)
    raster = Raster(vdc, divider=divider)
    raster.run_frames(1)
    vdc.status = 0
    return raster.line_and_offset(raster.step_until(lambda: vdc.status & r.RR, step=1))


@pytest.mark.parametrize(
    ("hsr", "hdr", "divider"),
    [
        (0x0202, 0x041F, 4),
        (0x0502, 0x041F, 4),  # HDS moves the display, and the flag with it
        (0x0206, 0x141F, 4),  # HSW and HDE do not
        (0x0202, 0x0C17, 4),
        (0x0502, 0x0427, 3),
        (0x0B02, 0x043F, 2),
    ],
)
def test_the_raster_flag_rises_15_dots_before_the_display_width_ends(hsr, hdr, divider):
    """OBSERVED, pcengine-python docs/raster-line.md: tied to the display's end, in dots."""
    end = HSYNC_CLOCKS + ((hsr >> 8) + 1 + (hdr & 0x7F) + 1) * 8 * divider
    line, at = divmod(end - 15 * divider, LINE_CLOCKS)  # a wide line's end can pass the next sync
    assert flag_at(hsr, hdr, divider) == (25 + 0x10 - 1 + line, at)


def test_the_raster_flag_has_the_same_place_in_blanking_and_in_burst_mode():
    at = DISPLAY_END - 15 * 4
    assert flag_at(0x0202, 0x041F, 4, rcr=0x40 + 0xE8) == (25 + 0xE8 - 1, at)
    assert flag_at(0x0202, 0x041F, 4, cr=0x0004) == (25 + 0x10 - 1, at)


@pytest.mark.parametrize(("hsr", "hdr"), [(0x0202, 0x042F), (0x7F02, 0x041F)])
def test_a_display_that_runs_past_the_next_step_or_never_starts_is_compared_by_that_step(hsr, hdr):
    """A choice: one compare a line, whatever the horizontal registers hold."""
    line, at = flag_at(hsr, hdr, 4)
    assert (line, at) == (25 + 0x10, HSYNC_CLOCKS)


def test_an_rcr_write_is_compared_only_if_it_lands_before_the_flags_place():
    for early, seen in ((8, True), (-8, False)):
        vdc, raster = make(cr=0x00C4)
        reg(vdc, r.RCR, 0x3FF)
        raster.run_to((263 + 60) * LINE_CLOCKS + DISPLAY_END - 15 * 4 - early)
        vdc.read(0, raster.mclk)
        reg(vdc, r.RCR, 0x40 + 61 - 25, raster.mclk)
        raster.advance(LINE_CLOCKS * 3)
        assert bool(vdc.status & r.RR) is seen


def test_a_read_between_the_raster_and_the_blanking_flag_takes_the_first_alone():
    """Gradius (PC Engine Mini): RCR names the line on which the vertical blanking begins, and the
    handler reads the status about 176 clocks after the raster flag. The read must leave the
    blanking flag for a second interrupt."""
    vdc, raster = make()
    reg(vdc, r.RCR, 0x40 + 0xE0)
    raster.run_frames(1)
    vdc.status = 0
    raster.step_until(lambda: vdc.irq1, step=1)
    raster.advance(176)
    assert vdc.read(0, raster.mclk) & r.IRQ_BITS == r.RR
    raster.advance(200)
    assert vdc.read(0, raster.mclk) & r.IRQ_BITS == r.VD


def test_a_flag_is_never_lost_to_a_read_near_it():
    """OBSERVED at every CPU phase on two detectors: a read returns the flag, or leaves it."""
    place = 24 * LINE_CLOCKS + 263 * LINE_CLOCKS + DISPLAY_END - 15 * 4
    for offset in range(-3, 4):
        vdc, raster = make(cr=0x00C4)
        reg(vdc, r.RCR, 0x40)
        raster.run_to(place - 100)
        vdc.read(0, raster.mclk)
        raster.run_to(place + offset)
        first = vdc.read(0, raster.mclk) & r.RR
        raster.advance(20)
        assert bool(first) is (offset >= 0)
        assert bool(vdc.read(0, raster.mclk) & r.RR) is (offset < 0)


def test_raster_compare_needs_its_enable_bit():
    vdc, raster = make(cr=0x00C8)
    reg(vdc, r.RCR, 0x50)
    raster.run_frames(2)
    assert not vdc.status & r.RR


def test_raster_out_of_range_never_fires():
    vdc, raster = make(cr=0x00C0 | 0x0004)
    reg(vdc, r.RCR, 0x03F)
    raster.run_frames(3)
    assert not vdc.status & r.RR


def test_raster_146_interrupts_at_line_24_of_the_next_frame():
    vdc, raster = make(cr=0x00C0 | 0x0004)
    reg(vdc, r.RCR, 0x146)
    raster.run_frames(1)
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.RR)
    absolute, at = divmod(when, LINE_CLOCKS)
    # for line 24: as the display width of line 23 ends
    assert absolute - 263 * 2 == 23 and abs(at - DISPLAY_END + 15 * 4) <= 4


def test_the_vertical_periods_follow_the_registers():
    """VSW + 1, VDS + 2, VDW + 1, VCR + 3 lines [mfr: VPR, VDW; hw: pcetech 7]: a shorter VDW moves
    the vertical blanking up by as many lines."""
    vdc, raster = make()
    reg(vdc, r.VDW, 0x00CF)
    raster.run_frames(1)
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.VD)
    assert raster.line_and_offset(when)[0] == 25 + 0xCF + 1
    vdc, raster = make()
    reg(vdc, r.VPR, 0x0F02)  # VDS $0F: the display 8 lines earlier
    raster.run_frames(1)
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.VD)
    assert raster.line_and_offset(when)[0] == 17 + 0xDF + 1


def test_a_display_period_cut_by_the_vertical_sync_has_its_blanking_on_the_next_line():
    """[hw: pcetech 5] with more display lines than fit, "the interrupt will always occur on line
    261" (the vertical sync falls on line 260)."""
    vdc, raster = make()
    reg(vdc, r.VDW, 0x00EF)
    raster.run_frames(1)
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.VD)
    assert raster.line_and_offset(when)[0] == 261


def test_display_start_follows_hds_and_the_sync():
    """The display starts (HDS + 1) characters after the sync ends [mfr: HSR, Fig. 2-2-1] and lasts
    HDW + 1 characters [mfr: HDR]."""
    vdc, raster = make(cr=0x00C8)
    line = 263 * LINE_CLOCKS + 100 * LINE_CLOCKS
    raster.run_to(line + 1300)
    seq = vdc.seq
    assert seq.origin == line and seq.display_line
    assert seq.active_start - seq.origin == HSYNC_CLOCKS + 3 * 8 * 4
    assert seq.active_end - seq.active_start == 32 * 8 * 4
    reg(vdc, r.HSR, 0x0502, raster.mclk)  # HDS 5
    reg(vdc, r.HDR, 0x040F, raster.mclk)  # HDW $0F
    raster.run_to(line + LINE_CLOCKS + 1300)
    assert seq.active_start - seq.origin == HSYNC_CLOCKS + 6 * 8 * 4
    assert seq.active_end - seq.active_start == 16 * 8 * 4


def test_burst_mode_is_taken_when_the_frame_begins():
    """CR SB = BB = 0 at the VDC's frame start holds the frame in burst mode [mfr: CR]: no line
    draws, and a VRAM write in the display period waits for no slot."""
    vdc, raster = make(cr=0x0008)
    raster.run_frames(2)
    raster.step_until(lambda: vdc.seq.vphase == 2)
    assert vdc.seq.burst_mode and not vdc.seq.display_line
    reg(vdc, r.MAWR, 0x0100, raster.mclk)
    reg(vdc, r.VRW, 0xBEEF, raster.mclk)
    raster.advance(6 * 4 + 3)  # its latency, to a dot
    assert vdc.vram[0x100] == 0xBEEF and not vdc.bsy


def test_a_display_that_starts_before_the_row_is_cropped_and_the_row_keeps_its_length():
    """A small HDS can put the display start inside the sync, before the row's first dot
    (supergrafx-rust found it, 2026-11-19). The early columns are dropped."""
    vdc = Vdc()
    seq = vdc.seq
    seq.divider = 4
    seq.origin = 0
    seq.display_line = True
    seq.cr_cache = 0  # neither layer: the backdrop fills the display width
    seq.active_start = HSYNC_CLOCKS - 14 * 4
    seq.active_end = seq.active_start + 256 * 4
    vdc.render_line()
    row = vdc._row
    assert len(row) == 1365 // 4
    assert row[0] == 0x000 and row[241] == 0x000  # display columns 14..255
    assert row[242] == 0x100  # overscan after the display
