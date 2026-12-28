# SPDX-License-Identifier: MIT
"""How long a CPU access to the VRAM takes: a latency, and a stop in the horizontal sync.

What the expected values rest on. The 6 dots and the stop's 8 are fitted to photographs of Covell's
CPU test on a PC Engine at the 5 MHz dot clock (TEST ROM: pcengine-python docs/vram-access.md; that
repository runs the test itself). The stop's place, and dots as the unit at 7 and 10 MHz, are
Mesen2's (OBSERVED). A console that disagrees makes these tests wrong, not the console.

Times are master clocks from the fall of a line's sync; the line lasts 1365, its display starts at
237 + (HDS + 1) * 8 * divider. No sprites here: the fetch has its own tests (test_sprite_fetch.py).
"""

import pytest
from raster import Raster, reg, standard_display

from huc6270_python import Vdc
from huc6270_python import regs as r

FIRST_LINE = 25  # the frame line of display line 0 (VSW $02, VDS $17)
END = 1357  # the display's end in the standard mode (HDS 2, HDW $1F, HDE 4, 5 MHz)
STOP = 1365 + 141  # the VCE's sync reaches the VDC


def make(*, hsr=0x0202, hdr=0x041F, divider=4, hold=None, serve=None):
    vdc = Vdc(hold=hold, serve=serve)
    standard_display(vdc, cr=0x0080)
    reg(vdc, r.HSR, hsr)
    reg(vdc, r.HDR, hdr)
    raster = Raster(vdc, divider=divider)
    raster.run_frames(1)
    return vdc, raster


def stored(vdc, raster, line, at):
    """A word written `at` clocks into display line `line`: when it is in the VRAM."""
    zero = (263 + FIRST_LINE + line) * 1365
    raster.run_to(zero + at)
    reg(vdc, r.MAWR, 0x0700 + line, zero + at)
    reg(vdc, r.VRW, 0x1234, zero + at)
    assert vdc.bsy and vdc.vram[0x0700 + line] == 0
    while vdc.bsy:
        raster.run_to(raster.mclk + 1)
    assert vdc.vram[0x0700 + line] == 0x1234
    return raster.mclk - zero


@pytest.mark.parametrize(
    "at, done",
    [
        # the display starts at 333; the CPU's slots are its even dots, 333 + 8 n
        (333, 357),  # dot 0: ready at dot 6, a slot
        (334, 365),  # ready within dot 7: dot 8
        (337, 365),  # ready at dot 7
        (341, 365),  # ready at dot 8
        (342, 373),
        # the blanking: the next dot, 333 + 4 n
        (END, END + 24),
        (END + 1, END + 28),
        (END + 4, END + 28),
    ],
)
def test_a_word_is_stored_six_dots_later_at_the_next_slot(at, done):
    vdc, raster = make()
    assert stored(vdc, raster, 40, at) == done


@pytest.mark.parametrize(
    "hsr, hdr, divider, at, done",
    [
        (0x0503, 0x0627, 3, 1341, 1341 + 18),  # the display ends at 237 + (6 + 40) * 24
        (0x0B02, 0x043F, 2, 1453, 1453 + 12),  # 237 + (12 + 64) * 16
    ],
)
def test_the_latency_is_counted_in_dots(hsr, hdr, divider, at, done):
    vdc, raster = make(hsr=hsr, hdr=hdr, divider=divider)
    assert stored(vdc, raster, 40, at) == done


@pytest.mark.parametrize("line", [40, 230], ids=["display", "vertical blanking"])
def test_no_word_is_stored_in_the_first_dots_of_the_sync(line):
    # ready at 1477 + 24 = 1501 (dot 292 from 333), 1505, 1509, ... 1537, 1541
    vdc, raster = make()
    assert stored(vdc, raster, line, 1477) == 1501
    assert stored(vdc, raster, line + 1, 1481) == 1505
    assert stored(vdc, raster, line + 2, 1482) == STOP + 32
    assert stored(vdc, raster, line + 3, 1510) == STOP + 32
    assert stored(vdc, raster, line + 4, 1514) == 1541


def test_the_stop_is_as_many_dots_at_another_dot_clock():
    vdc, raster = make(hsr=0x0503, hdr=0x0627, divider=3)
    assert stored(vdc, raster, 40, 1500) == STOP + 24


def test_the_stop_comes_with_the_vdcs_own_sync_if_that_is_first():
    # HDE 0: one character after the display's end the VDC begins its sync by itself
    vdc, raster = make(hdr=0x001F)
    assert stored(vdc, raster, 40, END) == END + 24
    assert stored(vdc, raster, 41, END + 8) == END + 32 + 32
    assert stored(vdc, raster, 42, END + 36) == END + 32 + 32
    assert stored(vdc, raster, 43, END + 40) == END + 64
    assert stored(vdc, raster, 44, STOP - 9) == STOP + 15  # 1521, a dot: no second stop
    # asked for before the VCE's sync falls at 1365: ready at 1386, so at dot 1389, the stop's first
    assert stored(vdc, raster, 45, END + 5) == END + 32 + 32


def test_lines_whose_display_never_starts_have_the_stop_with_the_vces_sync():
    # HDS $7F: the display would start past the next line's step
    vdc, raster = make(hdr=0x001F)
    raster.run_to((263 + FIRST_LINE + 36) * 1365)
    reg(vdc, r.HSR, 0x7F02, raster.mclk)
    assert stored(vdc, raster, 40, 141 - 8) == 141 + 32
    assert stored(vdc, raster, 42, 600) == 600 + 24 + 2  # its dots: 333 + 4 n, 7 lines ago
    vdc.regs.value[r.HDR] = 0x041F
    assert stored(vdc, raster, 44, 141 + 4) == 141 + 32


def test_a_read_and_a_write_take_the_same_time():
    held = []

    def serve(vdc):
        while vdc.bsy:
            raster.run_to(vdc.next_event())
        return raster.mclk

    vdc, raster = make(hold=held.append, serve=serve)
    zero = (263 + FIRST_LINE + 40) * 1365 + END
    vdc.vram[0x0700] = 0xBEEF
    raster.run_to(zero)
    reg(vdc, r.MARR, 0x0700, zero)
    vdc.write(0, r.VRW, zero)
    assert vdc.read(2, zero + 6) == 0xEF
    assert held == [24 - 6]
    held.clear()
    raster.run_to(zero + 1365)
    vdc.write(2, 0x34, zero + 1365)
    vdc.write(3, 0x12, zero + 1365)
    vdc.write(2, 0x56, zero + 1365 + 6)
    assert held == [24 - 6]
