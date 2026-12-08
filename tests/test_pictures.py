# SPDX-License-Identifier: MIT
"""The background, the sprites and the two DMAs, the chip on its own (tests/raster.py).

Judges: pcetech sections 5.2-5.4 (tier 2) and Hudson's HuC6270 manual (tier 3), as cited in the
modules. pcengine-python's tests/test_vdc_background.py and test_vdc_sprites.py check the same
rules through the board's picture; these check the chip's own row (VD0-VD7 + SP8G per dot).
"""

from raster import Raster, reg, standard_display

from huc6270_python import LINE_CLOCKS, Vdc
from huc6270_python import regs as r

FIRST_DOT = 24  # (HDS 2 + 1) * 8 dots after the sync ends
FIRST_LINE = 25  # the display period starts at frame line 25 (VSW $02, VDS $17)
BLANK_TILE = 0x200  # VRAM $2000: zeros
COLOURS = [1, 2, 3, 4, 5, 6, 7, 8]


def put_tile(vdc, tile, rows):
    """`rows`: 8 lists of 8 pixel values (0-15), planar as pcetech 5.2."""
    base = tile * 16
    for y, pixels in enumerate(rows):
        planes = [0, 0, 0, 0]
        for x, value in enumerate(pixels):
            for plane in range(4):
                if value >> plane & 1:
                    planes[plane] |= 1 << (7 - x)
        vdc.vram[base + y] = planes[0] | planes[1] << 8
        vdc.vram[base + y + 8] = planes[2] | planes[3] << 8


def put_sprite(vdc, index, *, y, x, cell, palette, priority=False, colour=1, width=16):
    """A sprite whose first line is `colour` over `width` pixels (plane by plane)."""
    vdc.sat[4 * index : 4 * index + 4] = __import__("array").array(
        "H", [y, x, cell << 1, palette | (0x80 if priority else 0)]
    )
    address = cell * 64
    bits = (0xFFFF << (16 - width)) & 0xFFFF
    for plane in range(4):
        vdc.vram[address + 16 * plane] = bits if colour >> plane & 1 else 0


def make(cr=0x00C0):
    vdc = Vdc()
    for i in range(32 * 32):
        vdc.vram[i] = BLANK_TILE
    vdc.vram[0] = 0x3000 | 0x100  # BAT (0, 0): palette 3, tile $100
    put_tile(vdc, 0x100, [[(c + y) & 15 for c in COLOURS] for y in range(8)])
    standard_display(vdc, cr=cr)
    return vdc, Raster(vdc)


def row(raster, line, frame=1):
    raster.run_to((frame * 263 + line + 2) * LINE_CLOCKS)
    return raster.rows[(frame, line)]


def test_the_background_starts_at_the_display_start():
    _vdc, raster = make()
    line = row(raster, FIRST_LINE)
    assert line[FIRST_DOT : FIRST_DOT + 8] == [0x30 | c for c in COLOURS]
    assert line[FIRST_DOT + 8] == 0x000  # the blank tile: colour 0 of palette 0
    assert line[FIRST_DOT - 1] == 0x100  # before the display: overscan (sprite colour 0)
    assert line[FIRST_DOT + 256] == 0x100 and len(line) == 1365 // 4


def test_the_next_line_takes_the_next_tile_line_and_byr_offsets_it():
    vdc, raster = make()
    assert row(raster, FIRST_LINE + 1)[FIRST_DOT : FIRST_DOT + 8] == [
        0x30 | (c + 1) & 15 for c in COLOURS
    ]
    vdc, raster = make()
    reg(vdc, r.BYR, 2)
    assert row(raster, FIRST_LINE)[FIRST_DOT : FIRST_DOT + 8] == [
        0x30 | (c + 2) & 15 for c in COLOURS
    ]


def test_bxr_scrolls_the_background_left():
    vdc, raster = make()
    reg(vdc, r.BXR, 3)
    line = row(raster, FIRST_LINE)
    assert line[FIRST_DOT : FIRST_DOT + 5] == [0x30 | c for c in COLOURS[3:]]
    assert line[FIRST_DOT + 5] == 0x000


