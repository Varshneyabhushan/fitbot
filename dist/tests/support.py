"""Shared test setup: puts dist/lib on the path."""

from __future__ import annotations

import sys
from pathlib import Path

DIST = Path(__file__).resolve().parents[1]
LIB = DIST / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))
