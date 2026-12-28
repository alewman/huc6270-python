# SPDX-License-Identifier: MIT
"""What a board supplies: the line geometry, the port width (the 8/16 pin) and raw pixels.

The PC Engine's values are the defaults, and every other test runs with them. The PC-FX's two
additions are judged by the documents pcfx-python cites: PC-FX_Info's HuC6270 pinout (pins D0-D15,
A0-A1, 8/16, VD0-VD7, SP8G, DISP; PFI) and trap15's PC-FX pages (T15 "HuC6270": register select and
status at 400h, data at 404h, each register "(Half)", VWR/VRR increment, LENR starts the DMA).
U21 (a word access acts as the byte pair LSB then MSB) is pcfx-python's decision 8, HYPOTHESIS.
"""

import random

import pytest
from raster import Raster, reg, standard_display
from test_pictures import FIRST_DOT, FIRST_LINE
from test_pictures import make as make_picture

from huc6270_python import DISP, HSYNC_CLOCKS, LINE_CLOCKS, Vdc
from huc6270_python import regs as r

# -- the line geometry ---------------------------------------------------------------------------


def test_the_defaults_are_the_pc_engines_line():
    vdc = Vdc()
    assert (vdc.line_clocks, vdc.hsync_clocks) == (LINE_CLOCKS, HSYNC_CLOCKS) == (1365, 237)
    assert vdc.port_width == 8 and not vdc.raw_pixels


def test_hsync_clocks_moves_the_line_step_and_the_display():
    vdc = Vdc(hsync_clocks=200)
    standard_display(vdc)
    raster = Raster(vdc)
    line = (263 + 100) * LINE_CLOCKS
    raster.run_to(line + 1300)
    assert vdc.seq.active_start - vdc.seq.origin == 200 + 3 * 8 * 4


