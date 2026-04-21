"""Run each payload through the local probe harness (not hackmonty.com).

This is for sanity-checking payload syntax and catching obvious Monty parse
errors before we waste network trips. The local harness uses FAKE_ENV
(doesn't actually contain SECRET), so 'SECRET' hits here only mean the
payload is well-formed, not that the server is exploitable.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from probe import probe  # type: ignore[import-not-found]


def main():
    payloads = sorted((HERE / "payloads").glob("P*.py"))
    target = sys.argv[1] if len(sys.argv) > 1 else None
    if target:
        payloads = [p for p in payloads if target in p.name]
    for p in payloads:
        print(f"\n============ {p.name} ============")
        code = p.read_text()
        try:
            probe(code)
        except Exception as e:
            print(f"  [fatal] {type(e).__name__}: {e}")
            traceback.print_exc(limit=2)


if __name__ == "__main__":
    main()
