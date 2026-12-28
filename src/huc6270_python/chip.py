# SPDX-License-Identifier: MIT
"""The HuC6270 VDC as the CPU sees it: the bus port, VRAM access, status, IRQ1.

Milestone 1 scope (pcengine-python's docs/handoff-brief.md, where this chip was first written):
timing, status/IRQ and the VRAM port with no tiles. Background and DMA are M2, sprites M3.

Instances, not module state: a SuperGrafx has two, a PC-FX two more.

Bus, 8-bit port mode (the `8/16` pin for 8-bit access; the PC Engine's $FF:0000-03FF, 4-byte
mirror) [hw: pcetech 5]:
    $0  write: register select (low 5 bits); read: status
    $1  unused, reads 0
    $2  data LSB     $3  data MSB

16-bit port mode (`port_width=16`, the PC-FX's wiring): see `read16` / `write16`.

What the board supplies (construction parameters; see README "What a board supplies"): the line
geometry of its sync generator, `line_clocks` and `hsync_clocks` (the PC Engine's VCE: 1365 and
237 master clocks; the PC-FX's HuC6261 has the same values, OBSERVED in MAME by pcfx-python), the
port width, and whether `pixel_row` carries the DISP pin (`raw_pixels`).

Provisional (U1, tier 5): the VDC's CPU access schedule in active display. Hudson's table and
MacDonald's give the mode-0 slot order (CPU, BAT, CPU, ?, CPU, CG0, CPU, CG1) but not the
phase against the line. A VRAM data access made during the display width is *accepted* at once
and *committed* at the next CPU slot of an 8-dot cycle counted from the display start; BSY
(status bit 6) is set until then; a second data access while one is pending holds the CPU
(RDY) until the first commits. Mednafen instead charges a statistical 1-cycle penalty (C4).

No access is done at once, in the display or out of it: it takes `ACCESS_LATENCY_DOTS`, and one that
falls in the first dots of the VDC's horizontal sync waits for their end (`Vdc.access_done`). TEST
ROM: Covell's photographs of VRAM block transfers on a PC Engine.

In the blanking before a display line the sprite pattern fetch takes the VRAM the same way
(`Vdc.sprite_fetch_end`). What carries it: DOC for the slots taken from the CPU, OBSERVED on Mesen2
for the wait and its start. Beetle PCE has no such wait; no console has been asked.
"""

from __future__ import annotations

import random
from array import array
from collections.abc import Callable

from huc6270_python import regs as r
from huc6270_python import sprites
from huc6270_python.background import Background
from huc6270_python.dma import DmaEngine
from huc6270_python.sequencer import Sequencer, VPhase

VRAM_WORDS = 0x8000  # [hw: pcetech 5] 64 KiB; the upper half of the 128 KiB space mirrors it
# The chip addresses 64K words (MA0-MA15); a board fits 32K (the PC Engine, the default) or the
# whole space (`vram_words=0x10000`: pcfx-python, OBSERVED from a disc's SAT at $FF00).
VRAM_SPACE = 0x10000

# The line geometry of the PC Engine's sync generator, the defaults of `line_clocks` and
# `hsync_clocks`. They are the board's values, not the chip's (the VCE drives /HSYN and /VSYN
# [doc: PCEdev wiki, VDC pinout]); the evidence is pcengine-python's machine.py: [emu: MAME
# huc6260.cpp (BSD-3-Clause, Wilbert Pol) "A full line lasts 1365 master cycles", "HSync is low
# for 237 and high for 1128 master cycles"; doc: PCEdev wiki "Timing"]. Emulator tier for the
# sync's width (U19 there). pcfx-python reads the same two values for the HuC6261 (OBSERVED: MAME).
LINE_CLOCKS = 1365
HSYNC_CLOCKS = 237

# DISP (pin 27 [doc: PC-FX_Info, HuC6270-Pinout.png]) in a raw pixel (`raw_pixels=True`): set on
# the dots of the display width of a display line. Bits 7-0 are VD7-VD0 and bit 8 SP8G, as in
# every row.
DISP = 0x200

# [hw: pcetech 5.1 register $09] CPU slots within the 8-dot cycle, by VRAM access mode
# (MWR D1-D0): mode 0 "CPU BAT CPU ??? CPU CG0 CPU CG1", modes 1 and 2 "BAT CPU CG0 CG1" over
# two dots each, mode 3 none for the CPU (four-dot accesses, BAT then CG).
CPU_SLOTS = ((0, 2, 4, 6), (2,), (2,), ())

