# SPDX-License-Identifier: MIT
"""The Hudson HuC6270 video display controller: a core of its own (instances, no module state).

Broken out of pcengine-python's `vdc/` package with its history on 2026-12-07, when a second
board (pcfx-python, two HuC6270s on the HuC6261) needed it; pinned by pcengine-python (and through
it the SuperGrafx and CD add-ons) and pcfx-python. What a board supplies is in the README.
"""

from huc6270_python.chip import DISP, HSYNC_CLOCKS, LINE_CLOCKS, VRAM_WORDS, Vdc
from huc6270_python.regs import VdcRegisters
from huc6270_python.sequencer import VPhase

__all__ = ["DISP", "HSYNC_CLOCKS", "LINE_CLOCKS", "VRAM_WORDS", "VPhase", "Vdc", "VdcRegisters"]
