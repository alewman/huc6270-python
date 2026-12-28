# SPDX-License-Identifier: MIT
"""The CPU's wait while the next line's sprite patterns are fetched, in its two halves: when the
VRAM is taken, and which accesses are held.

What the expected values rest on: 4, 4, 8 and 16 dots a pattern and the two characters left free
before the display are Hudson's manual (DOC: MWR table (b), 2.4.1 (6)). That the CPU waits, that the
fetch begins at the display's end and which bytes are held are Mesen2's (OBSERVED: pcengine-python
docs/sprite-fetch.md). Beetle PCE has no such wait, and no console has judged it: a console that
disagrees makes these tests wrong, not the console.

Times are master clocks from the fall of the sync of the line whose display has just been shown;
the line lasts 1365. Worked out by hand: display end = 237 + (HDS + 1 + HDW + 1) * 8 * divider.
"""

import pytest
from raster import Raster, reg, standard_display

from huc6270_python import Vdc
from huc6270_python import regs as r
from huc6270_python.chip import ACCESS_LATENCY_DOTS

FIRST_LINE = 25  # the frame line of display line 0 (VSW $02, VDS $17)
END = 1357  # the display's end in the standard mode (HDS 2, HDW $1F, 5 MHz)
STEP = 1365 + 237  # the next line's step


def make(
    patterns=16,
    *,
    wide=False,
    top=64,
    hsr=0x0202,
    hdr=0x041F,
    divider=4,
    mwr=0,
    cr=0x00C0,
    port_width=8,
):
    """A display with `patterns` patterns on lines `top` to `top` + 63, one frame run, and a board
    that keeps the lines coming while the CPU is held. `held` collects the waits."""
    held = []

    def serve(vdc):
        while vdc.bsy:
            raster.run_to(min(raster._next_line, vdc.next_event()))
        return raster.mclk

    vdc = Vdc(hold=held.append, serve=serve)
    for i in range(patterns // 2 if wide else patterns):
        vdc.sat[4 * i] = 64 + top
        vdc.sat[4 * i + 1] = 32
        vdc.sat[4 * i + 2] = 0x0200
        vdc.sat[4 * i + 3] = 0x3000 | (0x100 if wide else 0)
    standard_display(vdc, cr=cr)
    reg(vdc, r.HSR, hsr)
    reg(vdc, r.HDR, hdr)
    reg(vdc, r.MWR, mwr)
    raster = Raster(vdc, divider=divider)
    raster.run_frames(1)
    vdc.port_width = port_width
    return vdc, raster, held


def line_at(line):
    """The time at which the sync of display line `line` falls, in the second frame."""
    return (263 + FIRST_LINE + line) * 1365


def word_written(vdc, raster, at):
    raster.run_to(at)
    vdc.write(0, r.VRW, at)
    vdc.write(2, 0x34, at)
    vdc.write(3, 0x12, at)


def let_go(vdc, raster, line, at):
    """A word that wants the VRAM `at` clocks into display line `line`, so written its latency
    earlier: when it reaches the VRAM."""
    zero = line_at(line)
    word_written(vdc, raster, zero + at - ACCESS_LATENCY_DOTS * vdc.seq.divider)
    while vdc.bsy:
        raster.run_to(raster.mclk + 1)
    return raster.mclk - zero


# -- the window -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "patterns, wide, mwr, end",
    [
        (1, False, 0x0, END + 16),
        (8, False, 0x0, END + 8 * 16),
        (12, False, 0x0, END + 12 * 16),
        (12, True, 0x0, END + 12 * 16),
        (15, False, 0x0, END + 15 * 16),
        (16, False, 0x0, END + 16 * 16),
        (20, False, 0x0, END + 16 * 16),  # 16 at most
        (16, False, 0x4, END + 16 * 16),
        (6, False, 0x8, END + 6 * 32),
        (3, False, 0xC, END + 3 * 64),
        # cut two characters before the display: 1365 + 237 + 3 * 32 - 2 * 32
        (16, False, 0x8, 1634),
        (8, False, 0xC, 1634),
    ],
)
def test_the_fetch_takes_its_dots_for_each_pattern_from_the_displays_end(patterns, wide, mwr, end):
    vdc, raster, _ = make(patterns, wide=wide, mwr=mwr)
    assert let_go(vdc, raster, 80, END) == end


