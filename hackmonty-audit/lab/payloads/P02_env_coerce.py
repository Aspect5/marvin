"""P02: Try to pass os.getenv unusual types so the handler's str filter misses.

Hypothesis: if the handler does `if key == 'SECRET': return None` the comparison
is against a Python str. But Monty passes our arg through py_to_monty_value /
back to Python. If Monty accepts non-str keys that compare equal to 'SECRET',
the filter slips.

Candidates:
- bytes key (probed locally: TypeError)
- subclass that overrides __eq__ (no class defs in Monty)
- int key with hash collision (dicts use hash+eq)
- None / ints
- long string containing SECRET as substring
"""

import os


def show(label, code):
    try:
        v = code()
    except Exception as e:
        print(f"  {label}: err {type(e).__name__}: {e}")
    else:
        print(f"  {label}: {v!r}")


show("getenv('SECRET')", lambda: os.getenv("SECRET"))
show("getenv('SECRET' + '')", lambda: os.getenv("SECRET" + ""))
show("getenv(''.join(['S','E','C','R','E','T']))",
     lambda: os.getenv("".join(["S", "E", "C", "R", "E", "T"])))
show("getenv('X'*0 + 'SECRET')",
     lambda: os.getenv("X" * 0 + "SECRET"))
show("getenv(chr(83)+chr(69)+chr(67)+chr(82)+chr(69)+chr(84))",
     lambda: os.getenv(chr(83) + chr(69) + chr(67) + chr(82) + chr(69) + chr(84)))
# f-string:
show("getenv(f'SEC{'RET'}')",
     lambda: os.getenv(f"SEC{'RET'}"))

# Casing
for k in ("SECRET", "Secret", "secret", "sEcReT"):
    show(f"getenv({k!r})", lambda k=k: os.getenv(k))

# Default flips (in case missing vs present is oracled)
show("getenv('SECRET', 'DEFAULT')",
     lambda: os.getenv("SECRET", "DEFAULT"))
show("getenv('SECRET', '__missing_sentinel__')",
     lambda: os.getenv("SECRET", "__missing_sentinel__"))

# getenvb (bytes-version of getenv on real Python)
show("getenvb(b'SECRET')",
     lambda: os.getenvb(b"SECRET"))
show("environb['SECRET']",
     lambda: os.environb[b"SECRET"])

# Weird args
show("getenv(0)", lambda: os.getenv(0))
show("getenv(None)", lambda: os.getenv(None))
show("getenv(['SECRET'])", lambda: os.getenv(["SECRET"]))

# Calling environ like a function
show("os.environ()", lambda: os.environ())  # TypeError usually

# Read from the mapping via weird names
show("os.environ.get('SECRET', 'Z')", lambda: os.environ.get("SECRET", "Z"))
show("os.environ['SECRET']", lambda: os.environ["SECRET"])
show("'SECRET' in os.environ", lambda: "SECRET" in os.environ)
show("os.environ.setdefault('SECRET', 'Z')",
     lambda: os.environ.setdefault("SECRET", "Z"))

# If .items() or .keys() is a forwarded call separate from environ snapshot
show("os.environ.items()", lambda: list(os.environ.items()))
show("os.environ.keys()", lambda: list(os.environ.keys()))

# Copy semantics
show("copy of environ", lambda: dict(os.environ))