# [mfr: MWR table (b)] dots of the horizontal blanking that one sprite pattern takes, by sprite
# access width (MWR D3-D2): four words of one dot; two of two dots (SM 1, half the planes); four of
# two dots; the same of four dots, over two character cycles.
SPRITE_FETCH_DOTS = (4, 4, 8, 16)

# The registers whose writes wait for a VRAM access still pending, either byte. OBSERVED on Mesen2,
# byte by byte (pcengine-python docs/sprite-fetch.md); Beetle PCE could not be asked there. TEST ROM
# for VWR's low byte: only its wait can make a block transfer to VRAM as long as Covell's
# photographs show it (pcengine-python docs/vram-access.md).
HELD_REGISTERS = (r.MAWR, r.MARR, r.VRW)

# From a CPU access to the word stored or in the read buffer, before any wait for a slot: 6 dots.
# FITTED to a TEST ROM: Covell's CPU test, "X-cycle" screen, six VRAM block transfers on a PC Engine
# at the 5 MHz dot clock, two photographs. 5 and 7 do not fit with a wait to the next dot. That it
# counts dots at 7 and 10 MHz: OBSERVED on Mesen2, near 5 to 6 (its docs/vram-access.md).
ACCESS_LATENCY_DOTS = 6
# No CPU access is done in the first 8 dots of the VDC's horizontal sync, on any line. TEST ROM
# (the same) for a stop of 6 to 10 dots once a line; its place OBSERVED on Mesen2 in eight line
# geometries, the photographs allowing it and a few others. What the chip does there: not known.
SYNC_WINDOW_DOTS = 8
# The VDC's sync begins (HDE + 1) characters after its display width ends, or when the VCE's sync
# reaches it: master clocks after `hsync` falls in this model. FITTED: Mesen2's place, on our scale.
SYNC_REACHES_VDC_CLOCKS = 141


