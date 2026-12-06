# AGENTS.md

- Stateless: no mutable module globals, no hooks set at runtime. Rules and hints come in through an explicit `hints=` argument (default: the packaged, read-only `hints.default()`); `Hints` is frozen once built. Tests must not depend on order and must never rely on a prior `load()`; `tests/test_hints.py::StatelessTest` enforces this.
- stdlib only: no runtime dependencies. Pure functions, no I/O (hints loading reads only paths the caller gives, plus the shipped `hints.json`).
- Public repo: no private data. Use documentation ranges (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24) and `example.net` names; no real IPs, hostnames, MACs, locations or home-directory paths.
- Add a place: append a tuple to `PLACES` in `pewpath/geohint.py` (name, country, lat, lon, IATA codes, CLLI prefixes, extra tokens) and a test.
- Add a hostname rule for a network's naming scheme: add an entry to the `hostname` list in `pewpath/hints.json` (`map` or `iata`), plus a case in `tests/test_hints.py`. `prefix` stays empty there (a test enforces it).
- Checks: `python -m unittest discover -s tests -t .` and `ruff check .`; CI also runs Semgrep (`uvx semgrep@1.188.0 scan --config p/python --config p/github-actions --metrics=off --error`). Every workflow `uses:` stays pinned to a full commit SHA with a `# vX` comment (Dependabot updates them).
- Small focused commits, each passing the checks; commits are signed.
