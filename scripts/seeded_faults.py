#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# The fault table keeps each fault on one line, as the file it edits (E501 is off for scripts/).
"""Seeded one-line faults in the chip, each run through the unit tests.

A gate that cannot fail proves nothing (methodology, "Gates"). Each fault replaces one exact
fragment (it must occur once in its file) in a fresh copy of ``src/`` and ``tests/`` (fresh
timestamps), then runs the tests there; the fault is caught when they fail. A fault that changes
nothing observable is an equivalent mutant: listed with its reason, not counted. Downstream, the
boards' own gates (pcengine-python's pictures and the Rust lockstep) see the chip again.

    nice taskset -c 0-19,21-31 .venv/bin/python -I scripts/seeded_faults.py [--jobs 2] [--only N]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = "src/huc6270_python/"

# (name, file, old, new)
FAULTS = [
    # the port and VRAM access
    (
        "register select keeps six bits",
        "chip.py",
        "            regs.select = value & 0x1F\n            return",
        "            regs.select = value & 0x3F\n            return",
    ),
    (
        "VWR LSB written straight to VRAM",
        "chip.py",
        "            if not msb:\n                regs.write_latch = value\n                return",
        "            if not msb:\n                regs.write_latch = value\n                self.vram[regs.value[r.MAWR] & 0x7FFF] = value\n                return",
    ),
    (
        "MAWR does not advance",
        "chip.py",
        "            regs.value[r.MAWR] = (address + regs.increment) & 0xFFFF",
        "            regs.value[r.MAWR] = address",
    ),
    (
        "MARR does not advance after a VRR read",
        "chip.py",
        "            self.regs.value[r.MARR] = (self.regs.value[r.MARR] + self.regs.increment) & 0xFFFF\n            self._pending_read = self.regs.value[r.MARR]\n            self._schedule_commit(mclk)\n        return value\n\n    def write(",
        "            self._pending_read = self.regs.value[r.MARR]\n            self._schedule_commit(mclk)\n        return value\n\n    def write(",
    ),
    (
        "status read does not clear the flags",
        "chip.py",
        "            value = self.status | (r.BSY if self.bsy else 0)\n            self.status &= ~r.IRQ_BITS\n            return value\n        if port == 1:",
        "            value = self.status | (r.BSY if self.bsy else 0)\n            return value\n        if port == 1:",
    ),
    (
        "writes to the mirrored half land in VRAM",
        "chip.py",
        "            if address < self.vram_words:  # [hw] writes to the mirrored half are ignored\n                self.vram[address] = word",
        "            self.vram[address & (self.vram_words - 1)] = word",
    ),
    (
        "64K words: the sprites read only the lower half",
        "chip.py",
        "        return sprites.scan(self.vram, self.vram_words, self.sat, line, mwr, searched=searched)",
        "        return sprites.scan(self.vram, VRAM_WORDS, self.sat, line, mwr, searched=searched)",
    ),
    (
        "64K words: reads of the upper half give 0",
        "chip.py",
        "            self.regs.read_buffer = self.vram[address] if address < self.vram_words else 0",
        "            self.regs.read_buffer = self.vram[address] if address < VRAM_WORDS else 0",
    ),
    (
        "64K words: the background reads only the lower half",
        "chip.py",
        "                self.vram,\n                self.vram_words,",
        "                self.vram,\n                VRAM_WORDS,",
    ),
    (
        "increment table wrong",
        "regs.py",
        "INCREMENTS = (1, 32, 64, 128)",
        "INCREMENTS = (1, 32, 64, 64)",
    ),
    (
        "CPU slots every dot in mode 0",
        "chip.py",
        "CPU_SLOTS = ((0, 2, 4, 6), (2,), (2,), ())",
        "CPU_SLOTS = ((0, 1, 2, 3, 4, 5, 6, 7), (2,), (2,), ())",
    ),
    (
        "BYR write does not reload the counter",
        "chip.py",
        "            self._byr_written = True  # either byte: the next line takes BYR + 1",
        "            pass",
    ),
    (
        "only BYR's high byte reloads the counter",
        "chip.py",
        "            self._byr_written = True  # either byte: the next line takes BYR + 1",
        "            self._byr_written = self._byr_written or msb",
    ),
    (
        "a BYR write shows without its + 1",
        "chip.py",
        "            self._bg_y_offset = ((byr if self._byr_written else self._bg_y_offset) + 1) & 0x1FF",
        "            self._bg_y_offset = (byr if self._byr_written else self._bg_y_offset + 1) & 0x1FF",
    ),
    (
        "a BYR write reloads every line after it",
        "chip.py",
        "        self._byr_written = False\n\n    def vblank_begins",
        "\n    def vblank_begins",
    ),
    (
        "the first display line takes BYR + 1",
        "chip.py",
        "            self._bg_y_offset = byr & 0x1FF",
        "            self._bg_y_offset = (byr + 1) & 0x1FF",
    ),
    # the line machine
    (
        "the scroll taken one dot late",
        "sequencer.py",
        "SCROLL_LATCH_DOTS = 34",
        "SCROLL_LATCH_DOTS = 33",
    ),
    (
        "the scroll's place in clocks, not dots",
        "sequencer.py",
        "start - SCROLL_LATCH_DOTS * divider",
        "start - SCROLL_LATCH_DOTS * 4",
    ),
    (
        "the scroll never taken before the line step",
        "sequencer.py",
        "latch_at = max(mclk, start",
        "latch_at = max(step_at, start",
    ),
    (
        "no scroll taken on a line whose display never starts",
        "sequencer.py",
        "        self.schedule(latch_at, ",
        "        if starts:\n            self.schedule(latch_at, ",
    ),
    (
        "the first display line not seen before the step",
        "sequencer.py",
        "self._latch(self.vphase == VPhase.VDS and self.lines_left <= 0)",
        "self._latch(False)",
    ),
    (
        "the first display line not seen after the step",
        "sequencer.py",
        "self._latch(self.vphase == VPhase.VDW and self.display_count == 0)",
        "self._latch(False)",
    ),
    (
        "a scroll taken past the next sync asks about the next line",
        "sequencer.py",
        "self._latch(self.vphase == VPhase.VDW and self.display_count == 0)",
        "self._latch(self.vphase == (VPhase.VDS if when < self.origin + chip.hsync_clocks else VPhase.VDW)"
        " and (self.lines_left <= 0 if when < self.origin + chip.hsync_clocks else self.display_count == 0))",
    ),
    (
        "the raster compare one dot late",
        "sequencer.py",
        "RASTER_COMPARE_DOTS = 15",
        "RASTER_COMPARE_DOTS = 14",
    ),
    (
        "the raster compare in clocks, not dots",
        "sequencer.py",
        "now + width - RASTER_COMPARE_DOTS * self.divider",
        "now + width - RASTER_COMPARE_DOTS * 4",
    ),
    (
        "the raster compare tied to the sync, not to HDS",
        "sequencer.py",
        "max(now, now + width -",
        "max(now, self.origin + self.chip.hsync_clocks + 96 + width -",
    ),
    (
        "the raster compare tied to a 256-dot width, not to HDW",
        "sequencer.py",
        "max(now, now + width -",
        "max(now, now + 256 * self.divider -",
    ),
    (
        "the raster compare as the sync falls",
        "sequencer.py",
        "        self._vsync_this_line = False\n        step_at",
        "        self._vsync_this_line = False\n        if self._compare_owed:\n            self._drop('raster')\n            self._compare()\n        step_at",
    ),
    (
        "no raster compare on a line whose display never starts",
        "sequencer.py",
        "        if self._compare_owed:  # the last",
        "        if False:  # the last",
    ),
    (
        "an overlong display compared twice",
        "sequencer.py",
        '            self._drop("raster")\n',
        "",
    ),
    (
        "CR's layer bits taken at the display start",
        "sequencer.py",
        "        self.active_start = now\n",
        "        self.active_start = now\n        self.cr_cache = self.chip.regs.cr\n",
    ),
    (
        "line step at the sync's fall",
        "sequencer.py",
        "        step_at = mclk + chip.hsync_clocks",
        "        step_at = mclk",
    ),
    (
        "display start one character late",
        "sequencer.py",
        "        start = now + (chip.regs.hds + 1) * CHARACTER_DOTS * self.divider",
        "        start = now + (chip.regs.hds + 2) * CHARACTER_DOTS * self.divider",
    ),
    (
        "display one character narrower",
        "sequencer.py",
        "        width = (chip.regs.hdw + 1) * CHARACTER_DOTS * self.divider",
        "        width = chip.regs.hdw * CHARACTER_DOTS * self.divider",
    ),
    (
        "VDS counts one line fewer",
        "sequencer.py",
        '            self.lines_left = regs.vds + 2  # [mfr: VPR "N-2"]',
        "            self.lines_left = regs.vds + 1",
    ),
    (
        "VDW counts one line more",
        "sequencer.py",
        '            self.lines_left = regs.vdw + 1  # [mfr: VDW "N-1"]',
        "            self.lines_left = regs.vdw + 2",
    ),
    (
        "raster counter not reset before the display",
        "sequencer.py",
        "            self.rcr_count = 0  # [mfr: RCR] 64 on the line before the display period",
        "            pass",
    ),
    (
        "raster compare off by one",
        "chip.py",
        "        if count == self.regs.rcr - 0x40 and self.regs.cr & r.CR_RASTER_IRQ:",
        "        if count == self.regs.rcr - 0x41 and self.regs.cr & r.CR_RASTER_IRQ:",
    ),
    (
        "raster compare ignores its enable",
        "chip.py",
        "        if count == self.regs.rcr - 0x40 and self.regs.cr & r.CR_RASTER_IRQ:",
        "        if count == self.regs.rcr - 0x40:",
    ),
    (
        "vblank ignores its enable",
        "chip.py",
        "        if self.regs.cr & r.CR_VBLANK_IRQ:\n            self.status |= r.VD",
        "        if True:\n            self.status |= r.VD",
    ),
    (
        "vblank_lead taken as clocks",
        "sequencer.py",
        "start - self.vblank_lead * divider",
        "start - self.vblank_lead",
    ),
    (
        "vblank_lead in clocks of the 5 MHz dot",
        "sequencer.py",
        "start - self.vblank_lead * divider",
        "start - self.vblank_lead * 4",
    ),
    (
        "the blanking flag one dot late",
        "chip.py",
        "vblank_lead: int = 24",
        "vblank_lead: int = 23",
    ),
    (
        "the blanking flag tied to the sync, not to HDS",
        "sequencer.py",
        "start - self.vblank_lead * divider",
        "step_at - 16 * divider",
    ),
    (
        "the blanking flag of a display that never starts lands lines later",
        "sequencer.py",
        "            when = max(mclk, start - self.vblank_lead * divider) if starts else step_at",
        "            when = max(mclk, start - self.vblank_lead * divider)",
    ),
    (
        "a cut display period has no vertical blanking",
        "sequencer.py",
        "            self._vblank_owed = True  # cut short",
        "            self._vblank_owed = False  # cut short",
    ),
    (
        "burst mode never taken",
        "sequencer.py",
        "            burst = not regs.cr & (r.CR_SPRITES | r.CR_BACKGROUND)",
        "            burst = False",
    ),
    (
        "line_clocks ignored in the display end",
        "sequencer.py",
        "        if start < self.origin + chip.line_clocks + chip.hsync_clocks:",
        "        if start < self.origin + 1365 + chip.hsync_clocks:",
    ),
    # the pictures
    (
        "row length ignores line_clocks",
        "chip.py",
        "        dots = self.line_clocks // seq.divider",
        "        dots = 1365 // seq.divider",
    ),
    (
        "background enable ignored",
        "chip.py",
        "        if cr & 0x80:\n            pixels = self._background.row(",
        "        if True:\n            pixels = self._background.row(",
    ),
    (
        "BAT palette nibble lost",
        "background.py",
        "            palette = (bat >> 8) & 0xF0",
        "            palette = 0",
    ),
    ("BXR fine scroll ignored", "background.py", "        skip = x_offset & 7", "        skip = 0"),
    (
        "tile planes 2 and 3 swapped",
        "background.py",
        "    p2, p3 = _BITS[w1 & 0xFF], _BITS[w1 >> 8]",
        "    p3, p2 = _BITS[w1 & 0xFF], _BITS[w1 >> 8]",
    ),
    (
        "sprite Y origin 63",
        "sprites.py",
        "        y = (w0 & 0x3FF) - 64",
        "        y = (w0 & 0x3FF) - 63",
    ),
    (
        "sprite X origin 33",
        "sprites.py",
        "        base_x = (w1 & 0x3FF) - 32",
        "        base_x = (w1 & 0x3FF) - 33",
    ),
    (
        "sprite priority ignored",
        "sprites.py",
        "                if not row[target] & 0x0F or value & 0x200:",
        "                if not row[target] & 0x0F:",
    ),
    (
        "sprites do not set SP8G",
        "sprites.py",
        "            buffer[column] = 0x100 | entry.palette | raw | (0x200 if entry.priority else 0)",
        "            buffer[column] = entry.palette | raw | (0x200 if entry.priority else 0)",
    ),
    (
        "last sprite in the table wins",
        "sprites.py",
        "    for entry in reversed(entries):",
        "    for entry in entries:",
    ),
    ("sprite limit 17", "sprites.py", "SPRITE_LIMIT = 16", "SPRITE_LIMIT = 17"),
    (
        "collision ignores its enable",
        "chip.py",
        "        if self.regs.cr & r.CR_COLLISION_IRQ:\n            self.status |= r.CR_FLAG",
        "        if True:\n            self.status |= r.CR_FLAG",
    ),
    # the DMAs
    (
        "VRAM DMA source ignores DCR",
        "dma.py",
        "            regs[r.SOUR] = (regs[r.SOUR] + (-1 if dcr & 0x04 else 1)) & 0xFFFF",
        "            regs[r.SOUR] = (regs[r.SOUR] + 1) & 0xFFFF",
    ),
    (
        "VRAM DMA one word short",
        "dma.py",
        "            if regs[r.LENR] == 0xFFFF:",
        "            if regs[r.LENR] == 0:",
    ),
    (
        "VRAM DMA done flag ignores DCR",
        "dma.py",
        "                if dcr & 0x02:\n                    chip.status |= r.DV",
        "                if True:\n                    chip.status |= r.DV",
    ),
    ("SAT DMA done one line early", "dma.py", "SAT_LINES = 3", "SAT_LINES = 2"),
    (
        "SAT DMA copies 255 words",
        "dma.py",
        "        for i in range(256):\n            address = (source + i) & 0xFFFF",
        "        for i in range(255):\n            address = (source + i) & 0xFFFF",
    ),
    # the PC-FX's additions
    (
        "word write is the MSB only",
        "chip.py",
        "        self.write(2, value & 0xFF, mclk)\n        self.write(3, (value >> 8) & 0xFF, mclk)",
        "        self.write(3, (value >> 8) & 0xFF, mclk)",
    ),
    (
        "word write selects with A0",
        "chip.py",
        "        if not port & 2:\n            self.write(0, value & 0xFF, mclk)",
        "        if not port & 1:\n            self.write(0, value & 0xFF, mclk)",
    ),
    (
        "word read of VRR does not advance MARR",
        "chip.py",
        "        if self.regs.select == r.VRW:\n            mclk = self._data_access(mclk)\n            self.regs.value[r.MARR] = (self.regs.value[r.MARR] + self.regs.increment) & 0xFFFF\n            self._pending_read = self.regs.value[r.MARR]\n            self._schedule_commit(mclk)\n        return value\n\n    def write16(",
        "        return value\n\n    def write16(",
    ),
    (
        "word read does not wait for a pending read",
        "chip.py",
        "        if self._pending_read is not None:\n            mclk = self._data_access(mclk)  # as `read`: the CPU waits for the word",
        "        if False:\n            mclk = self._data_access(mclk)",
    ),
    (
        "word status read keeps the flags",
        "chip.py",
        "            value = self.status | (r.BSY if self.bsy else 0)\n            self.status &= ~r.IRQ_BITS\n            return value\n        if self._pending_read",
        "            value = self.status | (r.BSY if self.bsy else 0)\n            return value\n        if self._pending_read",
    ),
    (
        "DISP one dot late",
        "chip.py",
        "            for x in range(max(first, 0), end - pad):",
        "            for x in range(max(first, 0) + 1, end - pad):",
    ),
    (
        "DISP set without raw_pixels",
        "chip.py",
        "        if self.raw_pixels:\n            # The DISP pin",
        "        if True:\n            # The DISP pin",
    ),
    # a CPU access: its latency and the stop in the sync
    (
        "access time: 5 dots of latency",
        "chip.py",
        "ACCESS_LATENCY_DOTS = 6",
        "ACCESS_LATENCY_DOTS = 5",
    ),
    (
        "access time: 7 dots of latency",
        "chip.py",
        "ACCESS_LATENCY_DOTS = 6",
        "ACCESS_LATENCY_DOTS = 7",
    ),
    (
        "access time: the latency counted at 5 MHz whatever the dot clock",
        "chip.py",
        "when = mclk + ACCESS_LATENCY_DOTS * seq.divider",
        "when = mclk + ACCESS_LATENCY_DOTS * 4",
    ),
    (
        "access time: no wait for the next dot",
        "chip.py",
        "        when += (seq.active_start - when) % seq.divider",
        "        when += 0 * (seq.active_start - when) % seq.divider",
    ),
    (
        "access time: the slot looked for before the latency",
        "chip.py",
        "        when = self.slot_time(when)\n",
        "        when = self.slot_time(mclk) + when - mclk\n",
    ),
    (
        "access time: no wait for a slot in the display",
        "chip.py",
        "        when = self.slot_time(when)\n",
        "        when = when\n",
    ),
    (
        "access time: the stop is 7 dots long",
        "chip.py",
        "SYNC_WINDOW_DOTS = 8",
        "SYNC_WINDOW_DOTS = 7",
    ),
    (
        "access time: the stop is 9 dots long",
        "chip.py",
        "SYNC_WINDOW_DOTS = 8",
        "SYNC_WINDOW_DOTS = 9",
    ),
    (
        "access time: the stop is 4 clocks early",
        "chip.py",
        "SYNC_REACHES_VDC_CLOCKS = 141",
        "SYNC_REACHES_VDC_CLOCKS = 137",
    ),
    (
        "access time: the stop ends one clock late",
        "chip.py",
        "return end if window <= when < end else when",
        "return end if window <= when <= end + 3 else when",
    ),
    (
        "access time: the stop holds nothing at its first clock",
        "chip.py",
        "return end if window <= when < end else when",
        "return end if window < when < end else when",
    ),
    (
        "access time: the VDC's own sync does not begin the stop",
        "chip.py",
        "        if window - self.line_clocks < own < window:",
        "        if False:",
    ),
    (
        "access time: the VDC's own sync one character early",
        "chip.py",
        "seq.active_end + (self.regs.hde + 1) * 8",
        "seq.active_end + self.regs.hde * 8",
    ),
    (
        "access time: the VCE's sync of the line before",
        "chip.py",
        "else seq.origin + self.line_clocks\n        window",
        "else seq.origin\n        window",
    ),
    (
        "access time: the sync still counted from the line before",
        "chip.py",
        "sync = seq.origin if seq.active_start < seq.origin else seq.origin",
        "sync = seq.origin",
    ),
    (
        "access time: an old display's sync still counts",
        "chip.py",
        "if window - self.line_clocks < own < window:",
        "if own < window:",
    ),
    # the sprite fetch: when the VRAM is taken
    (
        "sprite fetch: SM 1 takes 8 dots",
        "chip.py",
        "SPRITE_FETCH_DOTS = (4, 4, 8, 16)",
        "SPRITE_FETCH_DOTS = (4, 8, 8, 16)",
    ),
    (
        "sprite fetch: SM 2 takes 4 dots",
        "chip.py",
        "SPRITE_FETCH_DOTS = (4, 4, 8, 16)",
        "SPRITE_FETCH_DOTS = (4, 4, 4, 16)",
    ),
    (
        "sprite fetch: SM 3 takes 8 dots",
        "chip.py",
        "SPRITE_FETCH_DOTS = (4, 4, 8, 16)",
        "SPRITE_FETCH_DOTS = (4, 4, 8, 8)",
    ),
    (
        "sprite fetch: runs up to the display",
        "chip.py",
        "(self.regs.hds + 1 - 2) * 8 * seq.divider",
        "(self.regs.hds + 1) * 8 * seq.divider",
    ),
    (
        "sprite fetch: always sixteen patterns",
        "chip.py",
        "min(start + len(entries) * width, free)",
        "min(start + 16 * width, free)",
    ),
    (
        "sprite fetch: the sprite layer's bit not asked",
        "chip.py",
        "if line is None or not self.regs.cr & r.CR_SPRITES:",
        "if line is None:",
    ),
    (
        "sprite fetch: a word left over by the display stored at its end",
        "chip.py",
        "            mclk = seq.active_end\n",
        "            return seq.active_end\n",
    ),
    (
        "sprite fetch: the line shown, not the line to come",
        "sequencer.py",
        "            return self.display_count + 1, step",
        "            return self.display_count, step",
    ),
    (
        "sprite fetch: none before display line 0",
        "sequencer.py",
        "            return 0, step",
        "            return None, step",
    ),
    (
        "sprite fetch: one after the last display line",
        "sequencer.py",
        "if self.vphase == VPhase.VDW and self.lines_left > 0:",
        "if self.vphase == VPhase.VDW:",
    ),
    (
        "sprite fetch: burst mode fetches",
        "sequencer.py",
        "        if self.burst_mode:\n            return None, step",
        "        if False:\n            return None, step",
    ),
    (
        "sprite fetch: the line's step not noticed",
        "sequencer.py",
        "            if self.active_end <= step:",
        "            if False:",
    ),
    (
        "sprite fetch: the coming step taken a line early",
        "sequencer.py",
        "            step += self.chip.line_clocks  # the next line's",
        "            pass  # the next line's",
    ),
    (
        "sprite fetch: a step still to run counts as run",
        "sequencer.py",
        '        if not any(name == "step" for _, _, name in self._events):',
        "        if True:",
    ),
    (
        "sprite fetch: a step at the display's own end counts as still to run",
        "sequencer.py",
        "            if self.active_end <= step:",
        "            if self.active_end < step:",
    ),
    (
        "sprite fetch: the blanking before line 0 counts line 1's sprites",
        "sequencer.py",
        "            return 0, step",
        "            return 1, step",
    ),
    (
        "sprite fetch: the sprite layer's bit as the line took it",
        "chip.py",
        "if line is None or not self.regs.cr & r.CR_SPRITES:",
        "if line is None or not seq.cr_cache & r.CR_SPRITES:",
    ),
    (
        "sprite fetch: the access width as written, not as taken",
        "chip.py",
        "        width = SPRITE_FETCH_DOTS[(self._mwr_cache >> 2) & 3]",
        "        width = SPRITE_FETCH_DOTS[(self.regs.mwr >> 2) & 3]",
    ),
    (
        "sprite fetch: over after eight patterns' time",
        "chip.py",
        "if min(start + sprites.SPRITE_LIMIT * width, free) <= mclk:",
        "if min(start + 8 * width, free) <= mclk:",
    ),
    (
        "sprite fetch: all 64 entries searched on a narrow display",
        "chip.py",
        "        entries, _ = self._scan_sprites(line)\n",
        "        entries, _ = sprites.scan(\n            self.vram, self.vram_words, self.sat, line, self._mwr_cache\n        )\n",
    ),
    # the sprite fetch: which accesses are held
    (
        "VWR is not held",
        "chip.py",
        "HELD_REGISTERS = (r.MAWR, r.MARR, r.VRW)",
        "HELD_REGISTERS = (r.MAWR, r.MARR)",
    ),
    (
        "MAWR is not held",
        "chip.py",
        "HELD_REGISTERS = (r.MAWR, r.MARR, r.VRW)",
        "HELD_REGISTERS = (r.MARR, r.VRW)",
    ),
    (
        "MARR is not held",
        "chip.py",
        "HELD_REGISTERS = (r.MAWR, r.MARR, r.VRW)",
        "HELD_REGISTERS = (r.MAWR, r.VRW)",
    ),
    (
        "only the high byte is held",
        "chip.py",
        "        if register in HELD_REGISTERS:",
        "        if msb and register in HELD_REGISTERS:",
    ),
    (
        "every register is held",
        "chip.py",
        "        if register in HELD_REGISTERS:",
        "        if register in r.VALID_REGISTERS:",
    ),
    (
        "a word write is stored at the time it was asked for",
        "chip.py",
        "        if self.regs.select in HELD_REGISTERS:\n            mclk = self._data_access(mclk)",
        "        if self.regs.select in HELD_REGISTERS:\n            self._data_access(mclk)",
    ),
    (
        "the 16-bit port does not run the chip up to the write first",
        "chip.py",
        "        self.catch_up(mclk)\n        if self.regs.select in HELD_REGISTERS:",
        "        if self.regs.select in HELD_REGISTERS:",
    ),
    (
        "a data read waits for a pending write too",
        "chip.py",
        "        if self._pending_read is not None:\n            # The word the last",
        "        if self.bsy:\n            # The word the last",
    ),
]

EQUIVALENT: dict[str, str] = {}


def run_fault(index: int, fault: tuple[str, str, str, str], timeout: int):
    name, file, old, new = fault
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as work:
        work_path = Path(work)
        ignore = shutil.ignore_patterns("__pycache__")
        shutil.copytree(
            ROOT / "src", work_path / "src", ignore=ignore, copy_function=shutil.copyfile
        )
        shutil.copytree(
            ROOT / "tests", work_path / "tests", ignore=ignore, copy_function=shutil.copyfile
        )
        shutil.copy(ROOT / "pyproject.toml", work_path / "pyproject.toml")
        if file:
            target = work_path / PKG / file
            text = target.read_text()
            if text.count(old) != 1:
                return index, name, f"BAD FAULT: fragment found {text.count(old)} times"
            target.write_text(text.replace(old, new))
        command = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
        env = {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PATH": "/usr/bin:/bin",
            "PYPY_GC_NURSERY": "1M",
            "PYTHONPATH": str(work_path / "src"),  # the copy, ahead of the installed package
        }
        try:
            result = subprocess.run(
                command, cwd=work_path, capture_output=True, text=True, timeout=timeout, env=env
            )
        except subprocess.TimeoutExpired:
            return index, name, "caught (timeout)"
        if result.returncode == 0:
            return index, name, "MISSED"
        failed = [line for line in result.stdout.splitlines() if line.startswith("FAILED")]
        return (
            index,
            name,
            "caught: " + (failed[0][7:90] if failed else result.stdout[-80:].strip()),
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--only", type=int, action="append")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    chosen = [(i, f) for i, f in enumerate(FAULTS, 1) if not args.only or i in args.only]
    # The unfaulted copy must pass, or every "caught" below means nothing.
    _, _, baseline = run_fault(0, ("baseline", "", "", ""), args.timeout)
    print(f" 0. baseline (no fault): {baseline}")
    if baseline != "MISSED":
        return 2
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = sorted(pool.map(lambda item: run_fault(*item, args.timeout), chosen))
    caught = missed = equivalent = 0
    for index, name, verdict in results:
        if name in EQUIVALENT and verdict == "MISSED":
            verdict = f"equivalent: {EQUIVALENT[name]}"
            equivalent += 1
        elif verdict.startswith("caught"):
            caught += 1
        else:
            missed += 1
        print(f"{index:2d}. {name}: {verdict}")
    print(f"caught {caught}/{caught + missed}; equivalent (not counted) {equivalent}")
    return 0 if missed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