class Vdc:
    def __init__(
        self,
        *,
        hold: Callable[[int], None] = lambda clocks: None,
        serve: Callable[[Vdc], int] | None = None,
        power_on: random.Random | None = None,
        vblank_lead: int = 24,
        dma_resumes: bool = True,
        line_clocks: int = LINE_CLOCKS,
        hsync_clocks: int = HSYNC_CLOCKS,
        port_width: int = 8,
        raw_pixels: bool = False,
        vram_words: int = VRAM_WORDS,
    ) -> None:
        if port_width not in (8, 16):
            raise ValueError(f"port_width is the 8/16 pin: 8 or 16, not {port_width}")
        # The board's sync generator: master clocks per line, and the width of the horizontal
        # sync at the start of each line (module constants: the PC Engine's values).
        self.line_clocks = line_clocks
        self.hsync_clocks = hsync_clocks
        # The 8/16 pin [doc: PC-FX_Info, HuC6270-Pinout.png, pin 22]: 8 = byte ports (`read`,
        # `write`, the PC Engine), 16 = word ports (`read16`, `write16`, the PC-FX).
        self.port_width = port_width
        # `pixel_row` with the DISP pin as bit 9 (the PC-FX's HuC6261 is given the pins); False
        # (the PC Engine) gives the nine bits VD0-VD7 + SP8G alone, as the VCE takes them.
        self.raw_pixels = raw_pixels
        # The VRAM fitted, in words: 32K (the PC Engine: the upper half of the space is a
        # mirror whose writes are ignored and whose reads give 0 here, U23) or the whole 64K.
        if vram_words not in (VRAM_WORDS, VRAM_SPACE):
            raise ValueError(f"vram_words is 0x8000 or 0x10000, not {vram_words:#x}")
        self.vram_words = vram_words
        self.regs = r.VdcRegisters()
        self._hold = hold
        # The board's wait (issue 0004): run the whole machine, line clock included, until this
        # chip's pending CPU access is served, and return that time. None (a VDC on its own, with
        # no sync to deliver) waits on the chip's own events.
        self._serve = serve
        # U7: zeros by default, random on request.
        if power_on is None:
            self.vram = array("H", bytes(vram_words * 2))
            self.sat = array("H", bytes(256 * 2))
        else:
            self.vram = array("H", (power_on.getrandbits(16) for _ in range(vram_words)))
            self.sat = array("H", (power_on.getrandbits(16) for _ in range(256)))
        self.status = 0
        self.now = 0  # master-clock time of the sequencer event being handled
        self.seq = Sequencer(self, vblank_lead)
        self.dma = DmaEngine(self, resume=dma_resumes)
        self._background = Background()
        # The background's scroll [mfr: BXR, BYR], taken once a line (`latch_scroll`).
        self._bg_x_offset = 0  # the offsets the line being drawn was taken with
        self._bg_y_offset = 0  # also the vertical scroll counter: it counts where it is taken
        self._byr_written = False  # since the scroll was last taken
        self._mwr_cache = 0  # MWR bits 6-0 as the last vertical blanking took them
        self._row: list[int] | None = None
        self._sprite_entries: list[sprites.Entry] = []
        # A pending CPU VRAM access: ("w", address, word) or ("r", address, 0)
        self._pending_write: tuple[int, int] | None = None
        self._pending_read: int | None = None
        self._commit_at = 0

    # -- outputs ------------------------------------------------------------------------------

    @property
    def irq1(self) -> bool:
        """The /IRQ pin: held until the status port is read."""
        return bool(self.status & r.IRQ_BITS)

    @property
    def bsy(self) -> bool:
        return self._pending_write is not None or self._pending_read is not None

    def next_event(self) -> int | None:
        times = [
            t
            for t in (self.seq.next_event(), self._commit_event(), self.dma.next_event())
            if t is not None
        ]
        return min(times) if times else None

    def _commit_event(self) -> int | None:
        return self._commit_at if self.bsy else None

    def catch_up(self, mclk: int) -> None:
        while True:
            seq_t = self.seq.next_event()
            dma_t = self.dma.next_event()
            commit_t = self._commit_at if self.bsy else None
            due = [t for t in (seq_t, dma_t, commit_t) if t is not None and t <= mclk]
            if not due:
                self.dma.advance(mclk)
                return
            t = min(due)
            if dma_t is not None and dma_t == t:
                self.dma.advance(t)
            elif commit_t is not None and commit_t == t and (seq_t is None or commit_t <= seq_t):
                self.commit_pending()
            else:
                self.dma.advance(t)
                self.seq.run_to(t)

    # -- the sync generator's calls (the VCE's line clock) -----------------------------------

    def hsync(self, mclk: int, divider: int) -> None:
        self.seq.hsync(mclk, divider)

    def vsync(self) -> None:
        """The VCE's vertical sync falls (after this line's `hsync`)."""
        self.seq.vsync()

    # -- events from the sequencer ------------------------------------------------------------

    def vblank_test(self) -> None:
        if self.regs.cr & r.CR_VBLANK_IRQ:
            self.status |= r.VD

    def raster_test(self, count: int) -> None:
        # [hw: pcetech 5.1] RCR is compared with the line counted from $40 at the first active
        # line; values outside $40-$146 never match.
        if count == self.regs.rcr - 0x40 and self.regs.cr & r.CR_RASTER_IRQ:
            self.status |= r.RR

    def line_begins(self) -> None:
        """The line step (the end of the horizontal sync)."""
        self._row = None  # the last line's row has been taken; this line's is drawn anew

    def display_period_starts(self) -> None:
        self.display_started()

    def latch_scroll(self, first_line: bool) -> None:
        """Once a line, before the display start (sequencer.py `SCROLL_LATCH_DOTS`): the offsets
        this line is drawn with. Across: BXR [mfr: "valid with the next scanning line"]. Down: BYR
        on the display's first line; BYR + 1 after a write to either of its bytes [mfr: "valid
        with the next scanning line (BYR+1)"]; else one more than the last line. The count and the
        taking are one event, so no write can fall between them and lose its + 1 (OBSERVED on two
        detectors: pcengine-python docs/raster-line.md). BXR has 10 bits and BYR 9 [mfr: register
        figures]."""
        byr = self.regs.value[r.BYR]
        self._bg_x_offset = self.regs.value[r.BXR] & 0x3FF
        if first_line:
            self._bg_y_offset = byr & 0x1FF
        else:
            self._bg_y_offset = ((byr if self._byr_written else self._bg_y_offset) + 1) & 0x1FF
        self._byr_written = False

    def vblank_begins(self) -> None:
        """The vertical blanking period begins: the VD flag, the MWR fields that change only now
        [mfr: MWR VM, SM, SCREEN "valid at the beginning of a vertical blanking period"; CM is
        taken at each line], and the sprite-table transfer [mfr: DVSSR note (b)]."""
        self.vblank_test()
        self._mwr_cache = self.regs.mwr & 0x7F
        self.display_ended()

    def fetch_sprites(self, line: int) -> None:
        """The sprites of display line `line`, fetched in the blanking before it [mfr: 2.4.1 (6),
        status OR]. The manual's table limits both steps by the horizontal registers:

        - SAT entries searched: all 64 when the display is 32 characters or wider (d = HDW + 1
          >= 32), else 2d + 1 with sprite access width 1 or 2 (SM 0, 1), 2d with SM 2, 3;
        - patterns fetched: 2(e - 2) with SM 0 or 1, e - 2 with SM 2, (e - 2) / 2 with SM 3, at
          most 16, where e = HDE + HSW + HDS + 3 is the blanking in characters.

        A sprite that is searched but not fetched sets OR (the manual's second case), as a 17th
        does (the first). Counted in 16-dot patterns (a 32-wide sprite is two), as `sprites.scan`
        counts them: a reading of "number of sprites", provisional."""
        regs = self.regs
        entries, overflow = self._scan_sprites(line)
        e = regs.hde + (regs.value[r.HSR] & 0x1F) + regs.hds + 3
        fetched = (2 * (e - 2), 2 * (e - 2), e - 2, (e - 2) // 2)[(self._mwr_cache >> 2) & 3]
        fetched = max(0, min(sprites.SPRITE_LIMIT, fetched))
        if len(entries) > fetched:
            entries = entries[:fetched]
            overflow = True
        self._sprite_entries = entries
        if overflow and regs.cr & r.CR_OVERFLOW_IRQ:
            self.status |= r.OR

    def _scan_sprites(self, line: int) -> tuple[list[sprites.Entry], bool]:
        """The patterns that `line` asks for, 16 at most, among the entries searched, and whether
        there were more: before the blanking's length cuts them (`fetch_sprites`)."""
        mwr = self._mwr_cache | (self.regs.mwr & 0x80)
        d = self.regs.hdw + 1
        searched = 64 if d >= 32 else (2 * d + 1 if (mwr >> 2) & 3 < 2 else 2 * d)
        return sprites.scan(self.vram, self.vram_words, self.sat, line, mwr, searched=searched)

    def collision_hit(self) -> None:
        if self.regs.cr & r.CR_COLLISION_IRQ:
            self.status |= r.CR_FLAG

    def display_started(self) -> None:
        self.dma.display_started(self.now)

    def display_ended(self) -> None:
        self.dma.display_ended(self.now)

    def burst_began(self) -> None:
        self.dma.advance(self.now)

    def render_line(self) -> None:
        """The 9-bit pixels of this line, drawn as the display width begins (M2: background only;
        the sprites are M3). [hw: pcetech 5.2, 6] Backdrop (background colour 0, $000) inside the
        width if either layer is on, overscan (sprite colour 0, $100) otherwise and outside.

        The row is the `line_clocks` master clocks from the end of the horizontal sync, one entry
        per dot. With `raw_pixels` the dots of the display width also carry DISP (bit 9)."""
        seq = self.seq
        dots = self.line_clocks // seq.divider
        row = [0x100] * dots
        self._row = row
        if not seq.display_line:
            return
        row_start = seq.origin + self.hsync_clocks
        first = (seq.active_start - row_start) // seq.divider
        width = (seq.active_end - seq.active_start) // seq.divider
        cr = seq.cr_cache
        if cr & 0x80:
            pixels = self._background.row(
                self.vram,
                self.vram_words,
                self._mwr_cache | (self.regs.mwr & 0x80),  # [mfr: MWR CM "with the next line"]
                self._bg_x_offset,
                self._bg_y_offset,
                width,
            )
        else:
            # sprites only, or neither layer inside a non-burst display period: the backdrop.
            # [emu: Mednafen, Mesen2 and Beetle all show colour 0 of the background palette when
            # both layers are off (Space Harrier's last 12 lines); pcetech 5.2 says overscan: C30]
            pixels = [0x000] * width
        # first <= dots: a display start past the row's end is never scheduled (the next line
        # step restarts the horizontal periods first: sequencer.py). first < 0: the display
        # started before the row (a small HDS puts it inside the sync); its columns before the
        # row are drawn into a pad and dropped, so the sprite engine still sees every display
        # column (collision included) and the row keeps its length. [choice: the row is what the
        # VCE shows; HYPOTHESIS that the early columns are fetched and lost, not delayed]
        pad = -first if first < 0 else 0
        work = [0x100] * pad + row if pad else row
        start = first + pad
        end = min(start + width, dots + pad)
        work[start:end] = pixels[: end - start]
        hit = None
        if cr & 0x40 and self._sprite_entries:
            hit = sprites.draw(self._sprite_entries, end - start, work, start)
        if pad:
            row[:] = work[pad:]
        if self.raw_pixels:
            # The DISP pin over the display columns the row holds (the pad's are before it).
            # [HYPOTHESIS: DISP is high exactly over the display width, read from the pin's name
            # in PC-FX_Info's pinout; no timing diagram of it is known]
            for x in range(max(first, 0), end - pad):
                row[x] |= DISP
        if hit is not None and self.regs.cr & r.CR_COLLISION_IRQ:
            # U3/U26, a choice: the flag rises when the beam reaches the pixel (the emulators
            # observed differ: some raise it as the line is drawn)
            when = row_start + (first + hit) * seq.divider
            seq.schedule(max(when, self.now), "collision")

    def commit_pending(self) -> None:
        if self._pending_write is not None:
            address, word = self._pending_write
            if address < self.vram_words:  # [hw] writes to the mirrored half are ignored
                self.vram[address] = word
            self._pending_write = None
        if self._pending_read is not None:
            address = self._pending_read
            # Mirrored reads "sometimes return corrupted data" [hw]; U23: this model reads 0.
            self.regs.read_buffer = self.vram[address] if address < self.vram_words else 0
            self._pending_read = None

    # -- the CPU's port -----------------------------------------------------------------------

    def read(self, offset: int, mclk: int) -> int:
        self.catch_up(mclk)
        port = offset & 3
        if port == 0:
            value = self.status | (r.BSY if self.bsy else 0)
            self.status &= ~r.IRQ_BITS
            return value
        if port == 1:
            return 0
        msb = port == 3
        if self._pending_read is not None:
            # The word the last MARR write or VRR read asked for is not in the buffer yet (it
            # waits for a CPU slot or a DMA): the CPU waits for it rather than reading the old
            # word [mfr: the read sequence MARR, then VRR]; the model's slot wait made the case
            # possible (observed: Mednafen and Mesen2 wait too; D&D Order of the Griffon needs it).
            mclk = self._data_access(mclk)
        value = (self.regs.read_buffer >> 8) if msb else (self.regs.read_buffer & 0xFF)
        if msb and self.regs.select == r.VRW:
            # [hw: pcetech 5.1 $02] after the MSB read MARR advances and the next word is read
            mclk = self._data_access(mclk)
            self.regs.value[r.MARR] = (self.regs.value[r.MARR] + self.regs.increment) & 0xFFFF
            self._pending_read = self.regs.value[r.MARR]
            self._schedule_commit(mclk)
        return value

    def write(self, offset: int, value: int, mclk: int) -> None:
        """[hw: pcetech 5.1; mfr: Hudson HuC6270 manual, registers AR, VWR, MARR, BYR, LENR,
        DVSSR] Port 0 selects the register; ports 2/3 write its low/high byte. VWR's low byte goes
        to the write latch only; its high byte writes latch and byte to VRAM at MAWR, which then
        advances by CR's increment. MARR's high byte starts the read into the buffer. LENR's
        high byte starts the VRAM -> VRAM transfer, DVSSR's arms the sprite-table transfer.
        Registers outside the valid set ignore writes."""
        self.catch_up(mclk)
        port = offset & 3
        regs = self.regs
        if port == 0:
            regs.select = value & 0x1F
            return
        if port == 1:
            return
        msb = port == 3
        register = regs.select
        if register in HELD_REGISTERS:
            # while an access is pending, either byte holds the CPU until it commits
            mclk = self._data_access(mclk)
        if register == r.VRW:
            if not msb:
                regs.write_latch = value
                return
            address = regs.value[r.MAWR]
            self._pending_write = (address, (value << 8) | regs.write_latch)
            regs.value[r.MAWR] = (address + regs.increment) & 0xFFFF
            self._schedule_commit(mclk)
            return
        if register not in r.VALID_REGISTERS:
            return
        regs.set_byte(register, value, msb)
        if register == r.BYR:
            self._byr_written = True  # either byte: the next line takes BYR + 1
        elif msb and register == r.MARR:
            self._pending_read = regs.value[r.MARR]
            self._schedule_commit(mclk)
        elif msb and register == r.LENR:
            self.dma.start(mclk)
        elif msb and register == r.SATB:
            self.dma.arm_satb()

    # -- the 16-bit port (the 8/16 pin for 16-bit access: the PC-FX) ---------------------------

    def read16(self, port: int, mclk: int) -> int:
        """A 16-bit access, `port_width=16`. Two ports, by the chip's A1 (`port & 2`): 0 the status,
        2 the data word. [doc: PC-FX_Info's HuC6270 pinout: D0-D15, A0-A1, 8/16; T15 "HuC6270":
        status read at 400h, data (R/W) at 404h, every register "(Half)"; T15: VRR "reads the
        data from the address in 0x01 then increases it"]

        U21 (HYPOTHESIS, pcfx-python decision 8): a word access acts as the byte pair LSB then
        MSB at the same time, so a VRR read takes the whole buffer and then (as the MSB read
        does) advances MARR and asks for the next word; A0 is not decoded; the status reads
        in bits 7-0 with bits 15-8 zero."""
        if self.port_width != 16:
            raise RuntimeError("read16 needs port_width=16 (the 8/16 pin wired for words)")
        self.catch_up(mclk)
        if not port & 2:
            value = self.status | (r.BSY if self.bsy else 0)
            self.status &= ~r.IRQ_BITS
            return value
        if self._pending_read is not None:
            mclk = self._data_access(mclk)  # as `read`: the CPU waits for the word
        value = self.regs.read_buffer
        if self.regs.select == r.VRW:
            mclk = self._data_access(mclk)
            self.regs.value[r.MARR] = (self.regs.value[r.MARR] + self.regs.increment) & 0xFFFF
            self._pending_read = self.regs.value[r.MARR]
            self._schedule_commit(mclk)
        return value

    def write16(self, port: int, value: int, mclk: int) -> None:
        """A 16-bit access, `port_width=16`: port 0 (A1 low) selects the register, port 2 writes the
        whole register. [doc: T15 "HuC6270": register select (W) at 400h, data at 404h; "0x12 ...
        Setting this starts the DMA transfer"; VWR "writes the data to the address in 0x00 then
        increases it"] U21 (HYPOTHESIS, pcfx-python decision 8): the word acts as the byte pair LSB
        then MSB at the same time; if the LSB waits, the MSB comes when it is let go."""
        if self.port_width != 16:
            raise RuntimeError("write16 needs port_width=16 (the 8/16 pin wired for words)")
        if not port & 2:
            self.write(0, value & 0xFF, mclk)
            return
        self.catch_up(mclk)
        if self.regs.select in HELD_REGISTERS:
            mclk = self._data_access(mclk)
        self.write(2, value & 0xFF, mclk)
        self.write(3, (value >> 8) & 0xFF, mclk)

    # -- VRAM access timing -------------------------------------------------------------------

    def _data_access(self, mclk: int) -> int:
        """A second data-port access while one is pending holds the CPU until it commits; the
        time at which the new access is accepted is returned.

        The hold is the /BUSY pin on the CPU's RDY [wiki: VDC pinout]: only the CPU stops. The
        VDC's syncs come from the VCE, so the display keeps its lines while the CPU waits, and a
        VRAM -> VRAM transfer the CPU waits on meets the display start like any other: paused
        (C7, the default) or cancelled (`dma_resumes=False`, which serves the access there).
        Issue 0004: the wait used to run this chip alone to the transfer's end, lines ahead of
        the board's line clock, so the display never started during it."""
        if not self.bsy:
            return mclk
        if self._serve is not None:
            served = self._serve(self)
            if served > mclk:
                self._hold(served - mclk)
            return max(served, mclk)
        return self._wait_alone(mclk)

    def _wait_alone(self, mclk: int) -> int:
        """`_data_access` for a VDC with no board: no line clock reaches it during the wait."""
        now = mclk
        while self.bsy and self.dma.busy:  # the pending access is stuck behind a transfer
            due = self.dma.next_event()
            if due is None:  # paused behind a display no sync will ever end
                end = self.dma.finish_without_display(now)
                if end > now:
                    self._hold(end - now)
                    now = end
                break
            if due > now:
                self._hold(due - now)
            self.catch_up(due)
            now = max(now, due)
        if self.bsy:
            wait = self._commit_at - now
            if wait > 0:
                self._hold(wait)
                now = self._commit_at
            self.commit_pending()
        return now

    def _schedule_commit(self, mclk: int) -> None:
        if self.dma.busy:  # waits for the transfer; its end commits (BSY meanwhile)
            self._commit_at = 1 << 62
            return
        self._commit_at = self.access_done(mclk)

    def access_done(self, mclk: int) -> int:
        """When the access made at `mclk` is done: `ACCESS_LATENCY_DOTS` later at the next dot, then
        at the CPU's next slot (`slot_time`), and not in the first `SYNC_WINDOW_DOTS` of the
        horizontal sync."""
        seq = self.seq
        when = mclk + ACCESS_LATENCY_DOTS * seq.divider
        when += (seq.active_start - when) % seq.divider  # the dots count from the display's start
        when = self.slot_time(when)
        # the VCE's sync after the display last shown: this line's own until its display starts
        sync = seq.origin if seq.active_start < seq.origin else seq.origin + self.line_clocks
        window = sync + SYNC_REACHES_VDC_CLOCKS
        own = seq.active_end + (self.regs.hde + 1) * 8 * seq.divider
        if window - self.line_clocks < own < window:  # not an old one, of a line that had a display
            window = own
        end = window + SYNC_WINDOW_DOTS * seq.divider
        return end if window <= when < end else when

    def slot_time(self, mclk: int) -> int:
        """Earliest time at or after `mclk` that the CPU owns a VRAM slot (U1, provisional): in the
        display width one of the slots MWR's VM leaves it, in the blanking after it any time that
        the next line's sprite fetch does not take."""
        seq = self.seq
        if seq.active_display and seq.active_start <= mclk < seq.active_end:
            div = seq.divider
            dot = -(-(mclk - seq.active_start) // div)  # first dot boundary at or after mclk
            slots = CPU_SLOTS[self.regs.mwr & 3]
            when = seq.active_start + dot * div
            while slots and when < seq.active_end:
                if dot % 8 in slots:
                    return when
                dot += 1
                when = seq.active_start + dot * div
            mclk = seq.active_end
        if mclk < seq.active_end:
            return mclk
        return max(mclk, self.sprite_fetch_end(mclk))

    def sprite_fetch_end(self, mclk: int) -> int:
        """When the VRAM is the CPU's again in the blanking that `mclk` (at or after the last
        display width's end) lies in: the end of the sprite pattern fetch for the line to come, or
        that display width's end if there is none.

        - The fetch takes every dot, `SPRITE_FETCH_DOTS` a pattern [mfr: MWR table (b), sprite
          access width: a character cycle in the horizontal blanking is all SP0-SP3, no CPU].
        - It leaves the last two characters before the display alone [mfr: 2.4.1 (6), e - 2], and
          runs up to them if the line asks for more than fits (OBSERVED on Mesen2, SM 2 and 3).
        - It begins where the display width ends, and the CPU waits for it: OBSERVED on Mesen2
          alone (pcengine-python docs/sprite-fetch.md, a probe card). **Beetle PCE shows no wait
          that goes with the sprites**: the two detectors disagree, and no console has judged it.
        - SB is read as the access comes (HYPOTHESIS: where the chip takes it is not known)."""
        seq = self.seq
        start = seq.active_end
        line, step = seq.line_to_come()
        if line is None or not self.regs.cr & r.CR_SPRITES:
            return start
        width = SPRITE_FETCH_DOTS[(self._mwr_cache >> 2) & 3] * seq.divider
        free = step + (self.regs.hds + 1 - 2) * 8 * seq.divider
        if min(start + sprites.SPRITE_LIMIT * width, free) <= mclk:
            return start  # past the longest fetch: no need to count
        entries, _ = self._scan_sprites(line)
        return max(start, min(start + len(entries) * width, free))

    # -- display ------------------------------------------------------------------------------

    @property
    def vphase(self) -> VPhase:
        return self.seq.vphase

    def pixel_row(self, dots: int) -> list[int]:
        """The 9-bit VDC output for the line that just ran (drawn by `render_line`)."""
        row = self._row
        if row is None or len(row) != dots:
            return [0x100] * dots
        return row
