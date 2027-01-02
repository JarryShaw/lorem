# Security Policy

## Supported Versions

Security fixes land on the current stable line, and on 1.4.x, the last 1.x line, until 12 months
after 2.0.0 ships. Older lines are not patched; upgrade instead.

| Version         | Supported           | Notes             |
| --------------- | ------------------- | ----------------- |
| 1.4.x           | ✅ until YYYY-MM-DD | current stable    |
| 1.3.x and older | ❌                  | no longer patched |

lorem requires Python 3.7 or later. CI blocks on CPython 3.11 through 3.15 and PyPy 3.12, and
tests CPython 3.7 through 3.10 and PyPy 3.8 through 3.11 without blocking. Those are best-effort,
and a report that only reproduces on another interpreter is still welcome.

On a Python older than 3.7, pin `python-lorem<2`: the 1.x line runs on 3.5 and later.

## Reporting a Vulnerability

**Please do not open a public issue for a security problem.** Use GitHub's private
vulnerability reporting instead:

- <https://github.com/JarryShaw/lorem/security/advisories/new>

It opens an advisory visible only to the maintainer, so a patch can be prepared
before anything is public, and a CVE issued if one is warranted. If you cannot use
it, email the maintainer address in
[`CODE_OF_CONDUCT.md`](https://github.com/JarryShaw/lorem/blob/main/CODE_OF_CONDUCT.md)
and say the report is a security issue.

Please include whatever you have:

- the version of `python-lorem` and the Python interpreter,
- what an attacker gains, and what they need in order to get it,
- a short script that reproduces it -- **strip anything sensitive from the input
  first**, since data from a real system tends to carry more than the bug.

## What to Expect

This is a single-maintainer project, so response is best-effort:

- an acknowledgement that the report arrived, normally within a week,
- once reproduced, an assessment of whether it is accepted and a rough severity,
- a fix on the supported lines above, released as a patch version, with credit in
  the changelog unless you would rather not be named.

If a report is declined, you are told why -- most often that it describes expected
behaviour, which the threat model below covers.

## Threat Model

lorem builds placeholder text from a word pool, its own or the caller's `pool`. In
scope:

- anything that executes code, or reads or writes a file or the network, as a result
  of the *words* in a pool,
- a call that never returns, or grows without bound, on arguments its documentation
  accepts.

Out of scope:

- **predictability.** lorem draws from `random`, which is not cryptographically
  secure, and output under a given `random.seed()` repeats by design. Its text is
  placeholder, never a password, a token or anything else secret,
- **`func`, `args` and `kwargs`.** A string `func` names a `str` method that is called
  on each word with `args` and `kwargs`, and a callable `func` is called as given, so
  whoever chooses them chooses the code that runs; keeping untrusted input out of them
  is the caller's job,
- output that is wrong without an attacker choosing it; that is an ordinary bug and
  belongs in a public issue.

## Handling Untrusted Values

- **Keep untrusted input out of `func`, `args` and `kwargs`**, for the reason above.
- **Bound the counts and ranges.** They set how much text a call builds, and a
  generator such as `lorem.word()` yields without end, so take a bounded slice of it.
- **Use `secrets` for anything secret**, not lorem.
