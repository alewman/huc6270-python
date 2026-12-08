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
    assert abs(offset - (237 - 16 * 4)) <= 4  # U19: 16 dots before the sync ends (FITTED)


def test_vblank_dots_none_puts_the_flag_at_the_display_start():
    vdc, raster = make(vblank_dots=None)
    raster.run_frames(1)
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.VD)
    assert abs(raster.line_and_offset(when)[1] - (237 + 3 * 8 * 4)) <= 4


def test_a_negative_vblank_position_is_exact_to_the_clock():
    vdc, raster = make(vblank_dots=-8)
    raster.run_frames(1)
    vdc.status = 0
    when = raster.step_until(lambda: vdc.status & r.VD, step=1)
    assert raster.line_and_offset(when)[1] == 237 - 8 * 4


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
    line, at = raster.line_and_offset(when)
    assert line == 25 + offset
    assert at < 237  # [emu: MAME] as the horizontal sync falls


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
    assert absolute - 263 * 2 == 24 and at < 237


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
    draws, and a VRAM write in the display period is not held for a slot."""
    vdc, raster = make(cr=0x0008)
    raster.run_frames(2)
    raster.step_until(lambda: vdc.seq.vphase == 2)
    assert vdc.seq.burst_mode and not vdc.seq.display_line
    reg(vdc, r.MAWR, 0x0100, raster.mclk)
    reg(vdc, r.VRW, 0xBEEF, raster.mclk)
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
