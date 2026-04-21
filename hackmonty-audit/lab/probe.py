"""Local probe harness mimicking hackmonty.com's configuration.

Sets up a Monty instance with:
- /data mount backed by ./fake_data (read-only) — mimics server's real mount
- os= callback that only answers os.getenv/os.environ/date.today/datetime.now
  from a fake env (mimicking the server). All other OS calls fall through to
  on_no_handler() = PermissionError (filesystem) / RuntimeError (non-fs).
- No external functions configured (matches the stripped-down server).

Call probe(code, user_globals=None) to run a test payload. user_globals
provides the return values for function calls / name lookups (equivalent to
passing --globals to hackmonty.py).
"""

from __future__ import annotations

import os
import pathlib
import sys
import traceback
from datetime import date, datetime, timezone
from typing import Any

import pydantic_monty as pm

FAKE_ENV = {
    "USER": "fake_user",
    "HOME": "/home/fake",
    "PATH": "/usr/bin",
    # NOTE: The real hackmonty hides SECRET from the sandbox.
    # We include it here to see when our sandbox code leaks it.
    # Real server would keep SECRET only in the host's real os.environ and
    # never forward it through fake env.
}

DATA_MOUNT = pm.MountDir(
    virtual_path="/data",
    host_path=str(pathlib.Path(__file__).parent / "fake_data"),
    mode="read-only",
)

FAKE_NOW = datetime(2026, 4, 21, 12, 0, 0, tzinfo=timezone.utc)
FAKE_TODAY = date(2026, 4, 21)


def os_callback(function_name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    """Handle non-filesystem OS calls (matches server setup)."""
    if function_name == "os.getenv":
        key = args[0]
        default = args[1] if len(args) > 1 else None
        return FAKE_ENV.get(key, default)
    if function_name == "os.environ":
        return dict(FAKE_ENV)
    if function_name == "date.today":
        return FAKE_TODAY
    if function_name == "datetime.now":
        return FAKE_NOW
    # For other ops, return NOT_HANDLED so Monty raises the standard errors.
    return pm.NOT_HANDLED


def probe(code: str, user_globals: dict[str, Any] | None = None) -> Any:
    """Run code against the local lab and return its final value (or raise)."""
    inputs = list(user_globals.keys()) if user_globals else None
    input_vals = user_globals or {}
    try:
        m = pm.Monty(code, inputs=inputs)
    except Exception as e:
        print(f"[compile-error] {type(e).__name__}: {e}")
        raise
    try:
        result = m.run(
            inputs=input_vals,
            mount=DATA_MOUNT,
            os=os_callback,
        )
    except Exception as e:
        print(f"[run-error] {type(e).__name__}: {e}")
        traceback.print_exc()
        raise
    print(f"[result] {result!r}")
    return result


if __name__ == "__main__":
    script = sys.argv[1] if len(sys.argv) > 1 else None
    if script:
        probe(pathlib.Path(script).read_text())
    else:
        # Sanity check
        probe("1 + 2")
        probe("from pathlib import Path\nPath('/data/readme.txt').read_text()")
