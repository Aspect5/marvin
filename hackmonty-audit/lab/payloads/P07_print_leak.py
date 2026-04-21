"""P07: Provoke tracebacks/errors that might embed environment values.

Rust's Display/Debug for internal structures sometimes leaks environment
fields if the error was built from `format!("{:?}", env)`. We try to force
odd error paths.
"""

import os
from pathlib import Path


def show(label, fn):
    try:
        v = fn()
    except Exception as e:
        print(f"  {label}: err {type(e).__name__}: {e}")
    else:
        print(f"  {label}: {v!r}")


# Mass type errors
show("Path(None)", lambda: Path(None).exists())
show("Path(42).read_text()", lambda: Path(42).read_text())
show("Path(b'/data/readme.txt').read_text()",
     lambda: Path(b"/data/readme.txt").read_text())
show("Path().read_text()", lambda: Path().read_text())
show("Path('').read_text()", lambda: Path("").read_text())
show("Path('x' * 5000).read_text()", lambda: Path("x" * 5000).read_text())

# Trigger integer-arg misuse in os handlers
show("os.getenv(123)", lambda: os.getenv(123))
show("os.getenv()", lambda: os.getenv())
show("os.getenv('SECRET', 1, 2, 3)",
     lambda: os.getenv("SECRET", 1, 2, 3))

# Dive into stat result — all fields printable as dataclass
show("stat readme", lambda: Path("/data/readme.txt").stat())
show("stat of self", lambda: Path("/").stat())

# The rename OsFunction is one of the few multi-path calls — error messages
# might include both source and target host paths.
show("rename same->/app",
     lambda: Path("/data/readme.txt").rename("/app/secret.txt"))
show("rename /data/x->/data/y",
     lambda: Path("/data/evil_x").rename("/data/evil_y"))