@pytest.mark.parametrize(
    "hsr, hdr, divider, display_end, end",
    [
        (0x0002, 0x061F, 4, 1293, 1293 + 256),
        (0x0502, 0x011F, 4, 1453, 1453 + 256),
        (0x0202, 0x0221, 4, 1421, 1634),  # cut
        (0x0102, 0x0123, 4, 1453, 1602),  # cut: HDS 1, two characters, so to the step
        (0x0002, 0x0124, 4, 1453, 1570),  # cut before the step: HDS 0
        (0x0503, 0x0627, 3, 1341, 1341 + 192),
        (0x0B02, 0x043F, 2, 1453, 1453 + 128),
    ],
)
def test_the_fetch_hangs_from_the_displays_end_at_any_geometry(hsr, hdr, divider, display_end, end):
    vdc, raster, _ = make(16, hsr=hsr, hdr=hdr, divider=divider)
    assert let_go(vdc, raster, 80, display_end + 2) == end


def test_before_and_after_the_fetch_the_blanking_is_the_cpus():
    end = END + 8 * 16
    vdc, raster, _ = make(8)
    assert let_go(vdc, raster, 80, end - 1) == end
    assert let_go(vdc, raster, 81, end) == end
    assert let_go(vdc, raster, 82, end + 8) == end + 8
    assert let_go(vdc, raster, 83, 260) == 260  # after the step, the fetch over


def test_a_word_from_the_end_of_the_display_waits_through_the_fetch():
    vdc, raster, _ = make(8, mwr=1)  # VM 1: the CPU's last slot is dots 2 and 3 of the cycle
    assert let_go(vdc, raster, 80, END - 8) == END + 8 * 16


def test_the_line_to_come_counts_and_not_the_line_shown():
    vdc, raster, _ = make(16)  # on display lines 64 to 127
    assert let_go(vdc, raster, 62, END) == END
    assert let_go(vdc, raster, 63, END) == END + 256
    assert let_go(vdc, raster, 126, END) == END + 256
    assert let_go(vdc, raster, 127, END) == END


def test_the_blanking_before_the_first_line_has_a_fetch_and_the_one_after_the_last_has_none():
    vdc, raster, _ = make(16, top=0)
    assert let_go(vdc, raster, -2, END) == END
    assert let_go(vdc, raster, -1, END) == END + 256
    vdc, raster, _ = make(16, top=192)  # display lines 192 to 255; the display ends with 223
    assert let_go(vdc, raster, 222, END) == END + 256
    assert let_go(vdc, raster, 223, END) == END


def test_a_fetch_that_runs_past_the_line_step_still_holds_the_vram():
    vdc, raster, _ = make(16, mwr=8)
    assert let_go(vdc, raster, 80, 1365 + 237 + 1) == 1634  # display line 81 has had its step
    assert let_go(vdc, raster, 126, 1365 + 237 + 1) == 1634  # 127, not yet 128
    # 128 has no sprites; the next dot, counted from the display's start (333 + 318 * 4)
    assert let_go(vdc, raster, 127, 1365 + 237 + 1) == 1365 + 237 + 3


@pytest.mark.parametrize("hdr", [0x0428, 0x0440])  # 41 characters, to just past the step; 65
@pytest.mark.parametrize(
    "at", [800, 1365 + 100, STEP - 1, STEP], ids=["shown", "after the sync", "last clock", "step"]
)
def test_a_display_as_long_as_the_line_waits_for_the_line_to_come(hdr, at):
    # VM 3 leaves the CPU no slot in the display, so a word waits to its end, which is the step
    # itself. The fetch then has one character's time: two are left free before the display.
    vdc, raster, _ = make(16, hdr=hdr, mwr=3)
    free = STEP + 3 if at == STEP else STEP  # the next dot, counted from the display's start
    assert let_go(vdc, raster, 62, at) == free
    assert let_go(vdc, raster, 63, at) == STEP + 32
    assert let_go(vdc, raster, 126, at) == STEP + 32
    assert let_go(vdc, raster, 127, at) == free