def test_line_clocks_sets_the_row_and_the_sprite_table_transfer():
    vdc = Vdc(line_clocks=1364)
    standard_display(vdc, cr=0x00C8)
    raster = Raster(vdc)
    raster.run_frames(1)
    assert all(len(row) == 1364 // 4 for row in raster.rows.values())
    reg(vdc, r.DCR, 0x0001, raster.mclk)
    reg(vdc, r.SATB, 0x7F00, raster.mclk)
    vdc.status = 0
    vblank = raster.step_until(lambda: vdc.status & r.VD, step=1)
    assert raster.line_and_offset(vblank)[0] == 25 + 0xDF + 1
    done = raster.step_until(lambda: vdc.status & r.DS, step=1)
    assert done - vblank == 3 * 1364


# -- the 16-bit port -----------------------------------------------------------------------------


def word_reg(vdc, register, value, mclk=0):
    vdc.write16(0, register, mclk)
    vdc.write16(2, value, mclk)


def test_port_width_is_8_or_16_and_the_word_ports_need_16():
    with pytest.raises(ValueError):
        Vdc(port_width=12)
    vdc = Vdc()
    with pytest.raises(RuntimeError):
        vdc.read16(0, 0)
    with pytest.raises(RuntimeError):
        vdc.write16(0, 5, 0)


def test_a_word_write_stores_the_whole_register():
    vdc = Vdc(port_width=16)
    word_reg(vdc, r.CR, 0x10C8)
    assert vdc.regs.select == r.CR and vdc.regs.value[r.CR] == 0x10C8
    assert vdc.regs.increment == 64
    vdc.write16(0, 0xFFE0 | r.BXR, 0)  # the select keeps the low five bits
    assert vdc.regs.select == r.BXR


def test_a_word_write_to_vwr_writes_vram_and_steps_mawr():
    vdc = Vdc(port_width=16)
    word_reg(vdc, r.MAWR, 0x0100)
    word_reg(vdc, r.VRW, 0x1234)
    vdc.write16(2, 0xABCD, 100)  # VWR stays selected; the first word is stored by now
    vdc.catch_up(200)
    assert vdc.vram[0x100] == 0x1234 and vdc.vram[0x101] == 0xABCD
    assert vdc.regs.value[r.MAWR] == 0x0102


def test_a_word_read_of_vrr_takes_the_word_and_steps_marr():
    vdc = Vdc(port_width=16)
    vdc.vram[0x200], vdc.vram[0x201] = 0xABCD, 0x1111
    word_reg(vdc, r.MARR, 0x0200)
    vdc.write16(0, r.VRW, 0)
    assert vdc.read16(2, 0) == 0xABCD
    assert vdc.regs.value[r.MARR] == 0x0201
    assert vdc.read16(2, 0) == 0x1111


def test_a_word_read_of_the_status_port_clears_the_flags():
    vdc = Vdc(port_width=16)
    vdc.status = r.VD | r.RR
    assert vdc.read16(0, 0) == r.VD | r.RR
    assert vdc.read16(0, 0) == 0 and not vdc.irq1


def test_a_word_write_to_lenr_starts_the_transfer():
    vdc = Vdc(port_width=16)
    word_reg(vdc, r.SOUR, 0x1000)
    word_reg(vdc, r.DESR, 0x2000)
    word_reg(vdc, r.LENR, 0x0003)
    assert vdc.dma.running


def run_both(script, seed):
    """`script` of word accesses on a 16-bit chip and as byte pairs on an 8-bit one, during a
    display (accesses wait for slots); returns both chips and their held clocks."""
    rng = random.Random(seed)
    held = {8: 0, 16: 0}
    chips = {}
    for width in (8, 16):

        def hold(clocks, width=width):
            held[width] += clocks

        vdc = Vdc(port_width=width, hold=hold)
        vdc.vram = __import__("array").array("H", (rng.getrandbits(16) for _ in range(0x8000)))
        rng.seed(seed)
        standard_display(vdc, cr=0x00C0)
        chips[width] = (vdc, Raster(vdc))
    for _vdc, raster in chips.values():
        raster.run_to((263 + 60) * LINE_CLOCKS + 400)
    out = {8: [], 16: []}
    for op, port, value, gap in script:
        for width, (vdc, raster) in chips.items():
            raster.advance(gap)
            t = raster.mclk + held[width]
            if width == 16:
                if op == "w":
                    vdc.write16(port, value, t)
                else:
                    out[16].append(vdc.read16(port, t))
            elif op == "w" and port == 0:
                vdc.write(0, value & 0xFF, t)
            elif op == "w":
                vdc.write(2, value & 0xFF, t)
                vdc.write(3, value >> 8, raster.mclk + held[8])  # the first byte may have waited
            elif port == 0:
                out[8].append(vdc.read(0, t))
            else:
                low = vdc.read(2, t)
                out[8].append(vdc.read(3, raster.mclk + held[8]) << 8 | low)
    return chips, held, out


def test_word_accesses_equal_byte_pairs_u21():
    """U21's reading, checked as a property: words and byte pairs give the same VRAM, registers,
    values read and CPU hold, through slot waits in the display."""
    script = []
    rng = random.Random(7)
    for _ in range(300):
        kind = rng.choice(["MAWR", "VWR", "MARR", "VRR", "status", "CR"])
        gap = rng.choice([0, 1, 3, 12])
        if kind == "MAWR":
            script += [("w", 0, r.MAWR, gap), ("w", 2, rng.getrandbits(15), 0), ("w", 0, r.VRW, 0)]
        elif kind == "VWR":
            script += [("w", 2, rng.getrandbits(16), gap)]
        elif kind == "MARR":
            script += [("w", 0, r.MARR, gap), ("w", 2, rng.getrandbits(15), 0), ("w", 0, r.VRW, 0)]
        elif kind == "VRR":
            script += [("r", 2, 0, gap)]
        elif kind == "CR":
            script += [("w", 0, r.CR, gap), ("w", 2, 0x00C0 | rng.choice([0, 0x0800]), 0)]
            script += [("w", 0, r.VRW, 0)]
        else:
            script += [("r", 0, 0, gap)]
    chips, held, out = run_both(script, 3)
    (a, _), (b, _) = chips[8], chips[16]
    assert out[8] == out[16]
    assert held[8] == held[16] and held[8] > 0
    assert list(a.vram) == list(b.vram)
    assert a.regs.value == b.regs.value and a.regs.read_buffer == b.regs.read_buffer


# -- raw pixels ----------------------------------------------------------------------------------


def raw_rows(**kw):
    vdc, raster = make_picture()
    raw, raw_raster = make_picture()
    raw.raw_pixels = True
    for v in (vdc, raw):
        for key, value in kw.items():
            setattr(v, key, value)
    raster.run_frames(2)
    raw_raster.run_frames(2)
    return raster.rows, raw_raster.rows


def test_raw_pixels_carry_disp_over_the_display_width_and_nothing_else():
    plain, raw = raw_rows()
    assert plain.keys() == raw.keys()
    for key in plain:
        assert [p & 0x1FF for p in raw[key]] == plain[key]
        assert not any(p & DISP for p in plain[key])
    line = raw[(1, FIRST_LINE)]
    assert [bool(p & DISP) for p in line] == [
        FIRST_DOT <= x < FIRST_DOT + 256 for x in range(len(line))
    ]
    assert not any(p & DISP for p in raw[(1, FIRST_LINE - 1)])  # not a display line
    assert not any(p & DISP for p in raw[(1, FIRST_LINE + 224)])


def test_raw_pixels_off_in_burst_mode():
    vdc = Vdc(raw_pixels=True)
    standard_display(vdc, cr=0x0000)
    raster = Raster(vdc)
    raster.run_frames(2)
    # frame 0 draws: burst mode is taken when the VDC's first frame begins (the power-on frame
    # runs with the registers' zeros until then)
    assert not any(p & DISP for (frame, _), row in raster.rows.items() if frame == 1 for p in row)


def test_raw_pixels_of_a_display_started_before_the_row():
    vdc = Vdc(raw_pixels=True)
    seq = vdc.seq
    seq.divider, seq.origin, seq.display_line, seq.cr_cache = 4, 0, True, 0
    seq.active_start = HSYNC_CLOCKS - 14 * 4
    seq.active_end = seq.active_start + 256 * 4
    vdc.render_line()
    assert [bool(p & DISP) for p in vdc._row] == [x < 242 for x in range(1365 // 4)]


def test_a_longer_line_lets_a_late_display_start():
    """The display starts only before the next line step (`line_clocks` after this one): with
    HDS 44 the start is 1,440 clocks after the step, past a 1,365-clock line (never drawn), inside
    a 1,600-clock one (drawn from inside the next line's sync, cut at its step)."""
    for line_clocks, drawn in ((1365, False), (1600, True)):
        vdc = Vdc(line_clocks=line_clocks, raw_pixels=True)
        standard_display(vdc)
        reg(vdc, r.HSR, 0x2C02)
        raster = Raster(vdc)
        raster.run_to((263 + 40) * line_clocks)
        rows = [row for (frame, _), row in raster.rows.items() if frame == 1]
        assert all(len(row) == line_clocks // 4 for row in rows)
        assert any(p & DISP for row in rows for p in row) == drawn


# -- the VRAM fitted -----------------------------------------------------------------------------


def test_vram_words_is_32k_or_64k_and_32k_is_the_default():
    assert len(Vdc().vram) == 0x8000 and Vdc().vram_words == 0x8000
    assert len(Vdc(vram_words=0x10000).vram) == 0x10000
    with pytest.raises(ValueError):
        Vdc(vram_words=0x4000)


@pytest.mark.parametrize("words", [0x8000, 0x10000])
def test_the_upper_half_is_memory_only_when_fitted(words):
    vdc = Vdc(vram_words=words)
    reg(vdc, r.MAWR, 0xFF00)
    reg(vdc, r.VRW, 0x1234)
    reg(vdc, r.MARR, 0xFF00)
    vdc.write(0, r.VRW, 0)
    value = vdc.read(2, 0) | vdc.read(3, 0) << 8
    assert value == (0x1234 if words == 0x10000 else 0)


def test_64k_words_draw_tiles_sprites_and_the_sprite_table_from_the_upper_half():
    vdc = Vdc(vram_words=0x10000)
    for i in range(32 * 32):
        vdc.vram[i] = 0xA00  # tile $A00 = VRAM $A000: zeros
    vdc.vram[0] = 0x3000 | 0x880  # BAT (0, 0): palette 3, tile $880 = VRAM $8800
    for y in range(8):
        vdc.vram[0x8800 + y] = 0xFF  # plane 0 set: colour 1
    cell = 0x240  # VRAM $9000
    for plane in range(4):
        vdc.vram[cell * 64 + 16 * plane] = 0xFFFF if 9 >> plane & 1 else 0
    for i, word in enumerate([64, 32 + 16, cell << 1, 5]):
        vdc.vram[0xFF00 + i] = word
    standard_display(vdc, cr=0x00C8)
    raster = Raster(vdc)
    raster.run_frames(1)
    reg(vdc, r.DCR, 0x0001, raster.mclk)
    reg(vdc, r.SATB, 0xFF00, raster.mclk)
    vdc.status = 0
    raster.step_until(lambda: vdc.status & r.VD, step=1)
    assert list(vdc.sat[:4]) == [64, 32 + 16, cell << 1, 5]
    reg(vdc, r.CR, 0x00C0, raster.mclk)
    frame = raster.mclk // (263 * LINE_CLOCKS) + 1
    raster.run_to((frame * 263 + FIRST_LINE + 2) * LINE_CLOCKS)
    line = raster.rows[(frame, FIRST_LINE)]
    assert line[FIRST_DOT : FIRST_DOT + 8] == [0x031] * 8
    assert line[FIRST_DOT + 16 : FIRST_DOT + 32] == [0x100 | 0x50 | 9] * 16
