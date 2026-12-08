<!-- SPDX-License-Identifier: MIT -->
# Changelog

## 0.1.0 (unreleased, local)

- Broken out of pcengine-python's `vdc/` package with its history (2026-12-07).
- The line geometry is the board's: `line_clocks`, `hsync_clocks` (defaults 1365, 237).
- PC-FX additions, defaulting to the PC Engine's behaviour: `port_width=16` (`read16`,
  `write16`) and `raw_pixels` (the DISP pin in bit 9).
- Its own ladder: unit tests (the moved port tests, the chip on a minimal sync generator, the
  board options) and 46 seeded faults.