def test_the_background_enable_bit_and_the_both_off_backdrop():
    _vdc, raster = make(cr=0x0040)  # sprites only: the backdrop inside the width (C30)
    line = row(raster, FIRST_LINE)
    assert line[FIRST_DOT : FIRST_DOT + 8] == [0x000] * 8
    assert line[FIRST_DOT - 1] == 0x100


def test_a_sprite_in_front_where_the_background_is_transparent():
    vdc, raster = make()
    put_sprite(vdc, 0, y=64, x=32 + 8, cell=0x100, palette=5, colour=9)
    line = row(raster, FIRST_LINE)
    assert line[FIRST_DOT + 8 : FIRST_DOT + 24] == [0x100 | 0x50 | 9] * 16
    assert line[FIRST_DOT + 24] == 0x000


def test_sprite_priority_against_an_opaque_background():
    vdc, raster = make()
    put_sprite(vdc, 0, y=64, x=32, cell=0x100, palette=5, colour=9)  # behind
    line = row(raster, FIRST_LINE)
    assert line[FIRST_DOT : FIRST_DOT + 8] == [0x30 | c for c in COLOURS]
    assert line[FIRST_DOT + 8] == 0x159
    vdc, raster = make()
    put_sprite(vdc, 0, y=64, x=32, cell=0x100, palette=5, colour=9, priority=True)
    assert row(raster, FIRST_LINE)[FIRST_DOT : FIRST_DOT + 8] == [0x159] * 8


def test_the_sprite_enable_bit():
    vdc, raster = make(cr=0x0080)
    put_sprite(vdc, 0, y=64, x=32 + 8, cell=0x100, palette=5, colour=9)
    assert row(raster, FIRST_LINE)[FIRST_DOT + 8] == 0x000


def test_the_first_sprite_in_the_table_wins_and_sprite_0_collides():
    vdc, raster = make(cr=0x00C1)
    put_sprite(vdc, 0, y=64, x=32 + 8, cell=0x100, palette=5, colour=9)
    put_sprite(vdc, 1, y=64, x=32 + 16, cell=0x101, palette=6, colour=10)
    line = row(raster, FIRST_LINE)
    assert line[FIRST_DOT + 16 : FIRST_DOT + 24] == [0x159] * 8  # sprite 0 over sprite 1
    assert line[FIRST_DOT + 24] == 0x16A
    assert vdc.status & r.CR_FLAG


def test_seventeen_sprites_on_a_line_overflow():
    vdc, raster = make(cr=0x00C2)
    for i in range(16):
        put_sprite(vdc, i, y=64, x=32 + 8 * i, cell=0x100, palette=5, colour=9)
    put_sprite(vdc, 16, y=64, x=32 + 200, cell=0x100, palette=5, colour=9)
    line = row(raster, FIRST_LINE)
    assert vdc.status & r.OR
    assert line[FIRST_DOT + 8 * 15 + 15] == 0x159
    assert line[FIRST_DOT + 200] == 0x000  # the seventeenth is not drawn


def test_vram_to_vram_dma_copies_and_flags_done():
    vdc, raster = make(cr=0x0000)  # burst mode: the transfer is never paused
    raster.run_frames(2)
    for i in range(16):
        vdc.vram[0x1000 + i] = 0x1111 * (i + 1) & 0xFFFF
    now = raster.mclk
    reg(vdc, r.DCR, 0x0002, now)
    reg(vdc, r.SOUR, 0x1000, now)
    reg(vdc, r.DESR, 0x1800, now)
    reg(vdc, r.LENR, 0x000F, now)  # 16 words; the MSB starts it
    assert vdc.dma.busy
    raster.advance(LINE_CLOCKS)
    assert list(vdc.vram[0x1800:0x1810]) == list(vdc.vram[0x1000:0x1010])
    assert vdc.status & r.DV and not vdc.dma.busy


