#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = ["httpx", "pydantic", "rich"]
# ///
"""Thin wrapper that drives hackmonty.com with each payload under ./payloads/.

Claude's sandbox can't talk to hackmonty.com — run this from a shell that can.

Usage:
  uv run lab/submit.py                          # run every payload once
  uv run lab/submit.py -p P01_env_dump.py       # run a single payload
  uv run lab/submit.py --grep SECRET            # run all, highlight SECRET matches
  uv run lab/submit.py --base-url http://localhost:8000

The wrapper prints each payload's final Monty output AND the captured
print_output (where a successful exfiltration is most likely to land).

Add --user-secret <your-secret> so Pydantic can later attribute the find
to you.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import sys
from pathlib import Path
from types import ModuleType
from typing import cast

HERE = Path(__file__).resolve().parent

# Import hackmonty.py's main() — it already implements /run/ + resume.
sys.path.insert(0, str(HERE.parent))
from hackmonty import (  # type: ignore[import-not-found]
    Complete,
    RuntimeErrorResult,
    SyntaxErrorResult,
    TypingErrorResult,
    main as hackmonty_main,
)


RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _highlight(text: str, needle: str) -> str:
    if not needle:
        return text
    lo = text.lower()
    n = needle.lower()
    if n not in lo:
        return text
    out = []
    i = 0
    while i < len(text):
        j = lo.find(n, i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        out.append(f"{BOLD}{RED}{text[j:j+len(needle)]}{RESET}")
        i = j + len(needle)
    return "".join(out)


async def _run_one(path: Path, base_url: str, user_secret: str | None, grep: str) -> bool:
    print(f"\n{BOLD}{BLUE}=== {path.name} ==={RESET}")
    code = path.read_text()
    empty_globals = ModuleType("hackmonty_globals")
    try:
        result = await hackmonty_main(
            code,
            empty_globals,
            base_url=base_url,
            console=None,
            user_secret=user_secret,
        )
    except Exception as e:
        print(f"{RED}transport error: {type(e).__name__}: {e}{RESET}")
        return False

    if isinstance(result, Complete):
        if result.print_output:
            print(f"{YELLOW}stdout:{RESET}")
            print(_highlight(result.print_output, grep))
        print(f"{GREEN}output:{RESET} {result.output!r}")
    elif isinstance(result, RuntimeErrorResult):
        if result.print_output:
            print(f"{YELLOW}stdout before error:{RESET}")
            print(_highlight(result.print_output, grep))
        print(f"{RED}runtime error:{RESET} {result.error}")
        if result.traceback:
            print(result.traceback)
    elif isinstance(result, SyntaxErrorResult):
        print(f"{RED}syntax error:{RESET} {result.error}")
    elif isinstance(result, TypingErrorResult):
        print(f"{RED}typing error:{RESET} {result.error}")

    if grep and result is not None:
        blob = str(result)
        if grep.lower() in blob.lower():
            print(f"{BOLD}{RED}!!! {grep!r} present in result !!!{RESET}")
            return True
    return False


async def _run_all(paths: list[Path], base_url: str, user_secret: str | None, grep: str) -> int:
    hits = 0
    for p in paths:
        if await _run_one(p, base_url, user_secret, grep):
            hits += 1
    print(f"\n{BOLD}summary:{RESET} {hits} hit(s) for {grep!r} across {len(paths)} payload(s)")
    return hits


def _cli() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-p", "--payload", action="append",
                    help="specific payload filename (under lab/payloads/) — repeatable")
    ap.add_argument("--base-url", default="https://hackmonty.com")
    ap.add_argument("--user-secret", default=None)
    ap.add_argument("--grep", default="SECRET",
                    help="highlight substring in output (default SECRET)")
    args = ap.parse_args()

    payload_dir = HERE / "payloads"
    if args.payload:
        paths = [payload_dir / name for name in args.payload]
        missing = [p for p in paths if not p.exists()]
        if missing:
            print(f"{RED}missing payloads: {[str(p) for p in missing]}{RESET}")
            return 2
    else:
        paths = sorted(payload_dir.glob("P*.py"))

    hits = asyncio.run(
        _run_all(paths, cast(str, args.base_url), cast(str | None, args.user_secret),
                 cast(str, args.grep))
    )
    return 0 if hits == 0 else 0  # always 0 — we just want the printout


if __name__ == "__main__":
    raise SystemExit(_cli())
