"""P05: Type-checker payload surface.

When type_check=True and type_check_stubs is provided, the server prepends
  from {stub_stem} import *
before feeding the combined text to `ty_python_semantic::types::check_types`.

We have no obvious code-exec vector in ty, but the server DOES accept
`type_check_stubs: str | None`. Try to produce a type error that leaks
data via the error message (paths, line numbers, quoted source fragments).

NOTE: This payload file is itself innocent Python; the juice is in the
stubs we pass alongside. See submit.py --stubs.
"""

# A trivially incorrect type — the stubs define `x: int`, we assign a str.
# If ty quotes file contents in its diagnostic, the diagnostic may echo
# substrings that hint at internal file structure.
x = "not an int"

# Deep nested generic to try to overflow ty's recursion checks.
from typing import TypeVar, Generic
T = TypeVar("T")

class Nested(Generic[T]): ...

# A type annotation that can't be expressed:
y: "Nested[Nested[Nested[Nested[Nested[Nested[int]]]]]]" = None

# Forbidden expressions inside annotations
z: "1/0"  # type-time eval of the string? ty won't actually run it.