def test_vram_to_vram_dma_steps_down_with_dcr():
    vdc, raster = make(cr=0x0000)
    raster.run_frames(2)
    vdc.vram[0x1000], vdc.vram[0x0FFF] = 0xAAAA, 0xBBBB
    now = raster.mclk
    reg(vdc, r.DCR, 0x000C, now)  # source and destination decrement
    reg(vdc, r.SOUR, 0x1000, now)
    reg(vdc, r.DESR, 0x1800, now)
    reg(vdc, r.LENR, 0x0001, now)
    raster.advance(LINE_CLOCKS)
    assert vdc.vram[0x1800] == 0xAAAA and vdc.vram[0x17FF] == 0xBBBB


def test_the_sprite_table_dma_runs_at_vertical_blanking_and_flags_three_lines_later():
    vdc, raster = make(cr=0x00C8)
    for i in range(256):
        vdc.vram[0x7F00 + i] = i
    raster.run_frames(1)
    reg(vdc, r.DCR, 0x0001, raster.mclk)
    reg(vdc, r.SATB, 0x7F00, raster.mclk)  # the MSB arms it
    vdc.status = 0
    vblank = raster.step_until(lambda: vdc.status & r.VD, step=1)
    assert list(vdc.sat) == list(range(256))
    assert not vdc.status & r.DS
    done = raster.step_until(lambda: vdc.status & r.DS, step=1)
    assert done - vblank == 3 * LINE_CLOCKS


def test_vram_to_vram_dma_without_its_done_enable_sets_no_flag():
    vdc, raster = make(cr=0x0000)
    raster.run_frames(2)
    now = raster.mclk
    reg(vdc, r.SOUR, 0x1000, now)
    reg(vdc, r.DESR, 0x1800, now)
    reg(vdc, r.LENR, 0x0003, now)
    raster.advance(LINE_CLOCKS)
    assert not vdc.dma.busy and not vdc.status & r.DV


def test_a_byr_write_during_the_display_shows_as_byr_plus_one_on_the_next_line():
    """[mfr: BYR] the vertical counter is reloaded by the write and counts at the next line step."""
    vdc, raster = make()
    raster.run_to((263 + FIRST_LINE + 26) * LINE_CLOCKS + 600)  # inside display line 26
    reg(vdc, r.BYR, 4, raster.mclk)
    assert row(raster, FIRST_LINE + 27)[FIRST_DOT : FIRST_DOT + 8] == [
        0x30 | (c + 5) & 15 for c in COLOURS
    ]


def test_the_collision_flag_waits_for_the_beam_and_its_enable():
    """U3/U26: the flag rises when the beam reaches the pixel, if CR still enables it then."""
    vdc, raster = make(cr=0x00C1)
    put_sprite(vdc, 0, y=64, x=32 + 200, cell=0x100, palette=5, colour=9)
    put_sprite(vdc, 1, y=64, x=32 + 200, cell=0x101, palette=6, colour=10)
    line = (263 + FIRST_LINE) * LINE_CLOCKS
    raster.run_to(line)
    vdc.status = 0
    raster.run_to(line + 237 + (FIRST_DOT + 100) * 4)  # drawn, the beam not yet at column 200
    assert not vdc.status & r.CR_FLAG
    reg(vdc, r.CR, 0x00C0, raster.mclk)
    raster.run_to(line + LINE_CLOCKS)
    assert not vdc.status & r.CR_FLAG


def test_a_vram_write_in_the_display_waits_for_the_next_cpu_slot():
    """U1 (provisional): mode 0's CPU slots are dots 0, 2, 4 and 6 of each 8-dot cycle from the
    display start; BSY until the write commits."""
    vdc, raster = make()
    line = (263 + FIRST_LINE + 10) * LINE_CLOCKS
    start = line + 237 + FIRST_DOT * 4
    raster.run_to(start + 4)  # dot 1 of the display: the next slot is dot 2
    reg(vdc, r.MAWR, 0x0300, raster.mclk)
    reg(vdc, r.VRW, 0x5A5A, raster.mclk)
    assert vdc.bsy and vdc.read(0, raster.mclk) & r.BSY
    raster.run_to(start + 7)
    assert vdc.bsy
    raster.run_to(start + 8)
    assert not vdc.bsy and vdc.vram[0x300] == 0x5A5A
