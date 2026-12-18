"""Make the shared package importable by in-process tests, whatever order pytest collects them in.

Several tests import `additional_asset` directly (test_aa_tag_number_check, test_recapture_strict, ...). Some
used to add packages/ to sys.path themselves and others relied on that having happened first, so the plain
`python -m pytest` run stopped at collection. Subprocess-based tests (run_in / run) set PYTHONPATH themselves
and are unaffected.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PACKAGES = str(Path(__file__).resolve().parent.parent / "packages")
if _PACKAGES not in sys.path:
    sys.path.insert(0, _PACKAGES)
