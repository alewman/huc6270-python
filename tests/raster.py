# SPDX-License-Identifier: MIT
"""A minimal sync generator for testing the chip on its own: what a board does for the VDC.

It follows pcengine-python's `Board` (its `_step`, `_new_line` and `_end_row`, the order of
record): a line starts every `line_clocks` master clocks with the horizontal sync falling
(`Vdc.hsync`), the vertical sync falls after the horizontal one on line `frame_lines - 3`
(`Vdc.vsync`), and a line's row is taken `hsync_clocks` after the next line starts (after the
chip has run to one clock before). Events due at the same time go row end, line start, chip.
"""

from __future__ import annotations

from huc6270_python import Vdc


class Raster:
    def __init__(self, vdc: Vdc, *, divider: int = 4, frame_lines: int = 263) -> None:
        self.vdc = vdc
        self.divider = divider
        self.frame_lines = frame_lines
        self.mclk = 0
        self.line = 0  # the frame line now running
        self.frame = 0
        self.rows: dict[tuple[int, int], list[int]] = {}  # (frame, line) -> the line's row
        self._row_end: int | None = None
        self._row_of: tuple[int, int] | None = None
        self._next_line = vdc.line_clocks
        vdc.hsync(0, divider)

    def _new_line(self, at: int) -> None:
        vdc = self.vdc
        vdc.catch_up(at)
        self._row_of = (self.frame, self.line)
        self._row_end = at + vdc.hsync_clocks
        self.line += 1
        if self.line == self.frame_lines:
            self.line, self.frame = 0, self.frame + 1
        self._next_line = at + vdc.line_clocks
        vdc.hsync(at, self.divider)
        if self.line == self.frame_lines - 3:
            vdc.vsync()

    def _end_row(self, at: int) -> None:
        vdc = self.vdc
        vdc.catch_up(at - 1)
        assert self._row_of is not None
        self.rows[self._row_of] = list(vdc.pixel_row(vdc.line_clocks // self.divider))
        self._row_end = None

    def run_to(self, target: int) -> None:
        vdc = self.vdc
        while True:
            line_at, row_at, vdc_at = self._next_line, self._row_end, vdc.next_event()
            if (
                row_at is not None
                and row_at <= target
                and row_at <= line_at
                and (vdc_at is None or row_at <= vdc_at)
            ):
                self._end_row(row_at)
            elif line_at <= target and (vdc_at is None or line_at <= vdc_at):
                self._new_line(line_at)
            elif vdc_at is not None and vdc_at <= target:
                vdc.catch_up(vdc_at)
            else:
                break
        vdc.catch_up(target)
        self.mclk = max(self.mclk, target)

    def advance(self, clocks: int) -> None:
        self.run_to(self.mclk + clocks)

    def run_frames(self, frames: int) -> None:
        self.advance(frames * self.frame_lines * self.vdc.line_clocks)

    def step_until(self, predicate, limit: int | None = None, step: int = 4) -> int:
        end = self.mclk + (
            limit if limit is not None else 2 * self.frame_lines * self.vdc.line_clocks
        )
        while self.mclk < end:
            self.advance(step)
            if predicate():
                return self.mclk
        raise AssertionError("condition never became true")

    def line_and_offset(self, mclk: int) -> tuple[int, int]:
        absolute, offset = divmod(mclk, self.vdc.line_clocks)
        return absolute % self.frame_lines, offset


def reg(vdc: Vdc, register: int, value: int, mclk: int = 0) -> None:
    """`ST0 #reg; ST1 #lsb; ST2 #msb`: select, then the LSB, then the MSB."""
    vdc.write(0, register, mclk)
    vdc.write(2, value & 0xFF, mclk)
    vdc.write(3, value >> 8, mclk)


def standard_display(vdc: Vdc, *, cr: int = 0x00C8, mclk: int = 0) -> None:
    """The 256x224 mode of pcetech 7: HDS 2, HSW 2, HDE 4, HDW $1F, VDS $17, VSW $02, VDW $DF,
    VCR $0C."""
    reg(vdc, 0x0A, 0x0202, mclk)
    reg(vdc, 0x0B, 0x041F, mclk)
    reg(vdc, 0x0C, 0x1702, mclk)
    reg(vdc, 0x0D, 0x00DF, mclk)
    reg(vdc, 0x0E, 0x000C, mclk)
    reg(vdc, 0x05, cr, mclk)