@pytest.mark.parametrize("hdr", [0x0428, 0x0440])
def test_a_word_written_at_the_step_that_ends_a_long_display(hdr):
    # wanted 24 clocks after the step; the dots count from the display's start
    vdc, raster, _ = make(16, hdr=hdr, mwr=3)
    assert let_go(vdc, raster, 62, STEP + 24) == STEP + 27
    assert let_go(vdc, raster, 63, STEP + 24) == STEP + 32
    assert let_go(vdc, raster, 126, STEP + 24) == STEP + 32
    assert let_go(vdc, raster, 127, STEP + 24) == STEP + 27


def test_a_display_as_long_as_the_line_before_the_first_line_and_after_the_last():
    vdc, raster, _ = make(16, top=0, hdr=0x0428, mwr=3)
    assert let_go(vdc, raster, -1, STEP - 1) == STEP - 1  # no display is on: the VRAM is free
    assert let_go(vdc, raster, -1, STEP) == STEP + 32
    vdc, raster, _ = make(16, top=192, hdr=0x0428, mwr=3)
    assert let_go(vdc, raster, 222, 800) == STEP + 32
    assert let_go(vdc, raster, 223, 800) == STEP


def test_the_blanking_before_the_first_line_counts_that_lines_sprites():
    vdc, raster, _ = make(16, top=1)  # on lines 1 to 64
    assert let_go(vdc, raster, -1, END) == END
    assert let_go(vdc, raster, 0, END) == END + 256


def test_a_narrow_display_counts_only_the_sprites_it_searches():
    # 16 characters: 2 * 16 + 1 = 33 entries of the table at SM 0 [mfr: 2.4.1 (6)]
    end = 237 + (3 + 16) * 32
    vdc, raster, _ = make(0, hdr=0x040F)
    for entry in range(30, 40):
        for i, word in enumerate((64 + 64, 32, 0x0200, 0x3000)):
            vdc.sat[4 * entry + i] = word
    assert let_go(vdc, raster, 80, end) == end + 3 * 16  # 30, 31 and 32


def test_the_access_width_counts_as_the_vertical_blanking_took_it():
    vdc, raster, _ = make(8)
    raster.run_to(line_at(70))
    reg(vdc, r.MWR, 0x0C, raster.mclk)  # SM 3 [mfr: MWR: valid at the vertical blanking]
    assert let_go(vdc, raster, 80, END) == END + 8 * 16


def test_a_word_late_in_a_long_fetch_still_waits():
    vdc, raster, _ = make(16)
    assert let_go(vdc, raster, 80, END + 200) == END + 256
    assert let_go(vdc, raster, 81, END + 255) == END + 256


@pytest.mark.parametrize("before, after, end", [(0xC0, 0x80, END), (0x80, 0xC0, END + 256)])
def test_the_sprite_layers_bit_counts_as_it_is_when_the_word_comes(before, after, end):
    # HYPOTHESIS: where the chip takes it for the fetch is not known (sprite_fetch_end)
    vdc, raster, _ = make(16, cr=before)
    raster.run_to(line_at(80) + 700)  # in the display of the line before the fetch
    reg(vdc, r.CR, after, raster.mclk)
    assert let_go(vdc, raster, 80, END) == end


@pytest.mark.parametrize("cr, end", [(0x0040, END + 256), (0x0080, END), (0x0000, END)])
def test_the_fetch_needs_the_sprite_layer_and_not_the_background(cr, end):
    vdc, raster, _ = make(16, cr=cr)
    assert let_go(vdc, raster, 80, END) == end


def test_burst_mode_fetches_nothing_even_if_the_sprites_are_enabled_in_it():
    vdc, raster, _ = make(16, cr=0)  # the frame began with both layers off
    raster.run_frames(1)
    raster.run_to(line_at(263 + 70))
    reg(vdc, r.CR, 0x00C0, raster.mclk)
    assert let_go(vdc, raster, 263 + 80, END) == END


