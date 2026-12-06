"""Summarize total ticks spreadsheets (PrintOracle.java's ticks mode, as TotalTicksPanel
saves them) with summarize_xlsx.py's ``--styles`` snapshot: the frozen panes in the hash,
column A's fitted width on its own (``fitted``). Kinds without ticks have no file.

    python -I tools/oracle/summarize_ticks_xlsx.py dir > sheets.jsonl

reads every <case>.<KIND>.xlsx in dir.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from summarize_xlsx import summary


def main() -> None:
    for path in sorted(Path(sys.argv[1]).glob("*.xlsx")):
        print(json.dumps(summary(path.stem, path.read_bytes(), styles=True)))


if __name__ == "__main__":
    main()
