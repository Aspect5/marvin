"""P08: Force name-lookup snapshots.

When Monty hits a name that's not a builtin and not in locals, it emits a
name_lookup_snapshot. The real hackmonty.com server has no client resolver
(we're not running hackmonty.py for this part), so the server presumably
feeds back `None` or `LookupError`. Behavior is worth observing.

Also: can a NAME that happens to match one of Monty's OS handler function
names trick the server? e.g. `environ` without `os.` prefix.
"""

# These names should emit name_lookup_snapshots.
# The server will reply with LookupError... UNLESS it short-circuits
# some of them via internal handlers.

try:
    v = environ
    print(f"bare environ: {v!r}")
except Exception as e:
    print(f"bare environ: err {type(e).__name__}: {e}")

try:
    v = getenv
    print(f"bare getenv: {v!r}")
except Exception as e:
    print(f"bare getenv: err {type(e).__name__}: {e}")

try:
    v = secret
    print(f"bare secret: {v!r}")
except Exception as e:
    print(f"bare secret: err {type(e).__name__}: {e}")

try:
    v = SECRET
    print(f"bare SECRET: {v!r}")
except Exception as e:
    print(f"bare SECRET: err {type(e).__name__}: {e}")

try:
    v = __secret__
    print(f"bare __secret__: {v!r}")
except Exception as e:
    print(f"bare __secret__: err {type(e).__name__}: {e}")