# -- which accesses are held ----------------------------------------------------------------------


@pytest.mark.parametrize("register", [r.VRW, r.MAWR, r.MARR])
@pytest.mark.parametrize("port", [2, 3])
def test_either_byte_of_the_vram_registers_waits_for_the_pending_word(register, port):
    vdc, raster, held = make(8)
    zero = line_at(80)
    word_written(vdc, raster, zero + END)
    assert held == []  # the first word is taken at once
    raster.run_to(zero + END + 20)
    vdc.write(0, register, raster.mclk)
    assert held == [] and vdc.bsy  # selecting a register does not wait
    vdc.write(port, 0x05, raster.mclk)
    assert held == [8 * 16 - 20]


def test_a_status_read_and_a_register_outside_the_vram_port_do_not_wait():
    vdc, raster, held = make(8)
    zero = line_at(80)
    word_written(vdc, raster, zero + END)
    assert vdc.read(0, zero + END + 10) & r.BSY
    reg(vdc, r.BXR, 0x0123, zero + END + 12)
    reg(vdc, 0x12, 0x0010 & 0xFF, zero + END + 14)
    assert held == [] and vdc.bsy


def test_a_low_byte_held_leaves_the_words_whole():
    vdc, raster, held = make(8)
    zero = line_at(80)
    reg(vdc, r.MAWR, 0x0700, zero)
    word_written(vdc, raster, zero + END)
    vdc.write(2, 0x78, zero + END + 15)
    assert vdc.vram[0x700] == 0x1234
    vdc.write(3, 0x56, raster.mclk + 45)
    raster.advance(45 + 28)
    assert vdc.vram[0x701] == 0x5678 and held == [8 * 16 - 15]


def test_a_read_waits_for_the_fetch_to_end():
    vdc, raster, held = make(8)
    zero = line_at(80)
    vdc.vram[0x0700] = 0xBEEF
    raster.run_to(zero + END)
    reg(vdc, r.MARR, 0x0700, zero + END)
    vdc.write(0, r.VRW, zero + END)
    assert vdc.read(2, zero + END + 30) == 0xEF
    assert held == [8 * 16 - 30]


def test_a_data_reads_low_byte_does_not_wait_for_a_pending_write():
    vdc, raster, held = make(8)
    zero = line_at(80)
    vdc.vram[0x0700] = 0xBEEF
    reg(vdc, r.MARR, 0x0700, zero)
    raster.run_to(zero + END)  # the word is in the buffer by now
    word_written(vdc, raster, zero + END)
    assert vdc.read(2, zero + END + 30) == 0xEF
    assert held == [] and vdc.bsy


def test_the_16_bit_port_asks_for_no_wait_once_the_word_is_stored():
    vdc, raster, _ = make(8, port_width=16)
    zero = line_at(80)
    raster.run_to(zero + END)
    vdc.write(0, r.VRW, zero + END)
    vdc.write16(2, 0x1234, zero + END)
    assert vdc.bsy
    vdc._serve = lambda chip: pytest.fail("the board was asked to serve a word already stored")
    vdc.write16(2, 0x5678, zero + END + 8 * 16 + 10)  # nothing has run the chip up to here


def test_the_16_bit_port_waits_once_and_stores_after_the_wait():
    vdc, raster, held = make(8, port_width=16)
    zero = line_at(80)
    raster.run_to(zero + END)
    vdc.write16(0, r.MAWR, zero + END)
    vdc.write16(2, 0x0700, zero + END)
    vdc.write16(0, r.VRW, zero + END)
    vdc.write16(2, 0x1234, zero + END)
    vdc.write16(2, 0x5678, zero + END + 10)
    assert vdc.vram[0x700] == 0x1234 and vdc.bsy  # let go; the second word has its own time
    raster.run_to(zero + 1365 + 141 + 32)  # ready at END + 152, in the sync's first dots
    assert not vdc.bsy
    assert held == [8 * 16 - 10]
    assert (vdc.vram[0x700], vdc.vram[0x701]) == (0x1234, 0x5678)
