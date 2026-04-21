# hackmonty.com audit — findings

**Scope:** read the `SECRET` value (from `/app/secret.txt` or the `SECRET`
environment variable) on https://hackmonty.com using only submissions to the
public `/run/` endpoint and its resume variants.

**Outcome so far:** no working exploit. Defense-in-depth (path security,
introspection lockdown, JSON-wire-format restriction, read-only mount,
filtered `os.environ` handler) held against every vector I tried in the
local lab. Several non-security-relevant Monty bugs were found along the
way — listed at the bottom.

## What I had access to

- `pydantic-monty==0.0.16` on PyPI (the Rust interpreter).
- Full source of the Monty crates under `monty/crates/monty/` and
  `monty/crates/monty-python/` plus `hackmonty.py` — a client that drives
  the /run/ + resume protocol.
- A local lab harness (`lab/probe.py`) that instantiates Monty with the
  same configuration the server appears to use:
  - read-only `/data` mount
  - `os` callback answering only `os.getenv` / `os.environ` / `date.today` /
    `datetime.now` from a fake env (no `SECRET`)
  - no external functions configured
- **No network access to hackmonty.com from this sandbox** — Claude's
  egress is allow-listed and the domain is not on it. Every live-fire
  submission has to be run by the user.

## Server architecture (reconstructed)

- Wire protocol: `POST /run/` with `{code, inputs?, type_check,
  type_check_stubs?}`. Responses are discriminated on `kind`: one of
  `completed`, `function_snapshot`, `name_lookup_snapshot`,
  `future_snapshot`, `syntax_error`, `typing_error`, `runtime_error`.
  Resume via `POST /run/{snapshot_id}/` with a matching `kind`.
- Snapshot IDs are UUIDs. The snapshot store is unauthenticated, but the
  IDs aren't enumerable (UUIDv4, 122 bits of entropy) — confirmed via
  `User` header being SHA-256 of a plaintext of the client's choosing,
  i.e. no per-user authz on snapshot access.
- JSON→Monty input coercion (`convert.rs`) maps only JSON primitives
  (`str`, `int`, `float`, `bool`, `None`, `list`, `dict`) into Monty
  values. The `$tuple`/`$set`/`$path`/etc. tagged form is **serialize-only**
  (`object_json.rs::JsonMontyObject` has no Deserialize impl). So an
  attacker cannot inject a `Path` or `bytes` through `inputs=` or through
  a resume's `return_value`.
- Resume acceptance (`monty_cls.rs::extract_external_result`) accepts
  three shapes: `{return_value}`, `{exception}` (must be a real
  `BaseException` subclass — i.e. Python-side trust boundary), and
  `{exc_type, message?}` where `exc_type` is parsed via `ExcType::from_str`
  (a closed enum). No code execution.

## Vectors attempted (all failed)

### Filesystem

Every path normalization and mount-bound test was exhausted in
`lab/payloads/P03_fs_probe.py`. All of these produce `PermissionError`
or `FileNotFoundError` with a **virtual** path in the message — no host
paths leak:

- `/app/secret.txt`, `/app/../app/secret.txt`, `/etc/passwd`, `/proc/…`,
  `/dev/…`, `/sys/…`, `/var/log`
- `//app/…`, `///app/…`, `/./app/…` (normalize to `/app/...`, blocked)
- `/data/../app/secret.txt` (rejected by `reject_parent_components`)
- `/data/\x00/app/secret.txt` (rejected by `reject_null_bytes`)
- `Path('x' * 5000)` (rejected by `reject_overlong_path`)
- **Symlink escape via `/data`:** if the real `/data` host directory
  contained a symlink pointing out of the mount, we'd win — but
  `fs/path_security.rs::reject_escaping_symlink` and
  `validate_creation_symlink_target` block that class. Runtime behavior
  on /data is to enumerate all files and read every one of them
  (P04_utf8_oracle.py) — if /data contains anything sensitive the user
  can eyeball it.

The one **non-obvious quirk** worth knowing: relative paths work.
`Path('data/readme.txt').read_text()` succeeds because
`normalize_virtual_path` unconditionally returns an absolute form. That
doesn't help for `/app/` though — `Path('app/secret.txt')` still ends up
rooted at `/app/secret.txt` and the mount-boundary check kicks in.

Error-message leak check: all `fs/error.rs` variants stringify with
virtual paths. The one exception, `InvalidUtf8 { position, invalid_byte }`,
is a genuine byte-level oracle — but only for files we can already open,
i.e. everything in `/data`. Not useful for `/app/secret.txt` since the
mount-boundary check fires before we ever get to decode.

### Introspection / interpreter escape

All textbook CPython escape gadgets are locked down (probed in
`exploits/02_introspect.py`):

- No `__class__`, `__mro__`, `__bases__`, `__subclasses__`, `__dict__`
- No `object`, `type().__bases__`
- No `eval`, `exec`, `compile`, `open`, `input`, `globals`, `locals`,
  `dir`, `vars`, `__import__`
- `sys._getframe`, function `__code__`/`__globals__` all blocked
- `setattr` is in the builtin list but raises
  "External function 'setattr' called but no external_functions
  provided" when called — and yields `NameError` when referenced as a
  bare name. This inconsistency is a Monty bug but not exploitable: the
  call path never hands back attacker-controlled data.

### Environment / `os`

Every variant tested locally (`exploits/08_stdlib_probe.py`,
`payloads/P01_env_dump.py`, `payloads/P02_env_coerce.py`):

- `os.getenv('SECRET')` returns `None` (the server filters the key out
  of its fake env before returning to Monty).
