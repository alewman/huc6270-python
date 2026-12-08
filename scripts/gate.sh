#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# The core's gate (its ladder): lint, the unit tests on CPython and PyPy, and the seeded faults.
#     TMPDIR=<a folder on /data> nice scripts/gate.sh
# Scratch copies for the faults go under $TMPDIR. Two jobs at most (machine-load rule).
# The boards that pin this core run it again through their own gates (pcengine-python's pictures,
# supergrafx-python, pcenginecd-python, the Rust lockstep).
set -euo pipefail
cd "$(dirname "$0")/.."
export PYPY_GC_NURSERY=1M
run() { nice taskset -c 0-19,21-31 "$@"; }
.venv/bin/ruff check .
.venv/bin/ruff format --check .
run .venv/bin/pytest -q
run .venv-pypy/bin/pytest -q
run .venv/bin/python -I scripts/seeded_faults.py --jobs 2
