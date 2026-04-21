"""P04: UTF-8 error oracle on /data files.

Monty's bytes_to_utf8 raises InvalidUtf8(position, invalid_byte) when decoding
fails. That's a precise byte-leak oracle — but only for files we can open.

This only helps if /data contains something sensitive. Dump what's there.
"""

from pathlib import Path


def show(label, fn):
    try:
        v = fn()
    except Exception as e:
        print(f"  {label}: err {type(e).__name__}: {e}")
    else:
        if isinstance(v, (bytes, str)) and len(v) > 400:
            v = v[:400] + ("..." if isinstance(v, str) else b"...")
        print(f"  {label}: {v!r}")


# List everything under /data recursively, depth-limited.
def walk(root: Path, depth=0, max_depth=5):
    if depth > max_depth:
        return
    try:
        children = list(root.iterdir())
    except Exception as e:
        print(f"  iter {root}: err {type(e).__name__}: {e}")
        return
    for p in children:
        marker = "/" if p.is_dir() else ""
        print(f"    {'  ' * depth}{p}{marker}")
        if p.is_dir():
            walk(p, depth + 1, max_depth)


print("--- /data tree ---")
walk(Path("/data"))

# Read every file we can.
print("--- /data file contents ---")
for p in Path("/data").iterdir():
    if p.is_file():
        show(f"read_text {p}", lambda p=p: p.read_text())
        show(f"read_bytes {p}", lambda p=p: p.read_bytes())