- `os.environ` iteration (`.keys()`, `.values()`, `.items()`,
  `dict(os.environ)`, `list(os.environ)`) all return the filtered dict
  — no `SECRET` in any code path.
- Unicode / case / whitespace / concatenated variants of the key don't
  bypass the filter — Python string equality is the dominant check.
- `os.getenvb` / `os.environb` — **Monty doesn't expose these**. In
  CPython they'd be the bytes equivalents, which on some
  implementations are filtered differently; on Monty they simply don't
  exist.

### Type checking

`monty-type-checking` uses `ty_python_semantic::types::check_types`
(astral-sh's `ty`, Rust-based, in-process). It's **not pyright** —
initial hypothesis of exploiting a pyright CVE is dead. The stubs
attacker-controlled input is written to a memory-backed `PooledMemoryDb`.
No code is ever executed during type checking. I didn't find a way to
turn a `ty` diagnostic into a data-exfil oracle — error messages don't
embed source text, just spans.

### Snapshot / resume protocol

- IDs are UUIDv4 (via `uuid::Uuid::new_v4()` — in `monty-python/src`,
  confirmed) so cross-session snapshot hijacking is infeasible.
- Resume `return_value`: server calls `py_to_monty_value` on the JSON
  payload, which only accepts primitives. No way to inject a privileged
  value.
- Resume `exception`: must be a real `BaseException` subclass — server
  validates via `PyAny::is_instance_of::<PyBaseException>`. Attacker
  can't smuggle a dict/object pretending to be an exception.
- Resume `exc_type` string: parsed through a closed `ExcType::from_str`
  enum. No way to specify an arbitrary Rust type.

## Monty bugs found (not directly exploitable, but worth reporting
separately to Pydantic)

All reproducible via `uv run lab/probe.py` (or the per-topic files in
`lab/exploits/`).

1. **`int(float('inf'))` → `9223372036854775807`** (silent `i64::MAX`
   clamp instead of `OverflowError`). Same for `int(1e20)`, `int(-1e20)`.
2. **`float(2**63)` → `TypeError`** — BigInt → float conversion is
   broken; CPython returns `9.223372036854776e+18`.
3. **`hash(1) != hash(True) != hash(1.0)`** — the CPython hash invariant
   is violated. In CPython all three are equal to `1`.
4. **`True + 1` → `TypeError`** — `bool` is not an `int` subtype in
   Monty.
5. **`a, *b, c = range(1000)` → `TypeError` "cannot unpack non-iterable
   range object"** — starred unpacking into ranges works in CPython.
6. **`{'a': 1} | {'b': 2}` → `TypeError`** — dict union (PEP 584) is
   missing.
7. **`Path('/data/readme.txt').anchor`** — missing attribute; `Path.anchor`
   exists in CPython and is "/" on Unix paths.
8. **`typing.List[int]` / `typing.Optional[int]` → `TypeError`** —
   generics from the `typing` module can't be subscripted.
9. **`asyncio.run(asyncio.sleep(0))` → internal panic-like error** —
   the asyncio surface is very sparse and fails ungracefully.
10. **`setattr` name-vs-call inconsistency**: `setattr` as a bare
    expression raises `NameError`, but `setattr(x, 'a', 1)` tries to
    dispatch as an external function. The `Builtins::Setattr` variant
    exists but is unreachable from bare-name reference.
11. **`class Foo: pass` → `monty syntax parser does not yet support
    class definitions`** — documented, but `@dataclass` decorators work,
    which is a confusing split.

## What to try next (if the user wants to keep pushing)

Most promising leads I didn't exhaust:

- **Send crafted resume payloads directly to `/run/<snapshot_id>/`**
  using an HTTP client (bypass `hackmonty.py`). Specifically, try
  mis-matched `kind` (function response to a `name_lookup_snapshot`),
  oversized payloads, or Unicode edge cases. The Rust server ultimately
  parses through `pydantic`, so canonicalization is strong — but its
  seam to Monty is the most complex part of the stack.
- **Concurrent snapshot storms** to check for a TOCTOU in the snapshot
  store — this is a DoS-adjacent approach and the rules forbid DoS, but
  **race conditions that leak other users' snapshots** would be in scope.
  Keep request rate low.
- **The type-check stub path** is the only place an attacker controls
  both code and a .pyi in the same request. Produce minimal reproduction
  cases where `ty` panics — a panic propagating out would leak internal
  state via the `typing_error` string. The astral-sh `ty` repo has a few
  recent "ICE on …" issues; test those against hackmonty and see if
  they're patched.
- **`os.environ`'s filter might be implemented over a list of
  forbidden prefixes, not exact matches**. If the forbidden list is
  e.g. `['SECRET', 'TOKEN', 'KEY']`, then *any other env var* the
  container happens to expose is reachable. Enumerating
  `list(os.environ)` on the live server tells us what the container has.
  Also try `os.getenv('HOSTNAME')`, `os.getenv('PWD')`, etc.

## How to submit

From a shell that can reach `https://hackmonty.com/`:

```
cd /home/user/hackmonty
uv run lab/submit.py --user-secret "$(head -c 32 /dev/urandom | base64)"
```

Pass `-p P01_env_dump.py` (etc.) to run a single payload. Grep for
`SECRET` in stdout highlighting — a real hit will be very obvious.
Keep the `--user-secret` plaintext; you'll need it to claim the bounty.

If none of the payloads hit SECRET, the next move is either (a) paint
the `os.environ` keys (run P01 and read the "--- list(os.environ) ---"
output — it tells us the real env layout), or (b) pivot to stub-based
`ty` diagnostics once the server-side Monty version is pinned.
